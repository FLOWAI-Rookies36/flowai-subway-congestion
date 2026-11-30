"""
FLOWAI Assistant 챗봇 패널 UI (C1) — 홈 화면 오른쪽에 열림
답변 생성은 services/agent.py 의 chat() (B1/B2 담당)을 호출한다.
"""
import base64
import html
from datetime import datetime
from pathlib import Path

import streamlit as st

from components.charts import congestion_bar
from components.subway_map import LINE_COLORS
from services.agent import chat
from utils.dialogs import log_usage

MASCOT = Path(__file__).resolve().parent.parent / "assets" / "flowai_mascot.webp"


def _mascot(css_class: str) -> str:
    if MASCOT.is_file():
        encoded = base64.b64encode(MASCOT.read_bytes()).decode("ascii")
        return f'<img class="{css_class}" src="data:image/webp;base64,{encoded}" alt="FLOWAI AI 교통 안내원">'
    return f'<span class="{css_class}">🤖</span>'


def _add(prompt: str, ctx: dict):
    now = datetime.now().strftime("%H:%M")
    st.session_state.messages.append({"role": "user", "content": prompt, "time": now})
    log_usage("chat", "AI 챗봇", prompt[:30] + ("…" if len(prompt) > 30 else ""))
    history = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages]
    try:
        reply = chat(history, ctx)
    except Exception as e:  # 에이전트 오류가 화면 전체를 멈추지 않도록
        reply = {"content": f"답변 생성 중 오류가 발생했어요. 잠시 후 다시 시도해 주세요. ({type(e).__name__})"}
    message = {**reply, "role": "assistant", "time": now}
    if reply.get("chart"):
        message["chart_station"] = ctx["station"]
        message["chart_data"] = ctx["df"][(ctx["df"]["hour"] >= 12) & (ctx["df"]["hour"] <= 21)].copy()
    st.session_state.messages.append(message)


def render_welcome():
    st.markdown(
        f'<div class="flow-chat-welcome">{_mascot("flow-chat-mascot-img")}'
        '<div class="flow-chat-greeting">안녕하세요!</div>'
        '<div class="flow-chat-description">오늘도 편리한 지하철 이동을 도와드릴게요.</div></div>',
        unsafe_allow_html=True,
    )


def render_station(ctx: dict, station_info: dict):
    station = html.escape(str(ctx["station"]))
    date = html.escape(str(ctx["date"]))
    lines = station_info.get("lines") or []
    badges = "".join(
        f'<span class="flow-line-badge" style="background:{LINE_COLORS.get(line, "#7a8580")}">{html.escape(str(line))}</span>'
        for line in lines
    )
    if not badges:
        badges = '<span class="flow-chat-station-date">호선 정보 미확인</span>'
    transfer = {True: "환승역", False: "일반역"}.get(station_info.get("transfer"), "")
    region = html.escape(str(station_info.get("region") or ""))
    meta = " · ".join(x for x in (region, transfer) if x)
    st.markdown(
        '<div class="flow-chat-station">'
        '<div class="flow-chat-station-label">현재 선택된 지하철역</div>'
        f'<div class="flow-chat-station-name">{station}역</div>'
        f'<div class="flow-line-row">{badges}</div>'
        f'<div class="flow-chat-station-date">{meta}</div>'
        f'<div class="flow-chat-station-date">조회 날짜 · {date}</div></div>',
        unsafe_allow_html=True,
    )


def render_quick_actions(ctx: dict):
    station, date = ctx["station"], ctx["date"]
    st.markdown('<div class="flow-chat-question-title">어떤 정보가 궁금하세요?</div>', unsafe_allow_html=True)
    actions = [
        ("혼잡도 예측", "bar_chart", "prediction", f"{date} {station}역의 시간대별 혼잡도를 알려줘."),
        ("주변 행사", "calendar_month", "event", f"{date} {station}역 주변 행사를 알려줘."),
        ("최적 이동 시간", "schedule", "time", f"{date} {station}역의 혼잡을 피할 이동 시간을 알려줘."),
        ("대체역 추천", "route", "route", f"{date} {station}역 대신 이용할 수 있는 역을 알려줘."),
    ]
    for i in range(0, len(actions), 2):
        columns = st.columns(2, gap="small")
        for col, (label, icon, key, prompt) in zip(columns, actions[i:i+2]):
            if col.button(label, icon=f":material/{icon}:", key=f"flow_quick_{key}", use_container_width=True):
                _add(prompt, ctx)
                st.rerun()


def render_messages():
    for i, m in enumerate(st.session_state.messages):
        content = html.escape(str(m.get("content", "")))
        time = html.escape(str(m.get("time", "")))
        if m["role"] == "user":
            st.markdown(f'<div class="fa-msg-user"><div>{content}</div></div>'
                        f'<div class="flow-chat-user-time">{time}</div>', unsafe_allow_html=True)
        else:
            reco = f'<div class="fa-ok">{html.escape(str(m["reco"]))}</div>' if m.get("reco") else ""
            st.markdown(f'<div class="fa-msg-bot"><div class="av">{_mascot("flow-chat-avatar")}</div>'
                        '<div class="flow-chat-answer"><div class="flow-chat-answer-name">FLOWAI Assistant</div>'
                        f'<div class="bub">{content}{reco}</div><div class="flow-chat-time">{time}</div></div></div>',
                        unsafe_allow_html=True)
            chart_data = m.get("chart_data")
            if m.get("chart") and chart_data is not None:
                st.caption(f"{m.get('chart_station', '')}역 예상 혼잡도")
                st.plotly_chart(congestion_bar(chart_data, height=170, compact=True),
                                config={"displayModeBar": False}, key=f"flow_chat_chart_{i}")


def render(ctx: dict, station_info: dict | None = None):
    st.session_state.setdefault("messages", [])
    station_info = station_info or {}
    with st.container(key="chatpanel"):
        with st.container(key="flow_chat_head"):
            h1, h2, h3 = st.columns([0.74, 0.13, 0.13], vertical_alignment="center", gap="small")
            h1.markdown(f'<div class="flow-chat-header">{_mascot("flow-chat-header-img")}'
                        '<div><div class="flow-chat-brand">FLOWAI</div>'
                        '<div class="flow-chat-subtitle">AI 교통 안내원</div></div></div>', unsafe_allow_html=True)
            if h2.button("", icon=":material/refresh:", key="chat_reset", help="대화 초기화", use_container_width=True):
                st.session_state.messages = []
                st.rerun()
            if h3.button("", icon=":material/close:", key="chat_close", help="닫기", use_container_width=True):
                st.session_state.chat_open = False
                st.rerun()
        with st.container(height=650, border=False, key="flow_chat_body"):
            if not st.session_state.messages:
                render_welcome()
                render_station(ctx, station_info)
                render_quick_actions(ctx)
                station = html.escape(str(ctx["station"]))
                st.markdown('<div class="flow-chat-first-message"><div class="flow-chat-answer-name">FLOWAI Assistant</div>'
                            f'{station}역을 선택하셨네요! 어떤 교통 정보가 궁금하신가요?</div>', unsafe_allow_html=True)
            else:
                render_station(ctx, station_info)
                render_messages()
        if prompt := st.chat_input("궁금한 교통 정보를 입력하세요.", key="chat_in"):
            _add(prompt, ctx)
            st.rerun()
        st.markdown('<div class="flow-chat-footer">AI Multi-Agent Transportation Service</div>', unsafe_allow_html=True)
