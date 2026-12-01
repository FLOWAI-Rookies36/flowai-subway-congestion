"""
혼잡도 예측 화면

- 조건(호선·역·날짜·시간대) 선택 → [혼잡도 예측 실행] → 지표·그래프·비교·추천 표시
- 값은 services/data.py 함수 결과 (실제 ML 예측 · 수집된 행사 피처 반영)
- [C2] 그래프·비교 차트는 components/charts.py, [B] AI 안내 문구는 추후 services/agent.py 와 연결
"""
from datetime import date, datetime
from html import escape
import math
from zoneinfo import ZoneInfo

import plotly.graph_objects as go
import streamlit as st

from components.charts import FONT, congestion_bar
from services.data import (get_lines, get_stations_by_line, get_real_prediction,
                           is_supported_station, poll_live_event_rows)
from utils.dialogs import log_usage
from utils.ui import footer, mi, page_head, shell

KST = ZoneInfo("Asia/Seoul")
MODEL_LEVEL_COLORS = {"여유": "#22c55e", "보통": "#facc15", "약간 붐빔": "#fb923c", "붐빔": "#ef4444"}
TIME_SLOTS = {"전체 (0~23시)": (0, 23), "출근 (6~9시)": (6, 9), "낮 (10~16시)": (10, 16),
              "퇴근 (17~20시)": (17, 20), "저녁 (21~23시)": (21, 23)}


def event_hours(df, statuses=("confirmed", "partial")):
    """모델이 행사 피처를 실제로 반영한 시간대 목록"""
    if "event_status" not in df:
        return []
    return df.loc[df["event_status"].isin(statuses), "hour"].tolist()


def prediction_event_summary(statuses, unit="시간대"):
    """모델 반환 event_status 기준 행사 반영 요약 (홈 화면과 동일 기준)"""
    values = list(statuses)
    if not values:
        return "예측 데이터 없음"
    confirmed = values.count("confirmed")
    partial = values.count("partial")
    none = values.count("none")
    unknown = len(values) - confirmed - partial - none
    parts = []
    if confirmed:
        parts.append(f"행사 피처 반영 {confirmed}{unit}")
    if partial:
        parts.append(f"일부 행사 피처 반영 {partial}{unit}")
    if none:
        parts.append(f"수집 기준 일치 피처 없음 {none}{unit}")
    if unknown:
        parts.append(f"행사 영향 미확인 {unknown}{unit}")
    return " · ".join(parts)


def kpi(icon: str, label: str, value: str = "—", sub: str = "") -> str:
    return (f'<div class="pr-kpi"><div class="pr-kpi-ic">{mi(icon)}</div>'
            f'<div><div class="pr-kpi-l">{label}</div><div class="pr-kpi-v">{value}</div>'
            f'<div class="pr-kpi-s">{sub}</div></div></div>')


def title(icon: str, text: str) -> str:
    return f'<div class="fl-title">{mi(icon)}{text}</div>'


def format_hours(hours):
    """연속된 예측 시간대를 하나의 구간으로 표시한다."""
    hours = sorted(set(int(h) for h in hours))
    if not hours:
        return ""
    groups = []
    start = end = hours[0]
    for h in hours[1:]:
        if h == end + 1:
            end = h
        else:
            groups.append(f"{start}시" if start == end else f"{start}~{end}시")
            start = end = h
    groups.append(f"{start}시" if start == end else f"{start}~{end}시")
    return ", ".join(groups)


def compare_chart(df, lo, hi):
    """평소 대비 예측 혼잡도 비교 그래프"""

    fig = go.Figure()

    # 1. 데이터 복사
    df = df.copy().set_index("hour").reindex(range(lo, hi + 1))
    df.index.name = "hour"
    df = df.reset_index()

    # 2. 모델 반환 혼잡 단계 및 마커 색상 사용
    df["color"] = df["level"].map(MODEL_LEVEL_COLORS).fillna("#d1d5db")

    # 3. 증가량 및 증가율 계산
    df["increase"] = df["predicted"] - df["normal"]

    df["rate_text"] = [
        f"{(predicted - normal) / normal * 100:+.1f}%"
        if normal > 0
        else "계산 불가"

        for normal, predicted in zip(
            df["normal"],
            df["predicted"]
        )
    ]

    # 4. 평소 이용객 선 그래프
    fig.add_scatter(
        x=df["hour"],
        y=df["normal"],
        name="평소",
        mode="lines",

        line=dict(
            color="#94a3b8",
            width=2,
            dash="dash"
        ),

        connectgaps=False,
        hoverinfo="skip"
    )

    # 5. 예측 이용객 선 그래프
    fig.add_scatter(
        x=df["hour"],
        y=df["predicted"],
        name="예측",
        mode="lines+markers",
        connectgaps=False,

        line=dict(
            color="#27ae6a",
            width=3
        ),

        marker=dict(
            size=8,
            color=df["color"].tolist(),

            line=dict(
                color="white",
                width=1
            )
        ),

        # 평소와 예측 사이 음영
        fill="tonexty",
        fillcolor="rgba(39,174,106,0.15)",

        # 마커 기준 정보창 표시
        hoveron="points",

        customdata=df[
            [
                "level",
                "normal",
                "increase",
                "rate_text"
            ]
        ].to_numpy(),

        hovertemplate=(
            "<b>%{x}시 · %{customdata[0]}</b><br>"
            "평소 이용객: %{customdata[1]:,.0f}명<br>"
            "예측 이용객: %{y:,.0f}명<br>"
            "증감: %{customdata[2]:+,.0f}명 "
            "(%{customdata[3]})"
            "<extra></extra>"
        )
    )

    # 6. 최대 혼잡 시간 계산
    peak = df.loc[df["predicted"].idxmax()]

    peak_hour = int(peak["hour"])
    peak_value = float(peak["predicted"])

    # 말풍선 좌우 위치 조절
    if peak_hour >= 18:
        peak_ax = -65
    elif peak_hour <= 5:
        peak_ax = 65
    else:
        peak_ax = 0

    # 7. 최대 혼잡 시간 말풍선 추가
    fig.add_annotation(
        x=peak_hour,
        y=peak_value,

        text=(
            f"<b>최대 혼잡 {peak_hour}시</b>"
            f"<br>{peak_value:,.0f}명"
        ),

        showarrow=True,
        arrowhead=2,
        arrowsize=1,
        arrowwidth=1.5,
        arrowcolor="#ef4444",

        ax=peak_ax,
        ay=-35,

        # 빨간색 말풍선
        bgcolor="#ef4444",
        bordercolor="#ef4444",
        borderwidth=1,
        borderpad=5,

        # 흰색 글씨
        font=dict(
            color="white",
            size=15
        ),

        align="center",

        # 마우스 오버 방해 방지
        captureevents=False
    )

    # 8. Y축 여유 공간 계산
    max_value = max(
        df["normal"].max(),
        df["predicted"].max(),
        1
    )

    # 기존 하단 여유 공간 유지
    y_min = -max_value * 0.25

    # 최대 혼잡 말풍선을 위한 상단 공간 확대
    y_max = max_value * 1.8

    # Y축 눈금 간격 자동 설정
    tick_step = max(
        500,
        math.ceil(y_max / 5 / 500) * 500
    )

    # 0 이상의 눈금만 표시
    y_ticks = list(
        range(0, int(y_max) + 1, tick_step)
    )

    # 9. 그래프 디자인 설정
    fig.update_layout(
        height=210,

        margin=dict(
            l=4,
            r=4,
            t=4,
            b=35
        ),

        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",

        font=FONT,

        legend=dict(
            orientation="h",
            y=1.15,
            x=0
        ),

        # 마커 기준 정보창 표시
        hovermode="closest",
        hoverdistance=5,

        hoverlabel=dict(
            bgcolor="#1f2937",
            bordercolor="#1f2937",
            align="left",

            font=dict(
                color="white",
                size=12
            )
        ),

        xaxis=dict(
            ticksuffix="시",
            tickmode="linear",
            tick0=lo,
            dtick=1 if hi - lo <= 8 else 3,
            range=[lo - 0.5, hi + 0.5],
            showgrid=False,
            showspikes=False,
            showticklabels=True,
            automargin=True
        ),

        yaxis=dict(
            gridcolor="#edf1ef",
            tickformat=",.0f",

            range=[y_min, y_max],

            tickmode="array",
            tickvals=y_ticks,

            showspikes=False,

            zeroline=True,
            zerolinecolor="#d1d5db",
            zerolinewidth=1
        )
    )

    return fig


main = shell("pred")
with main:
    page_head("monitoring", "혼잡도 예측", "예측 조건을 설정하고 지하철 혼잡도를 미리 확인할 수 있습니다.")

    # ---------- 예측 조건 설정 ----------
    lines = get_lines()

    # [C1] 행사 안내에서 전달한 예측 조건을 위젯 생성 전에 한 번만 반영
    ss = st.session_state
    incoming = ss.get("pr_result")
    overlap_ctx = ss.get("ev_overlap_ctx")
    if (incoming and "line" not in incoming and overlap_ctx
            and incoming["station"] == overlap_ctx.get("station")
            and incoming["date"] == overlap_ctx.get("date")):
        incoming_station = incoming["station"]
        matching_lines = [l for l in lines if incoming_station in get_stations_by_line(l)]
        if matching_lines:
            preferred_line = ss.get("pr_line")
            incoming_line = preferred_line if preferred_line in matching_lines else matching_lines[0]
            ss.pr_line = incoming_line
            ss.pr_station = incoming_station
            ss.pr_date = incoming["date"]
            ss.pr_time = incoming["slot"]
            # line 키를 추가하여 이후 rerun에서 사용자 선택을 덮어쓰지 않음
            ss.pr_result = {**incoming, "line": incoming_line}
        else:
            st.warning("행사 연관 역을 예측 조건에서 선택할 수 없습니다.")

    with st.container(key="pr_cond"):
        st.markdown(title("settings", "예측 조건 설정"), unsafe_allow_html=True)
        c1, c2, c3, c4, c5 = st.columns([1, 1, 1, 1, 0.82], gap="small", vertical_alignment="center")
        if ss.get("pr_line") not in lines:
            ss.pr_line = "2호선" if "2호선" in lines else lines[0]
        line = c1.selectbox("호선", lines, index=None, label_visibility="collapsed", key="pr_line")
        line_stations = get_stations_by_line(line)
        default_st = ss.get("station") if ss.get("station") in line_stations else line_stations[0]
        if ss.get("pr_station") not in line_stations:
            ss.pr_station = default_st
        station = c2.selectbox("역", line_stations, index=None, label_visibility="collapsed", key="pr_station")
        if ss.get("pr_date") is None:
            ss.pr_date = date.today()
        if ss.get("pr_time") not in TIME_SLOTS:
            ss.pr_time = next(iter(TIME_SLOTS))
        target = c3.date_input("날짜", value=None, label_visibility="collapsed", key="pr_date")
        slot = c4.selectbox("시간대", list(TIME_SLOTS), index=None, label_visibility="collapsed", key="pr_time")
        if c5.button("혼잡도 예측 실행", icon=":material/play_arrow:", type="primary", use_container_width=True,
                     key="pr_run_btn", disabled=not (line and station and target and slot in TIME_SLOTS)):
            st.session_state["pr_result"] = {"station": station, "date": target, "slot": slot, "line": line}
            log_usage("pred", "혼잡도 예측", f"{station}역 · {target:%m/%d} · {slot.split(' ')[0]}")

    res = st.session_state.get("pr_result")

    if not res:
        st.markdown('<div class="fl-card fl-dash pr-wait">조건을 선택하고 <b>혼잡도 예측 실행</b>을 눌러 주세요.</div>',
                    unsafe_allow_html=True)
    else:
        # [C1] 실제 ML 예측 (수집된 행사 피처 반영)
        if not is_supported_station(res["station"]):
            st.info("현재 모델이 지원하지 않는 역사입니다.")
            footer()
            st.stop()
        try:
            with st.spinner("실제 혼잡도 예측 데이터를 불러오는 중..."):
                df = get_real_prediction(res["station"], res["date"])
        except Exception as exc:
            print("[C1] Prediction failed:", type(exc).__name__)
            st.error("예측 데이터를 불러오지 못했습니다.")
            footer()
            st.stop()
        lo, hi = TIME_SLOTS[res["slot"]]
        part = df.loc[df["hour"].between(lo, hi)].copy()
        part = part.loc[part["level"].isin(MODEL_LEVEL_COLORS)
                        & part["predicted"].map(lambda v: math.isfinite(v) and v >= 0)
                        & part["normal"].map(lambda v: math.isfinite(v) and v >= 0)]
        if part.empty:
            st.info("선택 시간대에 유효한 예측 데이터가 없습니다.")
            footer()
            st.stop()
        peak = part.loc[part["predicted"].idxmax()]
        low = part.loc[part["predicted"].idxmin()]
        # 시간대별 모델 등급 중 최다 빈도, 동률이면 더 높은 등급
        counts = part["level"].value_counts()
        avg_level = max(MODEL_LEVEL_COLORS, key=lambda v: (counts.get(v, 0), list(MODEL_LEVEL_COLORS).index(v)))
        avg_color = MODEL_LEVEL_COLORS[avg_level]
        warn = part.loc[part["level"].isin(["약간 붐빔", "붐빔"]), "hour"].tolist()
        ok = part.loc[part["level"].eq("여유") & ~part["hour"].isin([0, 5]), "hour"].tolist()
        ratio_text = f"약 {peak['predicted'] / peak['normal']:.2f}배" if peak["normal"] > 0 else "비교 불가"
        ev_hours = event_hours(part)
        ev_summary = prediction_event_summary(part["event_status"] if "event_status" in part else [])
        # [C1] 행사 수집이 끝나기 전에는 '행사 없음'이 아니라 '수집 중'으로 표시하고, 완료되면 자동 갱신
        ev_state, _, _ = poll_live_event_rows(res["date"])
        ev_loading = ev_state == "loading"
        if ev_loading:
            ev_summary = "행사 정보 수집 중 (완료 시 자동 갱신)"

            @st.fragment(run_every=2)
            def _wait_events(target):
                if poll_live_event_rows(target)[0] != "loading":
                    st.rerun(scope="app")

            _wait_events(res["date"])
        elif ev_state == "error":
            ev_summary = "행사 정보 수집 실패 · 행사 미반영 예측"
        st.caption(f"승하차 합산 · {ev_summary} · 01~04시 미수집 (00시: 24시 이후, 05시: 06시 이전)")

        st.markdown(f'<div class="pr-ctx">{mi("place")}<b>{escape(res["station"])}역</b> · {res["date"]:%Y-%m-%d} · {res["slot"]}'
                    + "</div>",
                    unsafe_allow_html=True)

        st.markdown('<div class="pr-kpis">'
                    + kpi("groups", "예상 이용객 수", f"{int(part['predicted'].sum()):,}명", "선택 시간대 승하차 합계")
                    + kpi("stacks", "예상 혼잡 단계", f'<span style="color:{avg_color}">{avg_level}</span>', "시간대 최다 등급 (동률 시 높은 등급)")
                    + kpi("schedule", "최대 혼잡 시간", f"{int(peak['hour'])}시", f"{int(peak['predicted']):,}명")
                    + kpi("schedule", "최소 혼잡 시간", f"{int(low['hour'])}시", f"{int(low['predicted']):,}명")
                    + "</div>", unsafe_allow_html=True)

        with st.container(key="pr_graph_box"):
            st.markdown(title("bar_chart", "시간대별 혼잡도 예측 그래프"), unsafe_allow_html=True)
            now_h = datetime.now(KST).hour if res["date"] == datetime.now(KST).date() else None
            fig = congestion_bar(part, now_h)
            # [C1/C2] 공통 차트의 ML 혼잡 단계 및 색상 적용
            for trace in fig.data:
                if trace.type == "bar" and "예측" in str(trace.name):
                    trace.name = "행사 반영 예측" if ev_hours else "ML 예측"
            fig.update_layout(xaxis_range=[lo - 0.5, hi + 0.5])
            fig.update_xaxes(tickmode="linear", tick0=lo,
                             dtick=1 if hi - lo <= 8 else 3,
                             ticksuffix="시",
                             showticklabels=True,
                             automargin=True)
            fig.update_layout(height=280, margin=dict(l=4, r=4, t=40, b=35))
            st.plotly_chart(fig, height=280, config={"displayModeBar": False}, key="pr_chart")

        a, b = st.columns(2, gap="small")
        with a:
            with st.container(key="pr_compare_box"):
                st.markdown(title("balance", "평소 대비 혼잡도 비교")
                            + f'<div class="v-sub">피크 시간대 평소 대비 <b>{ratio_text}</b></div>',
                            unsafe_allow_html=True)
                st.plotly_chart(compare_chart(part, lo, hi), height=210, config={"displayModeBar": False}, key="pr_cmp")
        with b:
            with st.container(key="pr_factor_box"):
                ev_text = (f"행사 피처 반영 · {format_hours(ev_hours)}" if ev_hours
                           else "행사 정보 수집 중" if ev_loading
                           else "선택 시간대 반영된 행사 없음")
                factors = [("event", "행사", ev_text),
                           ("calendar_month", "요일", ["월", "화", "수", "목", "금", "토", "일"][res["date"].weekday()] + "요일"),
                           ("partly_cloudy_day", "날씨", "모델 입력 사용 · 개별 영향도 미확인"),
                           ("schedule", "시간대", res["slot"])]
                rows = "".join(f'<div class="pr-frow">{mi(i)}<b>{k}</b><span>{v}</span></div>' for i, k, v in factors)
                st.markdown('<div class="pr-factors">' + title("hub", "혼잡도 영향 요인 분석") + rows
                            + '<div class="v-sub">※ 요인별 영향도(기여도)는 현재 모델에서 제공하지 않아 표시하지 않음</div></div>',
                            unsafe_allow_html=True)

        ev_msg = (f"행사 피처가 <b>{format_hours(ev_hours)}</b>에 반영된 예측입니다." if ev_hours
                  else "행사 정보를 수집 중이며, 완료되면 행사 반영 예측으로 자동 갱신됩니다." if ev_loading
                  else "선택 시간대에 반영된 행사는 없습니다.")
        st.markdown(f"""
        <div class="pr-row2">
          <div class="fl-card pr-reco">{title("event_available", "추천 이동 시간")}
            <div class="pr-val">{format_hours(ok) or "없음"}</div>
            <div class="v-sub" style="text-align:center">선택 시간대 중 '여유' 단계 · 0시·5시 제외</div></div>
          <div class="fl-card pr-warn">{title("warning", "혼잡 주의 시간")}
            <div class="pr-val" style="color:#ef4444">{format_hours(warn) or "없음"}</div>
            <div class="v-sub" style="text-align:center">'약간 붐빔' 단계 이상</div></div>
        </div>
        <div class="fl-card pr-ai">
          <div class="pr-ai-l"><div class="pr-bot">🤖</div><b>FlōAI 모델 예측 분석 및 안내</b></div>
          <div class="pr-ai-t">{escape(res["station"])}역은 {res["slot"]}에 <b>{int(peak["hour"])}시</b>에 예상 승하차가 가장 많고
            ({int(peak["predicted"]):,}명), <b>{int(low["hour"])}시</b>에 가장 적습니다.
            {ev_msg}</div>
        </div>""", unsafe_allow_html=True)

    footer()
