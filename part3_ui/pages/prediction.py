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

from components.charts import FONT, congestion_bar
from services.data import (congestion_level, get_lines, get_stations_by_line, get_today_event, load_ridership,
                           summarize)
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
    """평소 vs 예측 선 그래프 (C2가 교체 가능)"""
    fig = go.Figure()
    fig.add_scatter(x=df["hour"], y=df["normal"], name="평소", mode="lines", line=dict(color="#9aa8a2", dash="dash"))
    fig.add_scatter(x=df["hour"], y=df["predicted"], name="예측", mode="lines+markers", line=dict(color="#27ae6a"))
    fig.update_layout(height=None, margin=dict(l=4, r=4, t=4, b=4), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", font=FONT, legend=dict(orientation="h", y=1.15, x=0),
                      xaxis=dict(ticksuffix="시", showgrid=False), yaxis=dict(gridcolor="#edf1ef"))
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
        avg_level, avg_color = congestion_level(part["predicted"].mean())
        warn = part[part["predicted"] >= 3000]["hour"].tolist()  # 혼잡 이상
        ok = part[part["predicted"] < 1500]["hour"].tolist()      # 여유

        st.markdown(f'<div class="pr-ctx">{mi("place")}<b>{res["station"]}역</b> · {res["date"]:%Y-%m-%d} · {res["slot"]}'
                    + (f' · <span class="pr-ev">{event["start"]} {event["title"]}</span>' if event else "") + "</div>",
                    unsafe_allow_html=True)

        st.markdown('<div class="pr-kpis">'
                    + kpi("groups", "예상 이용객 수", f"{int(part['predicted'].sum()):,}명", "선택 시간대 하차 합계")
                    + kpi("stacks", "예상 혼잡 단계", f'<span style="color:{avg_color}">{avg_level}</span>', "시간대 평균 기준")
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
            <div class="pr-val" style="color:#ef4444">{", ".join(f"{h}시" for h in warn[:4]) or "없음"}</div>
            <div class="v-sub" style="text-align:center">'혼잡' 단계 이상</div></div>
        </div>
        <div class="fl-card pr-ai">
          <div class="pr-ai-l"><div class="pr-bot">🤖</div><b>FlōAI AI 예측 분석 및 안내</b></div>
          <div class="pr-ai-t">{res["station"]}역은 {res["slot"]}에 <b>{int(peak["hour"])}시</b>가 가장 붐비고
            ({int(peak["predicted"]):,}명), <b>{int(low["hour"])}시</b>가 가장 여유로워요.
            {"행사 영향으로 평소보다 붐빌 수 있으니 " + str(s["arrive_hour"]) + "시 이전 도착을 추천해요." if event else ""}</div>
        </div>""", unsafe_allow_html=True)

    footer()
