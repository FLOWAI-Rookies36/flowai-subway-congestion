"""
혼잡도 예측 화면

- 조건(호선·역·날짜·시간대) 선택 → [혼잡도 예측 실행] → 지표·그래프·비교·추천 표시
- 값은 services/data.py 함수 결과 (현재는 예시 데이터 → A1·A3 가 실제로 교체)
- [C2] 그래프·비교 차트는 components/charts.py, [B] AI 안내 문구는 추후 services/agent.py 와 연결
"""
from datetime import date, datetime
from zoneinfo import ZoneInfo

import plotly.graph_objects as go
import streamlit as st

# [C2]: 새로운 혼잡 단계별 색상 매핑 불러오기
from components.charts import FONT, congestion_bar, CONGESTION_COLORS
from services.data import (get_lines, get_stations_by_line, get_today_event, load_ridership,
                           summarize)
# [C2]: 새로운 혼잡 단계별 색상 매핑 불러오기

from utils.dialogs import log_usage
from utils.ui import footer, mi, page_head, shell

KST = ZoneInfo("Asia/Seoul")
TIME_SLOTS = {"전체 (0~23시)": (0, 23), "출근 (6~9시)": (6, 9), "낮 (10~16시)": (10, 16),
              "퇴근 (17~20시)": (17, 20), "저녁 (21~23시)": (21, 23)}


def kpi(icon: str, label: str, value: str = "—", sub: str = "") -> str:
    return (f'<div class="pr-kpi"><div class="pr-kpi-ic">{mi(icon)}</div>'
            f'<div><div class="pr-kpi-l">{label}</div><div class="pr-kpi-v">{value}</div>'
            f'<div class="pr-kpi-s">{sub}</div></div></div>')


def title(icon: str, text: str) -> str:
    return f'<div class="fl-title">{mi(icon)}{text}</div>'


def compare_chart(df):
    """평소 대비 예측 혼잡도 비교 그래프"""

    fig = go.Figure()

    # 1. 데이터 복사
    df = df.copy()

    # 2. 혼잡 단계 및 마커 색상 적용
    # [C2]: ML 모델의 level 컬럼 기반 혼잡 단계 및 마커 색상 적용
    if "level" not in df.columns:
        df["level"] = "데이터 없음"

    df["level"] = df["level"].where(
        df["level"].isin(CONGESTION_COLORS),
        "데이터 없음"
    )

    df["color"] = df["level"].map(
        CONGESTION_COLORS
    )
    # [C2]: ML 모델의 level 컬럼 기반 혼잡 단계 및 마커 색상 적용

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

        hoverinfo="skip"
    )

    # 5. 예측 이용객 선 그래프
    fig.add_scatter(
        x=df["hour"],
        y=df["predicted"],
        name="예측",
        mode="lines+markers",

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
        int(max_value / 4 / 500) * 500
    )

    # 0 이상의 눈금만 표시
    y_ticks = list(
        range(0, int(y_max) + 1, tick_step)
    )

    # 9. 그래프 디자인 설정
    fig.update_layout(
        height=None,

        margin=dict(
            l=4,
            r=4,
            t=4,
            b=25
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
            dtick=3,
            showgrid=False,
            showspikes=False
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
    with st.container(key="pr_cond"):
        st.markdown(title("settings", "예측 조건 설정"), unsafe_allow_html=True)
        c1, c2, c3, c4, c5 = st.columns([1, 1, 1, 1, 0.82], gap="small", vertical_alignment="center")
        line = c1.selectbox("호선", lines, index=lines.index("2호선") if "2호선" in lines else 0,
                            label_visibility="collapsed", key="pr_line")
        line_stations = get_stations_by_line(line)
        default_st = st.session_state.get("station") if st.session_state.get("station") in line_stations else line_stations[0]
        station = c2.selectbox("역", line_stations, index=line_stations.index(default_st),
                               label_visibility="collapsed", key="pr_station")
        target = c3.date_input("날짜", value=date.today(), label_visibility="collapsed", key="pr_date")
        slot = c4.selectbox("시간대", list(TIME_SLOTS), label_visibility="collapsed", key="pr_time")
        if c5.button("혼잡도 예측 실행", icon=":material/play_arrow:", type="primary", use_container_width=True,
                     key="pr_run_btn"):
            st.session_state["pr_result"] = {"station": station, "date": target, "slot": slot}
            log_usage("pred", "혼잡도 예측", f"{station}역 · {target:%m/%d} · {slot.split(' ')[0]}")

    res = st.session_state.get("pr_result")

    if not res:
        st.markdown('<div class="fl-card fl-dash pr-wait">조건을 선택하고 <b>혼잡도 예측 실행</b>을 눌러 주세요.</div>',
                    unsafe_allow_html=True)
    else:
        # ---------- 예측 (현재 예시 데이터: services.data.load_ridership) ----------
        event = get_today_event(res["station"], res["date"])
        df = load_ridership(res["station"], res["date"], event["start_hour"] if event else None)
        s = summarize(df, event)
        lo, hi = TIME_SLOTS[res["slot"]]
        part = df[(df["hour"] >= lo) & (df["hour"] <= hi) & (df["predicted"] > 0)]
        peak = part.loc[part["predicted"].idxmax()]
        low = part.loc[part["predicted"].idxmin()]

        # [C2]: ML 혼잡 단계 기반 대표 혼잡도 및 추천·주의 시간 산출
        part = part.copy()

        if "level" not in part.columns:
            part["level"] = "데이터 없음"

        part["level"] = part["level"].where(
            part["level"].isin(CONGESTION_COLORS),
            "데이터 없음"
        )

        # 선택 시간대에서 가장 많이 나타나는 혼잡 단계
        valid_levels = part.loc[
            part["level"] != "데이터 없음", "level"
        ]

        level_mode = valid_levels.mode()

        avg_level = (
            level_mode.iloc[0]
            if not level_mode.empty
            else "데이터 없음"
        )

        avg_color = CONGESTION_COLORS[avg_level]

        # 혼잡 주의 시간
        warn = part[
            part["level"].isin(["약간 붐빔", "붐빔"])
        ]["hour"].tolist()

        # 추천 이동 시간
        ok = part[
            part["level"] == "여유"
        ]["hour"].tolist()
        # [C2]: ML 혼잡 단계 기반 대표 혼잡도 및 추천·주의 시간 산출

        st.markdown(f'<div class="pr-ctx">{mi("place")}<b>{res["station"]}역</b> · {res["date"]:%Y-%m-%d} · {res["slot"]}'
                    + (f' · <span class="pr-ev">{event["start"]} {event["title"]}</span>' if event else "") + "</div>",
                    unsafe_allow_html=True)

        st.markdown('<div class="pr-kpis">'
                    + kpi("groups", "예상 이용객 수", f"{int(part['predicted'].sum()):,}명", "선택 시간대 하차 합계")

                    # [C2]: 대표 혼잡 단계 산출 방식에 따른 설명 문구 변경
                    + kpi("stacks", "예상 혼잡 단계", f'<span style="color:{avg_color}">{avg_level}</span>', "시간대 최빈 혼잡 단계")
                    # [C2]: 대표 혼잡 단계 산출 방식에 따른 설명 문구 변경

                    + kpi("schedule", "최대 혼잡 시간", f"{int(peak['hour'])}시", f"{int(peak['predicted']):,}명")
                    + kpi("schedule", "최소 혼잡 시간", f"{int(low['hour'])}시", f"{int(low['predicted']):,}명")
                    + "</div>", unsafe_allow_html=True)

        with st.container(key="pr_graph_box"):
            st.markdown(title("bar_chart", "시간대별 혼잡도 예측 그래프"), unsafe_allow_html=True)
            now_h = datetime.now(KST).hour if res["date"] == datetime.now(KST).date() else None
            fig = congestion_bar(df, now_h)
            fig.update_layout(height=None, margin=dict(l=4, r=4, t=40, b=4))
            st.plotly_chart(fig, height="stretch", config={"displayModeBar": False}, key="pr_chart")

        a, b = st.columns(2, gap="small")
        with a:
            with st.container(key="pr_compare_box"):
                st.markdown(title("balance", "평소 대비 혼잡도 비교")
                            + f'<div class="v-sub">피크 시간대 평소 대비 <b>약 {s["ratio"]:.1f}배</b></div>',
                            unsafe_allow_html=True)
                st.plotly_chart(compare_chart(df), height="stretch", config={"displayModeBar": False}, key="pr_cmp")
        with b:
            with st.container(key="pr_factor_box"):
                factors = [("event", "행사", f'{event["title"]} ({event["start"]})' if event else "해당 날짜 행사 없음"),
                           ("calendar_month", "요일", ["월", "화", "수", "목", "금", "토", "일"][res["date"].weekday()] + "요일"),
                           ("partly_cloudy_day", "날씨", "날씨 데이터 연동 예정"),
                           ("schedule", "시간대", res["slot"])]
                rows = "".join(f'<div class="pr-frow">{mi(i)}<b>{k}</b><span>{v}</span></div>' for i, k, v in factors)
                st.markdown('<div class="pr-factors">' + title("hub", "혼잡도 영향 요인 분석") + rows
                            + '<div class="v-sub">※ 요인별 영향도(기여도)는 모델(A3) 연동 후 표시</div></div>',
                            unsafe_allow_html=True)

        st.markdown(f"""
        <div class="pr-row2">
          <div class="fl-card pr-reco">{title("event_available", "추천 이동 시간")}
            <div class="pr-val">{", ".join(f"{h}시" for h in ok[:4]) or "-"}</div>
            <div class="v-sub" style="text-align:center">선택 시간대 중 '여유' 단계</div></div>
          <div class="fl-card pr-warn">{title("warning", "혼잡 주의 시간")}
            <!-- [C2]: 새로운 혼잡 단계 명칭 및 데이터 누락 표시 적용 -->
            <div class="pr-val" style="color:#ef4444">{", ".join(f"{h}시" for h in warn[:4]) or ("데이터 없음" if (part["level"] == "데이터 없음").any() else "없음")}</div>
            <div class="v-sub" style="text-align:center">'약간 붐빔' 단계 이상</div></div>
            <!-- [C2]: 새로운 혼잡 단계 명칭 및 데이터 누락 표시 적용 -->
        </div>
        <div class="fl-card pr-ai">
          <div class="pr-ai-l"><div class="pr-bot">🤖</div><b>FlōAI AI 예측 분석 및 안내</b></div>
          <div class="pr-ai-t">{res["station"]}역은 {res["slot"]}에 <b>{int(peak["hour"])}시</b>가 가장 붐비고
            ({int(peak["predicted"]):,}명), <b>{int(low["hour"])}시</b>가 가장 여유로워요.
            {"행사 영향으로 평소보다 붐빌 수 있으니 " + str(s["arrive_hour"]) + "시 이전 도착을 추천해요." if event else ""}</div>
        </div>""", unsafe_allow_html=True)

    footer()
