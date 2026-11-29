"""
공통 팝업(dialog) 모음 — 설정·마이페이지 버튼 동작 (C1)

※ 회원·로그인·알림은 아직 서버/DB 가 없으므로 이 세션 안에서만 유지된다 (새로고침 시 초기화).
※ 비밀번호는 어디에도 저장하지 않는다.
"""
from datetime import date

import streamlit as st

from services.data import get_stations

APP_VERSION = "0.1.0"
RELEASE_DATE = "2026-11-27"


def _user() -> dict:
    return st.session_state.setdefault("user", {"logged_in": False, "name": "FlōAI 사용자", "email": ""})


def init_user_state():
    _user()
    st.session_state.setdefault("fav_stations", [])
    st.session_state.setdefault("ui_mode", "라이트 모드")
    st.session_state.setdefault("ui_theme", "그린 (기본)")
    st.session_state.setdefault("usage", {"pred": 0, "event": 0, "chat": 0})
    st.session_state.setdefault("history", [])
    st.session_state.setdefault("noti", {"station": False, "event": False, "warn": False})


NOTI_ITEMS = [  # (키, 아이콘, 이름, 설명)
    ("station", "train", "관심 역 혼잡도 안내", "관심 지하철역의 혼잡도 변화 시 알림"),
    ("event", "calendar_month", "관심 행사 알림", "관심 지역의 주요 행사 일정 안내"),
    ("warn", "warning", "혼잡 주의 알림", "특정 시간대의 혼잡도 상승 시 알림"),
]


def log_usage(kind: str, service: str, detail: str):
    """이용 기록 남기기 (마이페이지 '나의 이용 기록'에 표시)"""
    init_user_state()
    st.session_state.usage[kind] = st.session_state.usage.get(kind, 0) + 1
    st.session_state.history.insert(0, {"date": date.today().strftime("%Y-%m-%d"), "service": service, "detail": detail})


# ---------------- 계정 ----------------
@st.dialog("회원 정보 수정")
def dlg_profile():
    u = _user()
    name = st.text_input("이름(닉네임)", value=u["name"])
    email = st.text_input("이메일", value=u["email"], placeholder="example@email.com")
    if st.button("저장", type="primary", use_container_width=True):
        u["name"], u["email"] = name.strip() or "FlōAI 사용자", email.strip()
        st.toast("회원 정보가 저장되었습니다.", icon="✅")
        st.rerun()


@st.dialog("비밀번호 변경")
def dlg_password():
    cur = st.text_input("현재 비밀번호", type="password")
    new = st.text_input("새 비밀번호 (8자 이상)", type="password")
    chk = st.text_input("새 비밀번호 확인", type="password")
    if st.button("변경", type="primary", use_container_width=True):
        if not cur or not new:
            st.error("비밀번호를 입력해 주세요.")
        elif len(new) < 8:
            st.error("새 비밀번호는 8자 이상이어야 합니다.")
        elif new != chk:
            st.error("새 비밀번호가 일치하지 않습니다.")
        else:
            st.success("비밀번호 변경 요청이 완료되었습니다. (회원 서버 연동 전 데모)")


@st.dialog("로그아웃")
def dlg_logout():
    st.write("로그아웃 하시겠습니까?")
    c1, c2 = st.columns(2)
    if c1.button("취소", use_container_width=True):
        st.rerun()
    if c2.button("로그아웃", type="primary", use_container_width=True):
        st.session_state.user = {"logged_in": False, "name": "FlōAI 사용자", "email": ""}
        st.toast("로그아웃 되었습니다.", icon="👋")
        st.rerun()


@st.dialog("로그인")
def dlg_login():
    email = st.text_input("이메일", placeholder="example@email.com")
    pw = st.text_input("비밀번호", type="password")
    if st.button("로그인", type="primary", use_container_width=True):
        if not email or not pw:
            st.error("이메일과 비밀번호를 입력해 주세요.")
        else:
            u = _user()
            u.update(logged_in=True, email=email, name=email.split("@")[0])
            st.toast(f"{u['name']}님, 환영합니다!", icon="✅")
            st.rerun()
    st.caption("※ 회원 서버 연동 전 데모: 입력한 이메일로 이 세션에서만 로그인됩니다.")


@st.dialog("회원가입")
def dlg_signup():
    name = st.text_input("이름(닉네임)")
    email = st.text_input("이메일", placeholder="example@email.com")
    pw = st.text_input("비밀번호 (8자 이상)", type="password")
    pw2 = st.text_input("비밀번호 확인", type="password")
    agree = st.checkbox("서비스 이용약관 및 개인정보 처리방침에 동의합니다. (필수)")
    if st.button("가입하기", type="primary", use_container_width=True):
        if not (name and email and pw):
            st.error("모든 항목을 입력해 주세요.")
        elif "@" not in email:
            st.error("이메일 형식을 확인해 주세요.")
        elif len(pw) < 8 or pw != pw2:
            st.error("비밀번호는 8자 이상이며 두 번 모두 같아야 합니다.")
        elif not agree:
            st.error("약관에 동의해 주세요.")
        else:
            _user().update(logged_in=True, name=name, email=email)
            st.toast("회원가입이 완료되었습니다.", icon="🎉")
            st.rerun()


# ---------------- 화면 설정 ----------------
@st.dialog("화면 모드")
def dlg_mode():
    opts = ["라이트 모드", "다크 모드", "시스템 설정 따르기"]
    v = st.radio("화면 모드 선택", opts, index=opts.index(st.session_state.ui_mode))
    st.caption("※ 다크 모드 디자인은 준비 중이며, 선택값은 저장됩니다.")
    if st.button("적용", type="primary", use_container_width=True):
        st.session_state.ui_mode = v
        st.toast(f"화면 모드: {v}", icon="🖥️")
        st.rerun()


@st.dialog("색상 테마")
def dlg_theme():
    opts = ["그린 (기본)", "블루", "퍼플"]
    v = st.radio("포인트 색상 선택", opts, index=opts.index(st.session_state.ui_theme), horizontal=True)
    st.caption("※ 추가 테마 디자인은 준비 중이며, 선택값은 저장됩니다.")
    if st.button("적용", type="primary", use_container_width=True):
        st.session_state.ui_theme = v
        st.toast(f"색상 테마: {v}", icon="🎨")
        st.rerun()


# ---------------- 마이페이지 ----------------
@st.dialog("알림 설정")
def dlg_alarm():
    noti = st.session_state.noti
    vals = {k: st.toggle(name, value=noti[k], key=f"dlg_noti_{k}") for k, _, name, _ in NOTI_ITEMS}
    st.caption("※ 알림 발송은 서버 연동 후 제공됩니다. 설정값은 저장됩니다.")
    if st.button("저장", type="primary", use_container_width=True):
        noti.update(vals)
        st.toast("알림 설정이 저장되었습니다.", icon="🔔")
        st.rerun()


@st.dialog("관심 지하철역 추가")
def dlg_add_station():
    favs = st.session_state.fav_stations
    pick = st.selectbox("지하철역", [s for s in get_stations() if s not in favs], index=None,
                        placeholder="역 이름을 검색하세요")
    if st.button("추가", type="primary", use_container_width=True, disabled=pick is None):
        if len(favs) >= 5:
            st.error("관심 지하철역은 최대 5개까지 등록할 수 있습니다.")
        else:
            favs.append(pick)
            st.toast(f"{pick}역을 관심 지하철역에 추가했습니다.", icon="⭐")
            st.rerun()


@st.dialog("나의 이용 기록", width="large")
def dlg_history():
    hist = st.session_state.history
    if not hist:
        st.info("아직 이용 기록이 없습니다.")
    else:
        st.dataframe([{"날짜": h["date"], "이용 서비스": h["service"], "조회 내용": h["detail"]} for h in hist],
                     hide_index=True, use_container_width=True)
        if st.button("기록 전체 삭제", use_container_width=True):
            st.session_state.history = []
            st.session_state.usage = {"pred": 0, "event": 0, "chat": 0}
            st.rerun()


# ---------------- 서비스 정보 ----------------
TERMS = """
**FlōAI 서비스 이용약관**

시행일: 2026년 11월 27일 · 버전 0.1

**제1조 (목적)**
이 약관은 FlōAI 팀(SK쉴더스 루키즈 모듈 프로젝트 FLOWAI 팀, 이하 "팀")이 제공하는 FlōAI 서비스(이하 "서비스")의 이용 조건과 절차, 이용자와 팀의 권리·의무를 정하는 것을 목적으로 합니다.

**제2조 (서비스 내용)**
1. 서비스는 공공데이터와 인공지능을 활용해 지하철역 혼잡도 예측, 행사 정보, AI 챗봇 안내를 제공합니다.
2. 서비스는 교육 과정에서 제작된 **비상업적 프로토타입**이며, 사전 예고 없이 기능이 변경되거나 중단될 수 있습니다.

**제3조 (정보의 성격과 책임의 한계)**
1. 서비스가 제공하는 혼잡도 예측과 추천 시간은 과거 데이터를 바탕으로 한 **참고 정보**이며, 실제 혼잡 상황과 다를 수 있습니다.
2. AI 챗봇의 답변은 자동 생성된 내용으로 부정확할 수 있습니다. 중요한 이동 결정은 철도 운영기관의 공식 안내를 함께 확인해 주세요.
3. 팀은 서비스 정보를 이용해 발생한 손해에 대해 법령이 허용하는 범위에서 책임을 지지 않습니다.

**제4조 (이용자의 의무)**
이용자는 다음 행위를 해서는 안 됩니다.
- 서비스를 비정상적인 방법으로 이용하거나 시스템 운영을 방해하는 행위
- 챗봇에 타인의 개인정보, 불법·유해 정보를 입력하는 행위
- 서비스 내용을 무단으로 복제·배포·상업적으로 이용하는 행위

**제5조 (데이터 출처와 저작권)**
1. 서비스는 서울 열린데이터광장, 공공데이터포털 등의 공공데이터를 각 이용 조건(공공누리 등)에 따라 출처를 밝혀 사용합니다.
2. 지도 배경은 각 지도 제공자의 이용 조건에 따르며, 화면에 출처를 표시합니다.
3. 서비스의 화면 디자인과 소스코드에 대한 권리는 팀에 있습니다.

**제6조 (약관의 변경)**
팀은 필요한 경우 약관을 변경할 수 있으며, 변경 내용은 서비스 화면에 공지합니다.

**부칙** 이 약관은 2026년 11월 27일부터 적용합니다.
"""

PRIVACY = """
**FlōAI 개인정보 처리방침**

시행일: 2026년 11월 27일 · 버전 0.1

FlōAI 팀(이하 "팀")은 이용자의 개인정보를 중요하게 생각하며, 「개인정보 보호법」 등 관련 법령을 준수합니다.

**1. 수집하는 개인정보 항목**
| 구분 | 항목 | 수집 시점 |
|---|---|---|
| 회원 정보(선택) | 이름(닉네임), 이메일 | 회원가입·정보 수정 시 |
| 서비스 이용 정보 | 관심 지하철역, 알림 설정, 화면 설정, 이용 기록 | 서비스 이용 시 |
| 챗봇 대화 | 사용자가 입력한 질문 내용 | 챗봇 이용 시 |

※ 현재 프로토타입 버전은 별도 회원 서버를 운영하지 않으며, 위 정보는 **이용 중인 브라우저 세션에만 임시 보관**되고 화면을 새로고침하거나 종료하면 삭제됩니다.

※ 비밀번호는 저장하지 않습니다.

**2. 개인정보의 이용 목적**
- 관심 지하철역 맞춤 정보 제공, 화면·알림 설정 유지
- 챗봇 답변 생성 및 서비스 품질 개선

**3. 개인정보의 제3자 제공 및 처리 위탁**
- 챗봇 답변 생성을 위해 사용자가 입력한 질문 내용이 **OpenAI(미국)의 API**로 전송될 수 있습니다.
- 그 밖에 이용자의 동의 없이 개인정보를 제3자에게 제공하지 않습니다.

**4. 보유 및 이용 기간**
- 세션 종료 시 즉시 삭제됩니다.
- 향후 회원 서버를 운영하는 경우, 회원 탈퇴 시 지체 없이 파기하며 보유 기간은 이 방침을 개정해 안내합니다.

**5. 이용자의 권리**
이용자는 언제든지 자신의 정보를 조회·수정·삭제할 수 있습니다. (마이페이지 · 설정 메뉴)

**6. 챗봇 이용 시 주의사항**
주민등록번호, 계좌번호, 연락처 등 **민감한 개인정보를 챗봇에 입력하지 마세요.**

**7. 개인정보 보호 책임자**
FlōAI 팀 (SK쉴더스 루키즈 모듈 프로젝트 FLOWAI 팀) · 문의: 팀 GitHub 저장소 이슈

**8. 방침의 변경**
이 방침이 변경되는 경우 서비스 화면에 공지합니다.
"""


@st.dialog("서비스 이용약관", width="large")
def dlg_terms():
    st.markdown(TERMS)


@st.dialog("개인정보 처리방침", width="large")
def dlg_privacy():
    st.markdown(PRIVACY)


@st.dialog("서비스 버전 정보")
def dlg_version():
    st.markdown(f"""
### 🚇 FlōAI
**지하철도, 이제는 AI와 함께**

| 항목 | 내용 |
|---|---|
| 버전 | v{APP_VERSION} (프로토타입) |
| 업데이트 | {RELEASE_DATE} |
| 프로젝트 | SK쉴더스 루키즈 모듈 프로젝트 · FLOWAI 팀 |
| 주요 기능 | 행사일 지하철역 하차 인원 예측, 혼잡 시간대 안내, 행사 정보, AI 챗봇 |
| 개발 환경 | Python · Streamlit · Plotly · Pydeck · OpenAI API |

**데이터 출처**
- 서울 열린데이터광장 — 서울시 역사마스터 정보, 지하철 승하차 인원, 문화행사 정보 (공공누리 출처표시)
- 공공데이터포털 — 전국 도시철도 역사정보
- 지도 배경 — © CARTO, © OpenStreetMap contributors

※ 예측 결과는 참고용 정보이며 실제와 다를 수 있습니다.
""")
