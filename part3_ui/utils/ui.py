"""공통 레이아웃 — 상단 헤더, 좌측 레일, 하단 범례 (모든 페이지에서 재사용)"""
import base64
from datetime import date
from pathlib import Path

import streamlit as st

from services.data import get_stations
from components.charts import CONGESTION_COLORS

ROOT = Path(__file__).resolve().parent.parent
ROBOT_IMG = ROOT / "assets" / "robot.png"  # 캐릭터 이미지 넣으면 자동 적용, 없으면 이모지


def inject_css():
    # st.html 사용: st.markdown은 CSS 선택자의 밑줄(_)을 마크다운 강조로 해석해 일부 규칙이 깨짐
    st.html(f"<style>{(ROOT / 'assets' / 'style.css').read_text(encoding='utf-8')}</style>")


def init_state():
    defaults = {"station": "종합운동장", "target_date": date.today(), "chat_open": False, "messages": []}
    for k, v in defaults.items():
        st.session_state.setdefault(k, v)


def robot_html() -> str:
    if ROBOT_IMG.exists():
        b64 = base64.b64encode(ROBOT_IMG.read_bytes()).decode()
        return f'<img src="data:image/png;base64,{b64}">'
    return "🤖"


TOP_NAV = [  # (key, page, 라벨, 아이콘)
    ("home", "pages/home.py", "홈", "home"),
    ("pred", "pages/prediction.py", "혼잡도 예측", "schedule"),
    ("event", "pages/events.py", "행사 정보", "calendar_month"),
    ("set", "pages/settings.py", "설정", "settings"),
]
RAIL_NAV = [
    ("home", "pages/home.py", "실시간 지도", "train"),  # 홈 = 실시간 지도
    ("pred", "pages/prediction.py", "혼잡도 예측", "bar_chart"),
    ("event", "pages/events.py", "행사 안내", "event"),
    ("my", "pages/mypage.py", "마이페이지", "person"),
]


def _link(prefix, key, active, page, label, icon):
    with st.container(key=f"{prefix}_{key}_{'on' if key == active else 'off'}"):
        st.page_link(page, label=label, icon=f":material/{icon}:")


def header(active: str):
    left, right = st.columns([1.15, 1], vertical_alignment="center")
    with left:
        st.markdown(
            '<div class="fa-logo"><div class="mark">🚇</div><div class="name">FlōAI</div>'
            '<div class="slogan">지하철도, 이제는 AI와 함께</div>'
            '<span class="demo-chip" title="A3 ML 모델 예측값과 서울시 API 실제 행사 데이터로 표시 중">실제 ML 예측</span></div>', unsafe_allow_html=True)
    with right:
        with st.container(key="topnav"):
            for col, (key, page, label, icon) in zip(st.columns(4), TOP_NAV):
                with col:
                    _link("top", key, active, page, label, icon)
    st.markdown('<div style="border-bottom:1px solid rgba(124,140,255,.22);margin:6px 0 14px"></div>',
                unsafe_allow_html=True)


def rail(active: str):
    with st.container(key="rail"):
        for key, page, label, icon in RAIL_NAV:
            _link("rail", key, None if st.session_state.chat_open else active, page, label, icon)
        key = "chat_on" if st.session_state.chat_open else "chat_off"
        with st.container(key=key):
            if st.button("AI 챗봇", icon=":material/chat:", key=f"btn_{key}"):
                # 챗봇은 홈(실시간 지도) 화면 오른쪽에 열림 (다시 누르면 닫힘)
                st.session_state.chat_open = not st.session_state.chat_open
                st.switch_page("pages/home.py")


def station_select():
    """역·날짜 선택 (페이지 상단에서 필요할 때 사용)"""
    c1, c2 = st.columns(2)
    stations = get_stations()
    st.session_state.station = c1.selectbox("역", stations, index=stations.index(st.session_state.station))
    st.session_state.target_date = c2.date_input("날짜", st.session_state.target_date)


def mi(name: str, cls: str = "") -> str:
    """HTML 안에서 쓰는 Material 아이콘 (Streamlit 내장 아이콘 폰트)"""
    return f'<span class="mi {cls}">{name}</span>'


def page_head(icon: str, title: str, desc: str):
    """페이지 제목 줄: 아이콘 + 제목 | 설명"""
    st.markdown(f'<div class="pg-head">{mi(icon, "pg-ic")}<b>{title}</b><i></i><span>{desc}</span></div>',
                unsafe_allow_html=True)


def placeholder(title: str, desc: str = "준비 중인 화면입니다."):
    """빈 페이지용 자리 표시"""
    st.markdown(f'<div class="fa-title">{title}</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="fa-card fa-empty">{desc}</div>', unsafe_allow_html=True)


def footer():
    # [C1/C2] 모델 혼잡 단계 및 공통 시각화 색상 적용
    dots = "".join(
        f'<span><span class="fa-dot" style="background:{c}"></span>{n}</span>'
        for n, c in CONGESTION_COLORS.items()
    )
    st.markdown(f'<div class="fa-footer"><div class="lg"><b>혼잡 단계 안내</b>{dots}</div>'
                f'<i>더 스마트한 이동, <b>FlōAI</b>와 함께하세요! ›</i></div>', unsafe_allow_html=True)


def shell(active: str = "home"):
    """페이지 공통 시작: CSS + 헤더 + (레일 | 본문) 컬럼 반환"""
    init_state()
    if active != "home":  # 챗봇 패널은 홈(실시간 지도) 화면에서만 열림
        st.session_state.chat_open = False
    inject_css()
    header(active)
    rail_col, main_col = st.columns([0.075, 0.925], gap="medium")
    with rail_col:
        rail(active)
    return main_col