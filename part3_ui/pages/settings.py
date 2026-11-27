"""
설정 화면 — 멤버 · 게스트 탭. 버튼을 누르면 utils/dialogs.py 의 팝업이 열린다

버튼 key
  멤버   : set_m_profile(회원 정보 수정) / set_m_password(비밀번호 변경) / set_m_logout(로그아웃)
  게스트 : set_g_login(로그인) / set_g_signup(회원가입)
  공통   : set_{m|g}_mode(화면 모드) / set_{m|g}_theme(색상 테마)
           set_{m|g}_terms(이용약관) / set_{m|g}_privacy(개인정보 처리방침) / set_{m|g}_version(버전 정보)
"""
import streamlit as st

from utils import dialogs as dlg
from utils.ui import footer, mi, page_head, shell


def card_title(icon: str, text: str):
    st.markdown(f'<div class="set-title">{mi(icon)}{text}</div>', unsafe_allow_html=True)


def row(label: str, key: str, action=None):
    """목록형 버튼: 왼쪽 글자 + 오른쪽 › / 누르면 action 팝업"""
    if st.button(label, key=key, icon=":material/chevron_right:", icon_position="right", use_container_width=True) \
            and action:
        action()


def display_card(p: str):
    with st.container(key=f"set_{p}_display"):
        card_title("palette", "화면 설정")
        with st.container(key=f"set_{p}_display_rows"):
            row("화면 모드", f"set_{p}_mode", dlg.dlg_mode)
            row("색상 테마", f"set_{p}_theme", dlg.dlg_theme)


def service_card(p: str):
    with st.container(key=f"set_{p}_service"):
        card_title("info", "서비스 정보")
        c1, c2, c3 = st.columns(3, gap="small")
        if c1.button("서비스 이용약관", key=f"set_{p}_terms", use_container_width=True):
            dlg.dlg_terms()
        if c2.button("개인정보 처리방침", key=f"set_{p}_privacy", use_container_width=True):
            dlg.dlg_privacy()
        if c3.button("서비스 버전 정보", key=f"set_{p}_version", use_container_width=True):
            dlg.dlg_version()


main = shell("set")
dlg.init_user_state()
with main:
    page_head("settings", "설정", "계정과 화면 환경을 설정할 수 있습니다.")

    with st.container(key="set_wrap"):
        member, guest = st.tabs(["멤버", "게스트"])

        # ---------- 멤버 ----------
        with member:
            a, b = st.columns(2, gap="small")
            with a:
                with st.container(key="set_m_account"):
                    card_title("person", "계정 설정")
                    with st.container(key="set_m_account_rows"):
                        row("회원 정보 수정", "set_m_profile", dlg.dlg_profile)
                        row("비밀번호 변경", "set_m_password", dlg.dlg_password)
                        row("로그아웃", "set_m_logout", dlg.dlg_logout)
            with b:
                display_card("m")
            service_card("m")

        # ---------- 게스트 ----------
        with guest:
            a, b = st.columns(2, gap="small")
            with a:
                with st.container(key="set_g_account"):
                    card_title("person", "계정 안내")
                    if st.session_state.user["logged_in"]:
                        st.success(f"{st.session_state.user['name']}님으로 로그인되어 있습니다.")
                    if st.button("로그인", key="set_g_login", type="primary", use_container_width=True):
                        dlg.dlg_login()
                    if st.button("회원가입", key="set_g_signup", use_container_width=True):
                        dlg.dlg_signup()
            with b:
                display_card("g")
            service_card("g")

    footer()
