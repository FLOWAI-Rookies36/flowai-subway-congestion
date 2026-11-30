"""
FlōAI Assistant 챗봇 패널 UI (C1) — 홈 화면 오른쪽에 열림
답변 생성은 services/agent.py 의 chat() (B1/B2 담당)을 호출한다.
"""
import html
from datetime import datetime

import streamlit as st

from components.charts import congestion_bar
from services.agent import chat
from utils.dialogs import log_usage

def _add(prompt: str, ctx: dict):
    now = datetime.now().strftime("%H:%M")
    st.session_state.messages.append({"role": "user", "content": prompt, "time": now})
    log_usage("chat", "AI 챗봇", prompt[:30] + ("…" if len(prompt) > 30 else ""))
    history = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages]
    try:
        reply = chat(history, ctx)
    except Exception as e:  # 에이전트 오류가 화면 전체를 멈추지 않도록
        reply = {"content": f"답변 생성 중 오류가 발생했어요. 잠시 후 다시 시도해 주세요. ({type(e).__name__})"}
    st.session_state.messages.append({"role": "assistant", "time": now, **reply})


def render(ctx: dict):
    with st.container(key="chatpanel"):
        h1, h2 = st.columns([0.82, 0.18], vertical_alignment="center")
        h1.markdown('<div class="fa-chat-hd"><div class="bot">🤖</div><div><div class="t">FlōAI Assistant</div>'
                    '<div class="s">지하철 혼잡도, 행사, 이동 시간을 대화로 알려드려요!</div></div></div>',
                    unsafe_allow_html=True)
        b1, b2 = h2.columns(2)
        if b1.button("", icon=":material/refresh:", key="chat_reset", help="대화 초기화"):
            st.session_state.messages = []
            st.rerun()
        if b2.button("", icon=":material/close:", key="chat_close", help="닫기"):
            st.session_state.chat_open = False
            st.rerun()

        box = st.container(height=620, border=False)
        with box:
            for m in st.session_state.messages:
                if m["role"] == "user":
                    st.markdown(f'<div class="fa-msg-user"><div>{html.escape(m["content"])}</div></div>',
                                unsafe_allow_html=True)
                else:
                    reco = f'<div class="fa-ok">✅ {m["reco"]}</div>' if m.get("reco") else ""
                    st.markdown(f'<div class="fa-msg-bot"><div class="av">🤖</div><div class="bub">'
                                f'{html.escape(m["content"])}<br>{reco}</div></div>', unsafe_allow_html=True)
                    if m.get("chart"):
                        d = ctx["df"][(ctx["df"]["hour"] >= 12) & (ctx["df"]["hour"] <= 21)]
                        st.caption(f"📊 {ctx['station']}역 예상 혼잡도")
                        st.plotly_chart(congestion_bar(d, height=170, compact=True),
                                        config={"displayModeBar": False}, key=f"mini{id(m)}")

        if prompt := st.chat_input("메시지를 입력하세요...", key="chat_in"):
            _add(prompt, ctx)
            st.rerun()
