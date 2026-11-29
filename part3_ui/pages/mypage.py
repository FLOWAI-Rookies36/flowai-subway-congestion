"""
마이페이지 화면 (UI 레이아웃 설계 단계)

- 버튼 동작은 utils/dialogs.py 팝업 (회원 서버 연동 전: 이 세션 안에서만 유지)
- 이용 횟수·기록은 혼잡도 예측 실행 / 행사 조회 / 챗봇 질문 시 자동 기록
- 버튼·토글 key (기능은 추후 구현)
    my_edit / my_alarm / my_logout       : 프로필 버튼
    my_add_station                       : 관심 지하철역 추가
    my_history_all                       : 전체 기록 보기
    my_noti_station / my_noti_event / my_noti_warn : 맞춤 알림 토글
"""
import streamlit as st

from utils import dialogs as dlg
from utils.ui import footer, mi, page_head, shell


def stat(icon: str, label: str, value: str = "- 회") -> str:
    return (f'<div class="my-stat"><div class="my-ic">{mi(icon)}</div>'
            f'<div class="my-stat-r"><div class="my-stat-l">{label}</div><div class="my-stat-v">{value}</div></div></div>')


def title(icon: str, text: str) -> str:
    return f'<div class="fl-title">{mi(icon)}{text}</div>'


main = shell("my")
dlg.init_user_state()
user, usage = st.session_state.user, st.session_state.usage
with main:
    page_head("person", "마이페이지", "내 정보 관리와 서비스 이용 현황을 확인할 수 있습니다.")

    # ---------- 프로필 ----------
    with st.container(key="my_profile"):
        p1, p2 = st.columns([2.4, 1], vertical_alignment="center")
        p1.markdown(f'<div class="my-prof"><div class="my-avatar">{mi("person")}</div>'
                    f'<div><div class="my-name">{user["name"]}</div>'
                    f'<div class="my-sub">{user["email"] or "서비스를 더 편리하게 이용해보세요!"}</div></div></div>',
                    unsafe_allow_html=True)
        with p2:
            b1, b2, b3 = st.columns(3, gap="small")
            if b1.button("내 정보 수정", icon=":material/edit:", key="my_edit", use_container_width=True):
                dlg.dlg_profile()
            if b2.button("알림 설정", icon=":material/notifications:", key="my_alarm", use_container_width=True):
                dlg.dlg_alarm()
            if b3.button("로그아웃", icon=":material/logout:", key="my_logout", use_container_width=True):
                dlg.dlg_logout()

    # ---------- 내 이용 요약 | 관심 지하철역 ----------
    r1, r2 = st.columns([1.1, 1], gap="small")
    with r1:
        with st.container(key="my_summary"):
            st.markdown(title("bar_chart", "내 이용 요약") + '<div class="my-stats">'
                        + stat("train", "혼잡도 예측 조회", f"{usage['pred']} 회")
                        + stat("calendar_month", "행사 정보 조회", f"{usage['event']} 회")
                        + stat("chat", "AI 챗봇 이용", f"{usage['chat']} 회") + "</div>", unsafe_allow_html=True)
    with r2:
        with st.container(key="my_fav"):
            h1, h2 = st.columns([1, 1], vertical_alignment="center")
            h1.markdown(title("star", "관심 지하철역"), unsafe_allow_html=True)
            with h2:
                if st.button("지하철역 추가", icon=":material/add:", key="my_add_station", type="primary"):
                    dlg.dlg_add_station()
            favs = st.session_state.fav_stations
            if not favs:
                st.markdown(f'<div class="my-empty">{mi("train")}<span>등록된 관심 지하철역이 없습니다.</span></div>',
                            unsafe_allow_html=True)
            else:
                with st.container(key="my_fav_chips"):
                    cols = st.columns(5, gap="small")
                    for i, name in enumerate(favs):
                        if cols[i].button(f"{name} ✕", key=f"fav_del_{name}", help="눌러서 삭제", use_container_width=True):
                            favs.remove(name)
                            st.rerun()

    # ---------- 나의 이용 기록 | 맞춤 알림 설정 ----------
    r3, r4 = st.columns([1.15, 1], gap="small")
    with r3:
        with st.container(key="my_history"):
            h1, h2 = st.columns([1, 1], vertical_alignment="center")
            h1.markdown(title("history", "나의 이용 기록"), unsafe_allow_html=True)
            with h2:
                if st.button("전체 기록 보기", icon=":material/chevron_right:", icon_position="right",
                             key="my_history_all"):
                    dlg.dlg_history()
            hist = st.session_state.history[:5]
            rows = "".join(f"<tr><td>{h['date']}</td><td>{h['service']}</td><td>{h['detail']}</td></tr>" for h in hist)
            rows += "".join("<tr><td>-</td><td>-</td><td>-</td></tr>" for _ in range(5 - len(hist)))
            st.markdown(f'<table class="my-table"><thead><tr><th>날짜</th><th>이용 서비스</th><th>조회 내용</th>'
                        f'</tr></thead><tbody>{rows}</tbody></table>', unsafe_allow_html=True)
    with r4:
        with st.container(key="my_noti"):
            st.markdown(title("notifications", "맞춤 알림 설정"), unsafe_allow_html=True)
            noti = st.session_state.noti

            def _save_noti(k):
                noti[k] = st.session_state[f"my_noti_{k}"]
                st.toast(f"알림 설정이 {'켜졌' if noti[k] else '꺼졌'}습니다.", icon="🔔")

            for k, icon, name, desc in dlg.NOTI_ITEMS:
                with st.container(key=f"my_noti_{k}_row"):
                    a, b = st.columns([1, 0.16], vertical_alignment="center")
                    a.markdown(f'<div class="my-noti"><div class="my-ic">{mi(icon)}</div>'
                               f'<div><b>{name}</b><span>{desc}</span></div></div>', unsafe_allow_html=True)
                    b.toggle(name, value=noti[k], key=f"my_noti_{k}", label_visibility="collapsed",
                             on_change=_save_noti, args=(k,))

    footer()
