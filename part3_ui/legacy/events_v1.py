"""
행사 정보 화면

- 영역: 조회 필터(ev_filter) / 행사 일정 캘린더(ev_calendar) / 행사 목록(ev_list)
- 예시 데이터 없음. 목록 카드는 자리 표시용 틀(행사 제목·기간·장소·유형)만 표시
- [A2] 서울시 문화행사 OpenAPI 연동 시:
    필터 선택값  → st.session_state["ev_station"], ["ev_date"], ["ev_type"]
    조회 버튼    → st.session_state["ev_search"] (True일 때 조회)
    목록 데이터  → event_card() 에 실제 값 전달
- [C2] '지도로 보기' 선택 시 → area_ev_map 영역에 네이버 지도 렌더링
"""
import calendar
import os
from datetime import date

import streamlit as st

from components import naver_map, subway_map
from services.data import get_events
from utils.dialogs import log_usage
from utils.ui import footer, shell

# ---------- 아이콘 (인라인 SVG) ----------
ICON_IMG = ('<svg width="44" height="44" viewBox="0 0 24 24" fill="none" stroke="#9aa8a2" stroke-width="1.6">'
            '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/>'
            '<path d="M3 18l5-5 4 4 3-3 6 6"/></svg>')
ICON_CAL = ('<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#27ae6a" stroke-width="1.8">'
            '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>')
ICON_PIN = ('<svg width="18" height="18" viewBox="0 0 24 24" fill="#27ae6a">'
            '<path d="M12 2a7 7 0 0 0-7 7c0 5 7 13 7 13s7-8 7-13a7 7 0 0 0-7-7zm0 9.5A2.5 2.5 0 1 1 12 6.5a2.5 2.5 0 0 1 0 5z"/></svg>')


def event_card(title="행사 제목", period="행사 기간", place="행사 장소 (지하철역)", etype="행사 유형") -> str:
    """행사 목록 카드 1개 (지금은 자리 표시용 기본값)"""
    return f"""
    <div class="ev-card">
      <div class="ev-thumb">{ICON_IMG}</div>
      <div class="ev-info">
        <div class="ev-title">{title}</div>
        <div class="ev-meta">{ICON_CAL}<span>{period}</span></div>
        <div class="ev-meta">{ICON_PIN}<span>{place}</span></div>
      </div>
      <div class="ev-type">{etype}</div>
    </div>"""


main = shell("event")
st.session_state.setdefault("ev_month", date.today().replace(day=1))
st.session_state.setdefault("ev_filters", {})

events_all = get_events()          # [A2] 서울시 문화행사 OpenAPI 결과로 교체 (현재 예시 데이터)
WEEKDAY = "월화수목금토일"


def apply_filters(df, f):
    if f.get("station"):
        df = df[df["station"] == f["station"]]
    if f.get("date"):
        df = df[df["date"] == f["date"]]
    if f.get("type"):
        df = df[df["event_type"] == f["type"]]
    return df.sort_values(["date", "start"])


with main:
    # ---------- 페이지 제목 ----------
    st.markdown(f'<div class="ev-head">{ICON_CAL.replace("18", "32")}<b>행사 정보</b>'
                '<span>지하철역 주변의 주요 행사와 일정을 확인해보세요.</span></div>', unsafe_allow_html=True)

    # ---------- 조회 필터 (조회 버튼을 눌러야 적용) ----------
    with st.container(key="ev_filter"):
        f1, f2, f3, f4 = st.columns([1, 1, 1, 0.62], gap="medium", vertical_alignment="center")
        st_opt = sorted(events_all["station"].unique())
        dt_opt = sorted(events_all["date"].unique())
        ty_opt = sorted(events_all["event_type"].unique())
        sel_st = f1.selectbox("지하철역", st_opt, index=None, placeholder="📍  지하철역 선택 (전체)",
                              label_visibility="collapsed", key="ev_station")
        sel_dt = f2.selectbox("날짜", dt_opt, index=None, placeholder="🗓️  날짜 선택 (전체)",
                              format_func=lambda d: f"{d:%m/%d} ({WEEKDAY[d.weekday()]})",
                              label_visibility="collapsed", key="ev_date")
        sel_ty = f3.selectbox("행사 유형", ty_opt, index=None, placeholder="🏷️  행사 유형 선택 (전체)",
                              label_visibility="collapsed", key="ev_type")
        if f4.button("행사 조회", icon=":material/search:", type="primary", use_container_width=True,
                     key="ev_search_btn"):
            st.session_state.ev_filters = {"station": sel_st, "date": sel_dt, "type": sel_ty}
            log_usage("event", "행사 정보", " · ".join(x for x in [sel_st and f"{sel_st}역", sel_dt and f"{sel_dt:%m/%d}", sel_ty]
                                                    if x) or "전체 조회")
            if sel_dt:
                st.session_state.ev_month = sel_dt.replace(day=1)

    events = apply_filters(events_all, st.session_state.ev_filters)
    left, right = st.columns([1, 1.95], gap="medium")

    # ---------- 행사 일정 캘린더 (행사 있는 날 표시) ----------
    with left:
        with st.container(key="ev_calendar"):
            st.markdown(f'<div class="ev-box-title">{ICON_CAL} 행사 일정 캘린더</div>', unsafe_allow_html=True)
            with st.container(key="ev_cal_inner"):
                m = st.session_state.ev_month
                p, t, n = st.columns([1, 4, 1], vertical_alignment="center")
                if p.button("", icon=":material/chevron_left:", key="ev_prev"):
                    st.session_state.ev_month = (m.replace(month=m.month - 1) if m.month > 1
                                                 else m.replace(year=m.year - 1, month=12))
                    st.rerun()
                t.markdown(f'<div class="ev-month">{m.year}년 {m.month}월</div>', unsafe_allow_html=True)
                if n.button("", icon=":material/chevron_right:", key="ev_next"):
                    st.session_state.ev_month = (m.replace(month=m.month + 1) if m.month < 12
                                                 else m.replace(year=m.year + 1, month=1))
                    st.rerun()
                ev_days = {d.day: c for d, c in events.groupby("date").size().items()
                           if d.year == m.year and d.month == m.month}
                today = date.today()
                cells = []
                for wk in calendar.Calendar(firstweekday=6).monthdayscalendar(m.year, m.month):
                    for d in wk:
                        if d == 0:
                            cells.append('<div class="ev-cell empty"></div>')
                            continue
                        cls = "ev-cell day" + (" has" if d in ev_days else "") + \
                              (" today" if (m.year, m.month, d) == (today.year, today.month, today.day) else "")
                        dot = f'<i>{ev_days[d]}</i>' if d in ev_days else ""
                        cells.append(f'<div class="{cls}"><span>{d}</span>{dot}</div>')
                week = "".join(f"<div>{d}</div>" for d in "일월화수목금토")
                st.markdown(f'<div class="ev-week">{week}</div><div class="ev-grid">{"".join(cells)}</div>',
                            unsafe_allow_html=True)

    # ---------- 행사 목록 / 지도 ----------
    with right:
        with st.container(key="ev_list"):
            h1, h2 = st.columns([1, 1], vertical_alignment="center")
            h1.markdown(f'<div class="ev-box-title">☰ 행사 목록 <small>{len(events)}건</small></div>',
                        unsafe_allow_html=True)
            with h2:
                view = st.segmented_control("보기", [":material/format_list_bulleted: 리스트 보기", ":material/map: 지도로 보기"],
                                            default=":material/format_list_bulleted: 리스트 보기",
                                            label_visibility="collapsed", key="ev_view")
            if view and "지도" in view:
                with st.container(key="ev_map_box"):
                    if os.getenv("NAVER_MAP_CLIENT_ID"):
                        markers = [{"lat": r.venue_lat, "lon": r.venue_lon, "name": r.venue, "type": "venue"}
                                   for r in events.itertuples()]
                        center = {"lat": events["venue_lat"].mean(), "lon": events["venue_lon"].mean()} if len(events) else None
                        naver_map.render(center, markers, height=430, zoom=12)
                    else:  # 네이버 키가 없으면 노선도로 대체 (첫 행사 역 강조)
                        subway_map.render(highlight=events["station"].iloc[0] if len(events) else None, height=430)
            elif events.empty:
                st.markdown('<div class="ev-map">조건에 맞는 행사가 없습니다.</div>', unsafe_allow_html=True)
            else:
                cards = "".join(
                    event_card(title=r.event_name,
                               period=f"{r.date:%Y.%m.%d} ({WEEKDAY[r.date.weekday()]}) {r.start}",
                               place=f"{r.venue} ({r.station}역) · 예상 {r.expected_visitors:,}명",
                               etype=r.event_type)
                    for r in events.itertuples())
                st.markdown(f'<div class="ev-cards">{cards}</div>', unsafe_allow_html=True)

    footer()
