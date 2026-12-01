"""
FLOWAI Assistant 챗봇 패널 UI (C1) — 홈 화면 오른쪽에 열림
답변 생성은 services/agent.py 의 chat() (B1/B2 담당)을 호출한다.
"""
import base64
import html
import re
import time
from datetime import datetime
from pathlib import Path

import streamlit as st

from components.charts import congestion_bar
from components.subway_map import LINE_COLORS
from services.agent import chat
from services.data import get_stations
from utils.dialogs import log_usage

MASCOT = Path(__file__).resolve().parent.parent / "assets" / "flowai_mascot.webp"
BUSY_TIMEOUT = 120  # 같은 질문 중복 처리 방지 대기 한도(초)


def _mascot(css_class: str) -> str:
    if MASCOT.is_file():
        encoded = base64.b64encode(MASCOT.read_bytes()).decode("ascii")
        return f'<img class="{css_class}" src="data:image/webp;base64,{encoded}" alt="FLOWAI AI 교통 안내원">'
    return f'<span class="{css_class}">🤖</span>'


def find_stations(text: str, limit: int = 2) -> list[str]:
    """질문·답변 글에서 실제 역 목록에 있는 역 이름만 찾는다 (긴 이름 우선, 등장 순서, 최대 limit개)"""
    text = str(text or "")
    found, used = [], [False] * len(text)
    for name in sorted(set(get_stations()), key=len, reverse=True):
        if len(name) < 2:
            continue
        start = text.find(name)
        while start != -1:
            end = start + len(name)
            if not any(used[start:end]):  # '강남구청' 안의 '강남'처럼 겹치는 짧은 이름은 제외
                found.append((start, name))
                used[start:end] = [True] * len(name)
                break
            start = text.find(name, end)
    ordered = []
    for _, name in sorted(found):
        if name not in ordered:
            ordered.append(name)
    return ordered[:limit]


def md_html(text: str) -> str:
    """[C1] 에이전트 답변의 기본 마크다운(굵게·목록·링크·줄바꿈)만 안전하게 HTML로 변환 (원문은 먼저 escape)"""
    out, items = [], []

    def inline(line: str) -> str:
        line = html.escape(line)
        line = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", line)
        return re.sub(r"\[([^\]]+)\]\((https?://[^\s)]+)\)",
                      r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>', line)

    def flush():
        if items:
            out.append('<ul class="flow-md-ul">' + "".join(f"<li>{i}</li>" for i in items) + "</ul>")
            items.clear()

    for raw in str(text or "").strip().splitlines():
        line = raw.strip()
        heading = re.match(r"^#{1,6}\s+(.*)", line)
        if heading:  # ### 제목 → 굵은 소제목
            flush()
            out.append(f'<div class="flow-md-h">{inline(heading.group(1))}</div>')
            continue
        if re.fullmatch(r"[-*_]{3,}", line):  # --- 구분선은 생략
            flush()
            continue
        bullet = re.match(r"^[*\-•]\s+(.*)", line)
        if bullet:
            items.append(inline(bullet.group(1)))
            continue
        flush()
        if line:
            out.append(f"<div>{inline(line)}</div>")
    flush()
    return "".join(out)


def _add(prompt: str, ctx: dict):
    ss = st.session_state
    now = datetime.now().strftime("%H:%M")
    # [C1] 같은 질문이 이미 처리 중이면(화면 자동 갱신으로 입력이 다시 들어온 경우) 새로 호출하지 않고 끝날 때까지 기다린다
    busy = ss.get("_chat_busy")
    if busy and busy.get("prompt") == prompt and time.time() - busy.get("t", 0) < BUSY_TIMEOUT:
        while ss.get("_chat_busy") and time.time() - busy.get("t", 0) < BUSY_TIMEOUT:
            time.sleep(0.5)
        return
    msgs = ss.messages
    # 답변 없이 같은 질문이 마지막에 남아 있으면 질문을 다시 쌓지 않는다
    if not (msgs and msgs[-1].get("role") == "user" and msgs[-1].get("content") == prompt):
        msgs.append({"role": "user", "content": prompt, "time": now})
        log_usage("chat", "AI 챗봇", prompt[:30] + ("…" if len(prompt) > 30 else ""))
    history = [{"role": m["role"], "content": m["content"]} for m in msgs]
    ss._chat_busy = {"prompt": prompt, "t": time.time()}
    try:
        reply = chat(history, ctx)
    except Exception as e:  # 에이전트 오류가 화면 전체를 멈추지 않도록
        reply = {"content": f"답변 생성 중 오류가 발생했어요. 잠시 후 다시 시도해 주세요. ({type(e).__name__})"}
    finally:
        ss.pop("_chat_busy", None)
    message = {**reply, "role": "assistant", "time": now,
               "stations": find_stations(prompt + " " + str(reply.get("content", "")))}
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


def render_station_bar(ctx: dict, station_info: dict):
    """[C1] 대화 중에는 선택 역을 한 줄 띠로 작게 표시 (대화 영역 확보)"""
    station = html.escape(str(ctx["station"]))
    badges = "".join(
        f'<span class="flow-line-badge" style="background:{LINE_COLORS.get(line, "#7a8580")};'
        f'padding:1px 7px;font-size:11px">{html.escape(str(line))}</span>'
        for line in (station_info.get("lines") or [])
    )
    date = html.escape(str(ctx["date"]))
    st.markdown(
        '<div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding:7px 12px;'
        'margin-bottom:6px;border:1px solid #d9e4dd;border-left:4px solid #5a9e63;border-radius:10px;'
        'background:#f6faf7;font-size:13px">'
        f'<b style="font-size:14px">{station}역</b>{badges}'
        f'<span style="color:#7a8580;margin-left:auto">조회 {date}</span></div>',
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


def _goto_map(name: str):
    """[C1] 챗봇 답변의 역 → 홈 지도·역 정보·그래프 대상 변경 (버튼 콜백)"""
    ss = st.session_state
    ss.sel_station = ss.station = name
    ss.sel_pt = None
    ss.map_sel_id = ss.sel_pt_line = None
    ss.map_view = "station"
    ss.map_nonce = ss.get("map_nonce", 0) + 1
    st.toast(f"{name}역으로 지도와 역 정보를 이동했습니다", icon=":material/location_on:")


def _goto_pred(name: str):
    """[C1] 챗봇 답변의 역 → 혼잡도 예측 화면 (행사 안내에서 넘기는 방식과 동일)"""
    ss = st.session_state
    target = ss.get("target_date")
    ss.pr_result = {"station": name, "date": target, "slot": "전체 (0~23시)"}
    ss.ev_overlap_ctx = {"station": name, "date": target}  # 예측 화면이 호선을 자동으로 맞추는 조건
    ss.chat_goto_pred = True


def render_actions(m: dict, i: int):
    for j, name in enumerate(m.get("stations") or []):
        c1, c2 = st.columns(2, gap="small")
        c1.button(f"{name}역 지도에서 보기", icon=":material/location_on:", key=f"flow_goto_map_{i}_{j}",
                  on_click=_goto_map, args=(name,), use_container_width=True)
        c2.button(f"{name}역 혼잡도 예측", icon=":material/bar_chart:", key=f"flow_goto_pred_{i}_{j}",
                  on_click=_goto_pred, args=(name,), use_container_width=True)


def render_messages():
    for i, m in enumerate(st.session_state.messages):
        time = html.escape(str(m.get("time", "")))
        if m["role"] == "user":
            content = html.escape(str(m.get("content", "")))
            st.markdown(f'<div class="fa-msg-user"><div>{content}</div></div>'
                        f'<div class="flow-chat-user-time">{time}</div>', unsafe_allow_html=True)
        else:
            content = md_html(m.get("content", ""))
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
            render_actions(m, i)


def render(ctx: dict, station_info: dict | None = None):
    st.session_state.setdefault("messages", [])
    if st.session_state.pop("chat_goto_pred", False):
        st.switch_page("pages/prediction.py")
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
                render_station_bar(ctx, station_info)
                st.markdown('<style>.flow-md-ul{margin:4px 0 4px 18px;padding:0}'
                            '.flow-md-ul li{margin:2px 0}'
                            '.flow-md-h{font-weight:700;margin:10px 0 2px}</style>', unsafe_allow_html=True)
                render_messages()
        if prompt := st.chat_input("궁금한 교통 정보를 입력하세요.", key="chat_in"):
            _add(prompt, ctx)
            st.rerun()
        st.markdown('<div class="flow-chat-footer">AI Multi-Agent Transportation Service</div>', unsafe_allow_html=True)
