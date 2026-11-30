"""
행사 안내 화면 (C1)

영역
  evx_hero      브랜드 헤더 + 통합 검색 (행사명·장소·지하철역)
  ev_cat        행사 분류 5개 (전체 · 스포츠 · 공연 · 축제 · 전시·문화) — 하나의 화면에서 선택값만 바뀜
  evx_cal       행사 일정 캘린더 (월 이동 · 날짜 선택/해제 · 행사 있는 날 점)
  evx_filter    지하철역 필터 (역 검색·선택 / 1~9호선 + 기타 노선 / 초기화)
  evx_explore   행사 탐색 (목록 보기 + 페이지네이션 | 지도 보기)
  evx_top       행사 집중 역사 TOP 5 (향후 7일 행사 건수)
  evx_overlap   동시 개최 행사 안내 (같은 역 · 시작/종료 시간이 겹치는 행사) → 혼잡도 예측 화면으로 전달

데이터: utils/event_feed.py 만 사용 (A2 get_events 연동 전에는 '연동 예정' 상태 표시, 행사 값은 만들지 않음)
지도: components/subway_map.py 의 지리 지도(subway_deck)를 그대로 쓰고 행사·역 표시만 덧붙인다 (C2 코드 수정 없음)
이전 화면: legacy/events_v1.py
"""
from __future__ import annotations

import ast
import calendar
import html
# C2 라이브러리 및 함수 추가-----
import math
from datetime import date, timedelta, datetime
from zoneinfo import ZoneInfo
# C2 라이브러리 및 함수 추가-----

from functools import partial
from pathlib import Path

import pydeck as pdk
import streamlit as st

from components import subway_map

# [C2]: ML 혼잡 단계 직접 사용에 따른 기존 혼잡도 계산 함수 제거
from services.data import (
    get_stations,
    get_today_event,
    load_ridership
)
# [C2]: ML 혼잡 단계 직접 사용에 따른 기존 혼잡도 계산 함수 제거

from utils import event_feed as F
from utils.dialogs import log_usage
from utils.ui import footer, mi, shell

ROOT = Path(__file__).resolve().parent.parent
WEEKDAY = "월화수목금토일"
LINE_COLORS = subway_map.LINE_COLORS
MAIN_LINES = [f"{i}호선" for i in range(1, 10)]
CAT_STYLE = {  # 분류별 (메인 색 · 아이콘(Material Symbols) · 카드 배경 색)
    "전체": ("#294C46", "apps", "#EEF4F1"),
    "스포츠": ("#39765A", "emoji_events", "#E7F0EA"),
    "공연": ("#8570A8", "music_note", "#EEE9F4"),
    "축제": ("#AD8848", "celebration", "#F4EDDF"),
    "전시·문화": ("#397BA5", "museum", "#E5EFF7"),
}
NO_CAT = ("#7a8580", "event", "#EEF1F0")
PER_PAGE = [3, 5, 10]
# 헤더 그래픽: 도시 스카이라인 · 노선 · 지하철 (직접 그린 단순 도형)
HERO_SVG = ('<svg class="evx-sky" viewBox="0 0 520 170" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"> <g fill="#ffffff" fill-opacity=".10"> <rect x="18" y="70" width="34" height="80" rx="3"/><rect x="58" y="44" width="26" height="106" rx="3"/> <rect x="90" y="86" width="40" height="64" rx="3"/><rect x="136" y="30" width="22" height="120" rx="3"/> <rect x="164" y="62" width="36" height="88" rx="3"/><rect x="206" y="78" width="30" height="72" rx="3"/> <rect x="340" y="56" width="30" height="94" rx="3"/><rect x="376" y="24" width="24" height="126" rx="3"/> <rect x="406" y="74" width="40" height="76" rx="3"/><rect x="452" y="48" width="28" height="102" rx="3"/> <rect x="486" y="88" width="26" height="62" rx="3"/> </g> <path d="M248 150 V40 l14-24 14 24 V150" fill="#ffffff" fill-opacity=".14"/> <path d="M286 150 V70 h40 V150" fill="#ffffff" fill-opacity=".12"/> <path d="M20 112 C120 90 170 130 260 104 S420 76 506 100" fill="none" stroke="#5FA76D" stroke-width="5" stroke-linecap="round"/> <path d="M40 132 C150 128 230 86 320 116 S450 128 500 124" fill="none" stroke="#F2C14E" stroke-width="4" stroke-linecap="round" stroke-opacity=".85"/> <g fill="#fff" stroke="#294C46" stroke-width="3"><circle cx="122" cy="98" r="6"/><circle cx="260" cy="104" r="7"/><circle cx="420" cy="84" r="6"/><circle cx="320" cy="116" r="6"/></g> <g transform="translate(300 134)"> <rect x="0" y="0" width="150" height="30" rx="12" fill="#ffffff"/> <rect x="12" y="7" width="26" height="12" rx="3" fill="#294C46"/><rect x="46" y="7" width="26" height="12" rx="3" fill="#294C46"/> <rect x="80" y="7" width="26" height="12" rx="3" fill="#294C46"/><rect x="114" y="7" width="26" height="12" rx="3" fill="#294C46"/> <rect x="0" y="22" width="150" height="4" fill="#5FA76D"/> </g> <rect x="0" y="164" width="520" height="3" rx="1.5" fill="#ffffff" fill-opacity=".25"/> </svg>')


def _pred_slots() -> list[str]:
    """혼잡도 예측 화면의 시간대 목록을 그 파일에서 그대로 읽는다 (화면 코드는 건드리지 않음)"""
    try:
        tree = ast.parse((ROOT / "pages" / "prediction.py").read_text(encoding="utf-8"))
        for n in tree.body:
            if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "TIME_SLOTS" for t in n.targets):
                return list(ast.literal_eval(n.value).items())
    except Exception:
        pass
    return []


def esc(v) -> str:
    return html.escape(str(v)) if v is not None and str(v) != "nan" else ""


def badge(line: str) -> str:
    return f'<span class="evx-badge" style="background:{LINE_COLORS.get(line, "#7a8580")}">{esc(line)}</span>'


def cat_style(cat) -> tuple[str, str, str]:
    return CAT_STYLE.get(cat, NO_CAT) if cat else NO_CAT


# ---------------- 상태 ----------------
main = shell("event")
ss = st.session_state
for k, v in {"ev_cat": "전체", "ev_q": "", "ev_day": None, "ev_month": date.today().replace(day=1),
             "ev_line": None, "ev_gid": None, "ev_page": 1, "ev_per_keep": 3, "evx_view": "목록 보기"}.items():
    ss.setdefault(k, v)
if "ev_per" not in ss:  # 결과 없음으로 페이지당 선택 칸이 잠시 사라져도 고른 개수 유지
    ss.ev_per = ss.ev_per_keep
ss.ev_per_keep = ss.ev_per


def set_line(line: str | None):
    ss.ev_line = None if (line is None or ss.ev_line == line) else line
    if ss.ev_gid and ss.ev_line and ss.ev_line not in F.event_lines(ss.ev_gid):
        ss.ev_gid = None  # 선택한 역이 그 호선에 없으면 역 선택 해제
    ss.ev_gid_sel = ss.ev_gid


def set_gid(gid: str | None = None, from_widget: bool = False):
    ss.ev_gid = ss.ev_gid_sel if from_widget else gid
    ss.ev_gid_sel = ss.ev_gid


def pick_day(d: date):
    ss.ev_day = None if ss.ev_day == d else d


def move_month(step: int):
    m = ss.ev_month
    y, mo = divmod(m.month - 1 + step, 12)
    ss.ev_month = date(m.year + y, mo + 1, 1)


def reset_filters():
    ss.ev_cat, ss.ev_q, ss.ev_day, ss.ev_line, ss.ev_gid, ss.ev_gid_sel = "전체", "", None, None, None, None


def reset_station_line():
    ss.ev_line, ss.ev_gid, ss.ev_gid_sel = None, None, None


def go_page(p: int):
    ss.ev_page = p


def open_detail(eid: str):
    ss.ev_detail = eid


def check_congestion(ov: dict, name: str):
    """동시 개최 → 혼잡도 예측 화면: 역 · 날짜 · 겹치는 시간대를 넘긴다"""
    s, e = ov["segments"][0][0], ov["segments"][-1][1]
    slots = _pred_slots()
    slot = next((lab for lab, (lo, hi) in slots if lo <= s // 60 and (e - 1) // 60 <= hi and lab.startswith(("출근", "낮", "퇴근", "저녁"))),
                next((lab for lab, _ in slots if lab.startswith("전체")), slots[0][0] if slots else None))
    ss.station = ss.sel_station = name
    ss.sel_pt = None
    if slot:
        ss.pr_result = {"station": name, "date": ov["date"], "slot": slot}
    ss.ev_overlap_ctx = {"station": name, "group_id": ov["group_id"], "date": ov["date"],
                         "overlap": [(F.fmt_min(a), F.fmt_min(b)) for a, b in ov["segments"]],
                         "events": [{k: x[k] for k in ("name", "start", "end")} for x in ov["events"]]}
    ss.ev_goto_pred = True
    log_usage("event", "행사 정보", f"동시 개최 혼잡도 확인 · {name}역 {ov['date']:%m/%d}")


if ss.pop("ev_goto_pred", False):
    st.switch_page("pages/prediction.py")

# ---------------- 데이터 ----------------
with main:
    st.html(f"<style>{(ROOT / 'assets' / 'events.css').read_text(encoding='utf-8')}"
            + "".join(f".st-key-evl_{i} button, .st-key-evl_{i}_on button {{--lc:{LINE_COLORS[l]};}}"
                      for i, l in enumerate(MAIN_LINES, 1)) + "</style>")
    loading = st.empty()
    loading.markdown(f'<div class="evx-state">{mi("progress_activity")}행사 데이터를 불러오는 중입니다…</div>',
                     unsafe_allow_html=True)
    status, ALL, err = F.load_events()
    loading.empty()

    cat, q, day, line, gid = ss.ev_cat or "전체", ss.ev_q or "", ss.ev_day, ss.ev_line, ss.ev_gid
    gsel = F.group_row(gid)
    base = F.filter_events(ALL, cat, None, line, gid, q)           # 날짜 제외 조건 (캘린더 점)
    shown = F.filter_events(base, "전체", day)                      # 목록·지도
    sig = (cat, day, line, gid, q.strip(), ss.ev_per)
    if ss.get("ev_sig") != sig:
        ss.ev_sig, ss.ev_page = sig, 1
    today = date.today()

    @st.dialog("행사 상세 정보", width="large")
    def detail_dialog(eid: str):
        hit = ALL[ALL["event_id"] == eid]
        if hit.empty:
            st.markdown('<div class="evx-state">행사 정보를 찾을 수 없습니다.</div>', unsafe_allow_html=True)
            return
        r = hit.iloc[0]
        st.markdown(card_html(r, detail=True), unsafe_allow_html=True)
        if r["description"] and str(r["description"]) != "nan":
            st.markdown(f'<div class="evx-desc">{esc(r["description"])}</div>', unsafe_allow_html=True)
        if isinstance(r["detail_url"], str) and r["detail_url"].startswith(("http://", "https://")):
            st.link_button("행사 홈페이지", r["detail_url"], icon=":material/open_in_new:")

    def time_text(r) -> str:
        if r["start"] and r["end"]:
            return f'{r["start"]} ~ {r["end"]}'
        if r["start"]:
            return f'{r["start"]} 시작 · <i>종료 시간 정보 없음</i>'
        return "<i>행사 시간 정보 없음</i>"

    def card_html(r, detail: bool = False) -> str:
        color, icon, bg = cat_style(r["category"])
        label = r["category"] or (esc(r["raw_category"]) or "분류 정보 없음")
        img = r["image_url"]
        # 실제 행사 이미지가 없으면 분류 공통 그림 + '기본 이미지' 표시 (행사 사진으로 오인하지 않게)
        thumb = (f'<img src="{esc(img)}" alt="" loading="lazy" onerror="this.remove()">'
                 if isinstance(img, str) and img.startswith(("http://", "https://")) else "")
        tag = '<span class="evx-deftag">기본 이미지</span>' if not thumb else ""
        g = F.group_row(r["group_id"])
        if g:
            stn = f'{esc(g["name"])}역 ' + "".join(badge(l) for l in g["lines"])
        elif isinstance(r["station"], str) and r["station"].strip():
            stn = f'{esc(r["station"])} <i>(역 구분 정보 필요)</i>'
        else:
            stn = "<i>연관 지하철역 정보 없음</i>"
        d, d2 = r["date"], r["end_date"]
        when = f"{d:%Y.%m.%d} ({WEEKDAY[d.weekday()]})" + (
            f" ~ {d2:%Y.%m.%d} ({WEEKDAY[d2.weekday()]})" if d2 and d2 != d else "")
        return f'''<div class="evx-card{' detail' if detail else ''}" style="--cc:{color};--cb:{bg}">
  <div class="evx-thumb">{mi(icon)}{thumb}{tag}</div>
  <div class="evx-body">
    <div class="evx-type">{mi(icon)}{label}</div>
    <div class="evx-name">{esc(r["event_name"])}</div>
    <div class="evx-meta">{mi("calendar_month")}{when} <span class="sep"></span>{mi("schedule")}{time_text(r)}</div>
    <div class="evx-meta">{mi("location_on")}{esc(r["venue"]) or "<i>장소 정보 없음</i>"}</div>
    <div class="evx-meta">{mi("train")}{stn}</div>
  </div>
</div>'''

    # ---------------- 1. 브랜드 헤더 + 통합 검색 ----------------
    with st.container(key="evx_hero"):
        t, g = st.columns([1.15, 1], vertical_alignment="center", gap="large")
        with t:
            st.markdown('<div class="evx-brand">FlōAI<i></i>행사 안내</div>'
                        '<div class="evx-h1">지하철로 만나는 도시의 행사</div>'
                        '<div class="evx-sub">관심 있는 행사와 주변 지하철역을 확인하세요.</div>',
                        unsafe_allow_html=True)
            st.text_input("행사 검색", key="ev_q", placeholder="행사명, 장소, 지하철역을 검색하세요",
                          label_visibility="collapsed", icon=":material/search:")
        with g:
            st.markdown(HERO_SVG, unsafe_allow_html=True)

    # ---------------- 2. 행사 분류 ----------------
    st.segmented_control("행사 분류", F.CATEGORIES, key="ev_cat", required=True,
                         format_func=lambda c: f":material/{CAT_STYLE[c][1]}: {c}", label_visibility="collapsed")

    left, right = st.columns([1, 2.05], gap="medium")

    # ---------------- 3. 캘린더 + 지하철역 필터 ----------------
    with left:
        with st.container(key="evx_cal"):
            h1, h2 = st.columns([1, 0.8], vertical_alignment="center")
            h1.markdown(f'<div class="evx-title">{mi("calendar_month")}행사 일정 캘린더</div>', unsafe_allow_html=True)
            h2.button("전체 일정 보기", key="ev_all_days", icon=":material/event_repeat:", disabled=day is None,
                      on_click=lambda: ss.update(ev_day=None), use_container_width=True)
            m = ss.ev_month
            with st.container(key="evx_mnav", horizontal=True, vertical_alignment="center"):
                st.button("", icon=":material/chevron_left:", key="ev_prev", on_click=move_month, args=(-1,))
                st.markdown(f'<div class="evx-month">{m.year}년 {m.month}월</div>', unsafe_allow_html=True)
                st.button("", icon=":material/chevron_right:", key="ev_next", on_click=move_month, args=(1,))
            st.markdown('<div class="evx-week">' + "".join(
                f'<span class="{"sun" if i == 0 else "sat" if i == 6 else ""}">{w}</span>'
                for i, w in enumerate("일월화수목금토")) + "</div>", unsafe_allow_html=True)
            weeks = calendar.Calendar(firstweekday=6).monthdatescalendar(m.year, m.month)
            ev_days = F.active_days(base, weeks[0][0], weeks[-1][-1])  # 여러 날 축제·전시는 실제 기간 전체
            with st.container(key="evx_grid"):
                # 요일별 7칸 × 주(5~6줄). 날짜 상태(이번 달/일·토/행사/선택/오늘)는 버튼 key 에 담아 CSS 로 표시
                #  → 칸마다 상자를 따로 만들지 않아 화면 요소 수가 줄어 빠르게 그려짐
                for i, col in enumerate(st.columns(7, gap=None)):
                    with col:
                        for wk in weeks:
                            d = wk[i]
                            flags = ["out" if d.month != m.month else "in"]
                            flags += ["sun"] if i == 0 else ["sat"] if i == 6 else []
                            flags += (["has"] if d in ev_days else []) + (["sel"] if d == day else []) + \
                                     (["today"] if d == today else [])
                            st.button(str(d.day), key=f"evd_{d:%Y%m%d}_{'_'.join(flags)}", on_click=pick_day,
                                      args=(d,), use_container_width=True, disabled=d.month != m.month)
            note = ("행사 데이터 연동 후 행사 예정일에 점이 표시됩니다" if status == "pending" else
                    "데이터 조회 실패로 행사 예정일을 표시할 수 없습니다" if status == "error"
                    else f"{m.month}월 {'' if cat == '전체' else cat + ' '}행사 예정일 "
                         f"{sum(1 for x in ev_days if x.year == m.year and x.month == m.month)}일")
            st.markdown(f'<div class="evx-calnote"><span class="dot"></span>{note}'
                        + (f'<b>{day:%m/%d}({WEEKDAY[day.weekday()]}) 선택됨</b>' if day else "") + "</div>",
                        unsafe_allow_html=True)

        with st.container(key="evx_filter"):
            st.markdown(f'<div class="evx-title">{mi("train")}지하철역 필터</div>', unsafe_allow_html=True)
            opts = F.group_options(line)
            if ss.get("ev_gid_sel") not in opts:
                ss.ev_gid_sel = None
            if ss.ev_gid and ss.ev_gid not in opts:
                ss.ev_gid = None
            G = F.station_groups().set_index("group_id")
            st.selectbox("지하철역", opts, key="ev_gid_sel", index=None,
                         placeholder=f"전체 지하철역{f' ({line})' if line else ''} · 역 이름 검색",
                         format_func=lambda x: f'{G.at[x, "label"]}  ·  {", ".join(G.at[x, "lines"])}',
                         on_change=set_gid, kwargs={"from_widget": True}, label_visibility="collapsed")
            l1, l2 = st.columns([1, 0.5], vertical_alignment="center")
            l1.markdown('<div class="evx-sub2">호선별 탐색</div>', unsafe_allow_html=True)
            l2.button("초기화", key="ev_line_reset", icon=":material/restart_alt:", on_click=reset_station_line,
                      disabled=not (line or gid), use_container_width=True)
            with st.container(key="evx_lines", horizontal=True, gap="small"):
                for i, l in enumerate(MAIN_LINES, 1):
                    st.button(str(i), key=f"evl_{i}{'_on' if line == l else ''}", on_click=set_line, args=(l,),
                              help=l)
                others = [l for l in F.all_lines() if l not in MAIN_LINES]
                other_on = line in others
                with st.popover(line if other_on else "", icon=":material/add:", key="evl_more_on" if other_on else "evl_more",
                                help="기타 수도권 노선"):
                    for j, l in enumerate(others):
                        st.button(l, key=f"evlx_{j}{'_on' if line == l else ''}", on_click=set_line, args=(l,),
                                  icon=":material/circle:", use_container_width=True)
            st.html("<style>" + "".join(
                f".st-key-evlx_{j} [data-testid=stIconMaterial], .st-key-evlx_{j}_on [data-testid=stIconMaterial]"
                f"{{color:{LINE_COLORS.get(l, '#7a8580')} !important;}}" for j, l in enumerate(others)) + "</style>")

    # ---------------- 4. 행사 탐색 ----------------
    def summary() -> str:
        where = ""
        if gsel:
            where = f"{gsel['name']}역 주변"
            if line:
                where = f"{line} {where}"
        elif line:
            where = f"{line} 주변"
        what = f"{cat} 행사" if cat != "전체" else "행사"
        s = f"{where} {what}".strip() if where or cat != "전체" else "선택한 날짜 및 검색 조건 기준"
        if day:
            s += f" · {day:%m/%d}({WEEKDAY[day.weekday()]})"
        if q.strip():
            s += f' · "{esc(q.strip())}"'
        return s

    with right:
        with st.container(key="evx_explore"):
            h1, h2 = st.columns([1.4, 1], vertical_alignment="center")
            h1.markdown(f'<div class="evx-title">{mi("travel_explore")}행사 탐색'
                        f'<span class="evx-sum">{summary()}</span></div>', unsafe_allow_html=True)
            with h2:
                view = st.segmented_control("보기", ["목록 보기", "지도 보기"], key="evx_view", required=True,
                                            format_func=lambda v: (":material/format_list_bulleted: " if v == "목록 보기"
                                                                   else ":material/map: ") + v,
                                            label_visibility="collapsed")

            def state_box(kind: str):
                msg = {
                    "pending": ("cloud_sync", "행사 데이터 연동 예정",
                                "A2 서울시 문화행사 OpenAPI · 행사장↔지하철역 매핑이 연결되면 실제 행사가 자동으로 표시됩니다."),
                    "error": ("error", "행사 데이터를 불러오지 못했습니다", esc(err) or "잠시 후 다시 시도해 주세요."),
                    "empty": ("search_off", "조건에 맞는 행사가 없습니다", "분류·날짜·호선·지하철역·검색어 조건을 바꿔 보세요."),
                }[kind]
                st.markdown(f'<div class="evx-empty {kind}">{mi(msg[0])}<b>{msg[1]}</b><span>{msg[2]}</span></div>',
                            unsafe_allow_html=True)

            if view == "지도 보기":
                # ---- 지도 보기: 현재 조건의 전체 행사 (페이지 제한 없음) ----
                pts = shown[shown["venue_lat"].notna() & shown["venue_lon"].notna()] if not shown.empty else shown

                # [C2] 툴팁 필드 추가
                venue_rows = [
                    {
                        "pos": [
                            float(r.venue_lon),
                            float(r.venue_lat)
                        ],
                        "name": esc(r.event_name),
                        "sub": f"{esc(r.venue)} · {r.date:%m/%d} {r.start or ''}",
                        "event_id": r.event_id,
                        "color": subway_map._rgb(cat_style(r.category)[0]) + [235],

                        # [C2] 행사 장소에는 혼잡도 정보 미표시
                        "tooltip_level": "",
                        "tooltip_count": ""
                    }
                    for r in pts.itertuples()
                ] if len(pts) else []
                # [C2] 툴팁 필드 추가

                gids = {g for g in (shown["group_id"].dropna() if not shown.empty else [])}
                if gsel:
                    gids.add(gsel["group_id"])

                # C2 기존 stn_rows 코드 수정--
                stn_rows = [
                    {
                        "pos": [
                            float(G.at[x, "lon"]),
                            float(G.at[x, "lat"])
                        ],
                        "name": f'{G.at[x, "name"]}역',
                        "station": G.at[x, "name"],
                        "sub": " · ".join(G.at[x, "lines"])
                    }
                    for x in gids if x in G.index
                ]
                # C2 기존 stn_rows 코드 수정--

                # [C2] 보정된 지하철역 좌표 불러오기
                corrected_stations = subway_map.load_stations()

                # [C2] 행사 연관 역과 일반역의 좌표 동기화
                for row in stn_rows:

                    candidates = corrected_stations[
                        corrected_stations["station"] == row["station"]
                    ].copy()

                    if candidates.empty:
                        continue

                    # 기존 행사 연관 역 좌표
                    lon, lat = row["pos"]

                    # 이름이 같은 별개의 역을 구분하기 위해
                    # 기존 위치와 가장 가까운 역 선택
                    distances = (
                        (candidates["lat"] - lat) ** 2
                        + (candidates["lon"] - lon) ** 2
                    )

                    nearest = candidates.loc[distances.idxmin()]

                    # 보정된 일반역 좌표 적용
                    row["pos"] = nearest["pos"]

                # [C2] 선택한 지하철역 기준 지도 중심 좌표 보정
                focus = None

                if gsel:

                    lat = float(gsel["lat"])
                    lon = float(gsel["lon"])

                    focus = (lat, lon)

                    candidates = corrected_stations[
                        corrected_stations["station"] == gsel["name"]
                    ].copy()

                    if not candidates.empty:

                        distances = (
                            (candidates["lat"] - lat) ** 2
                            + (candidates["lon"] - lon) ** 2
                        )

                        nearest = candidates.loc[distances.idxmin()]

                        focus = (
                            float(nearest["lat"]),
                            float(nearest["lon"])
                        )
                # [C2] 보정된 지하철역 좌표 불러오기
                
                # [C2] 혼잡도 예측 기준 날짜 및 시간---
                now = datetime.now(ZoneInfo("Asia/Seoul"))
                target_date = day if day else now.date()
                now_hour = now.hour

                # [C2] 역별 혼잡도 데이터 생성
                map_levels = {}
                map_counts = {}

                available_stations = set(get_stations())
                map_stations = subway_map.load_stations()["station"].unique()

                for station in map_stations:

                    # 지원하지 않는 역은 제외
                    if station not in available_stations:
                        continue

                    # 해당 날짜의 행사 정보 조회
                    event = get_today_event(station, target_date)

                    # 시간대별 예측 하차 인원 조회
                    df = load_ridership(
                        station,
                        target_date,
                        event["start_hour"] if event else None
                    )

                    # [C2]: ML 모델의 level 컬럼 기반 역별 혼잡도 및 예측 인원 적용

                    # 현재 시간대의 예측 데이터 추출
                    row = df.loc[df["hour"] == now_hour]

                    if row.empty:
                        continue

                    # 예측 이용 인원 추출
                    try:
                        value = float(row["predicted"].iloc[0])
                    except (KeyError, TypeError, ValueError):
                        continue

                    # 비정상 데이터 제외
                    if not math.isfinite(value) or value < 0:
                        continue

                    # 혼잡 단계 추출
                    level = (
                        row["level"].iloc[0]
                        if "level" in row.columns
                        else "데이터 없음"
                    )

                    # 유효하지 않은 혼잡 단계 처리
                    if not isinstance(level, str) or level not in subway_map.CONGESTION_COLORS:
                        level = "데이터 없음"

                    # 역별 혼잡 단계 및 예측 이용 인원 저장
                    map_levels[station] = level
                    map_counts[station] = value

                    # [C2]: ML 모델의 level 컬럼 기반 역별 혼잡도 및 예측 인원 적용

                # [C2] 행사 연관 지하철역 혼잡도 색상 및 툴팁 적용
                for row in stn_rows:

                    station = row["station"]

                    level = map_levels.get(station, "데이터 없음")
                    count = map_counts.get(station)

                    row["level"] = level
                    row["color"] = subway_map.congestion_color(level)

                    row["count_text"] = (
                        f"{count:,.0f}명"
                        if count is not None
                        else "데이터 없음"
                    )

                    # [C2] 행사 연관 역 전용 툴팁
                    row["tooltip_level"] = f"예상 혼잡도: {level}"
                    row["tooltip_count"] = f"예측 이용 인원: {row['count_text']}"
                # [C2] 행사 연관 지하철역 혼잡도 색상 및 툴팁 적용

                # [C2] 혼잡도 데이터를 지도에 전달
                deck = subway_map.subway_deck(
                    focus,
                    levels=map_levels,
                    counts=map_counts
                )
                # [C2] 혼잡도 예측 기준 날짜 및 시간---
                
                # C2 행사 연관 역 레이어 수정-----
                deck.layers.append(pdk.Layer("ScatterplotLayer", stn_rows, id="ev_station", get_position="pos",
                                             get_radius=120, radius_min_pixels=6, radius_max_pixels=10,
                                             get_fill_color="color", stroked=True,
                                             get_line_color=[41, 76, 70, 255], line_width_min_pixels=3, pickable=True))
                # C2 행사 연관 역 레이어 수정-----
                deck.layers.append(pdk.Layer("ScatterplotLayer", venue_rows, id="ev_venue", get_position="pos",
                                             get_radius=160, radius_min_pixels=7, radius_max_pixels=12,
                                             get_fill_color="color", stroked=True, get_line_color=[255, 255, 255, 255],
                                             line_width_min_pixels=2, pickable=True))
                ss.setdefault("ev_map_n", 0)
                mkey = f"ev_map_{ss.ev_map_n}"

                def on_map(k=mkey):
                    objs = ((ss.get(k) or {}).get("selection") or {}).get("objects") or {}
                    if objs.get("ev_venue"):
                        ss.ev_detail = objs["ev_venue"][0]["event_id"]
                        ss.ev_map_n += 1  # 선택 강조(회색 처리)를 지우기 위해 새로 그림

                # [C2] 혼잡도 예측 기준 안내
                st.caption(
                    f"혼잡도 예측 기준: {target_date:%Y-%m-%d} "
                    f"{now_hour:02d}시 · 테스트용 예측 데이터"
                )
                # [C2] 혼잡도 예측 기준 안내

                with st.container(key="evx_mapbox"):
                    st.pydeck_chart(deck, height=470, key=mkey, on_select=on_map, selection_mode="single-object")
                legend = "".join(f'<span><i style="background:{c}"></i>{n}</span>'
                                 for n, (c, *_r) in CAT_STYLE.items() if n != "전체")
                st.markdown(f'<div class="evx-legend">{legend}<span><i class="st"></i>연관 지하철역</span></div>',
                            unsafe_allow_html=True)

                # [C2]: 새로운 혼잡 단계별 지도 범례 추가
                congestion_legend = "".join(
                    f'<span><i style="background:{color}"></i>{level}</span>'
                    for level, color in subway_map.CONGESTION_COLORS.items()
                )

                st.markdown(
                    f'<div class="evx-legend"><b>예상 혼잡도</b>{congestion_legend}</div>',
                    unsafe_allow_html=True
                )
                # [C2]: 새로운 혼잡 단계별 지도 범례 추가
                
                if status == "pending":
                    st.markdown(f'<div class="evx-mapnote">{mi("cloud_sync")}행사 데이터 연동 예정 — 연결되면 행사 위치가 지도에 표시됩니다</div>',
                                unsafe_allow_html=True)
                elif status == "error":
                    state_box("error")
                elif shown.empty:
                    st.markdown(f'<div class="evx-mapnote">{mi("search_off")}조건에 맞는 행사가 없습니다</div>',
                                unsafe_allow_html=True)
                else:
                    miss = len(shown) - len(pts)
                    st.markdown(f'<div class="evx-mapnote">{mi("place")}행사 {len(pts)}건 표시 · 마커를 누르면 상세 정보'
                                + (f' · 위치 정보 없는 행사 {miss}건 제외' if miss else "") + "</div>",
                                unsafe_allow_html=True)
            else:
                # ---- 목록 보기 + 페이지네이션 ----
                per = ss.ev_per
                total = 0 if status != "ok" else len(shown)
                pages = max(1, -(-total // per))
                ss.ev_page = min(max(1, ss.ev_page), pages)
                page = ss.ev_page
                with st.container(key="evx_cards"):
                    if status == "pending":
                        state_box("pending")
                        for _ in range(per if per <= 3 else 3):
                            st.markdown('<div class="evx-card skel"><div class="evx-thumb"></div><div class="evx-body">'
                                        '<i></i><i></i><i></i></div></div>', unsafe_allow_html=True)
                    elif status == "error":
                        state_box("error")
                        st.button("다시 불러오기", key="ev_retry", icon=":material/refresh:")
                    elif total == 0:
                        state_box("empty")
                        st.button("조건 초기화", key="ev_reset_all", icon=":material/restart_alt:", on_click=reset_filters)
                    else:
                        for r in shown.iloc[(page - 1) * per: page * per].to_dict("records"):
                            with st.container(key=f"evcard_{r['event_id']}"):
                                c1, c2 = st.columns([1, 0.16], vertical_alignment="center")
                                c1.markdown(card_html(r), unsafe_allow_html=True)
                                c2.button("상세 보기", key=f"evdet_{r['event_id']}", on_click=open_detail,
                                          args=(r["event_id"],), icon=":material/chevron_right:", icon_position="right",
                                          use_container_width=True)
                if not (status == "ok" and total == 0):  # 검색 결과 없음이면 페이지네이션 대신 결과 없음 안내만
                    with st.container(key="evx_pager"):
                        p1, p2 = st.columns([1, 1.25], vertical_alignment="center")
                        with p1.container(horizontal=True, vertical_alignment="center", key="evx_pinfo"):
                            st.markdown(f'<div class="evx-total">검색 결과 <b>{total}</b>건 <span>|</span> 페이지당</div>',
                                        unsafe_allow_html=True)
                            st.selectbox("페이지당", PER_PAGE, key="ev_per", label_visibility="collapsed",
                                         format_func=lambda n: f"{n}개", width=92)
                        with p2.container(horizontal=True, vertical_alignment="center", horizontal_alignment="right",
                                          key="evx_pbtns", gap="small"):
                            st.markdown(f'<div class="evx-pnum"><b>{page if total else 0}</b> / {pages if total else 0} 페이지</div>',
                                        unsafe_allow_html=True)
                            lo = max(1, min(page - 2, pages - 4))
                            st.button("«", key="evp_first", on_click=go_page, args=(1,), disabled=page <= 1, help="첫 페이지")
                            st.button("〈", key="evp_prev", on_click=go_page, args=(page - 1,), disabled=page <= 1,
                                      help="이전 페이지")
                            for p in range(lo, min(pages, lo + 4) + 1):
                                st.button(str(p), key=f"evp_{p}{'_on' if p == page else ''}", on_click=go_page, args=(p,),
                                          disabled=total == 0)
                            st.button("〉", key="evp_next", on_click=go_page, args=(page + 1,), disabled=page >= pages,
                                      help="다음 페이지")
                            st.button("»", key="evp_last", on_click=go_page, args=(pages,), disabled=page >= pages,
                                      help="마지막 페이지")

    # ---------------- 5. 행사 교통 인사이트 ----------------
    b1, b2 = st.columns([1, 1.25], gap="medium")
    with b1, st.container(key="evx_top"):
        cond = " · ".join(x for x in [cat if cat != "전체" else "", line or ""] if x) or "전체 행사"
        st.markdown(f'<div class="evx-title">{mi("leaderboard")}행사 집중 역사 TOP 5'
                    f'<span class="evx-sum">향후 7일 · {cond}</span></div>', unsafe_allow_html=True)
        top = F.top_stations(F.filter_events(ALL, cat, None, line, None, ""), today) if status == "ok" else None
        if top is None or top.empty:
            rows = "".join(f'<div class="evx-rank skel"><b>{i:02d}</b><span class="nm">--</span>'
                           f'<span class="bar"><i style="width:0"></i></span><span class="ct">--</span></div>'
                           for i in range(1, 6))
            msg = ("행사 데이터 연동 후 실제 행사 건수로 순위가 표시됩니다" if status == "pending" else
                   "데이터 조회 실패로 순위를 표시할 수 없습니다" if status == "error" else
                   "향후 7일 동안 조건에 맞는 행사가 없습니다")
            st.markdown(rows + f'<div class="evx-note">{mi("info")}{msg}</div>', unsafe_allow_html=True)
        else:
            mx = int(top["count"].max())
            for i, r in enumerate(top.itertuples(), 1):
                g = G.loc[r.group_id]
                with st.container(key=f"evtop_{i}{'_on' if gid == r.group_id else ''}"):
                    c1, c2 = st.columns([1, 0.12], vertical_alignment="center")
                    c1.markdown(f'<div class="evx-rank"><b>{i:02d}</b><span class="nm">{esc(g["name"])}역 '
                                + "".join(badge(l) for l in g["lines"])
                                + f'</span><span class="bar"><i style="width:{r.count / mx * 100:.0f}%"></i></span>'
                                f'<span class="ct">{r.count}건</span></div>', unsafe_allow_html=True)
                    c2.button("", key=f"evtopb_{i}", icon=":material/chevron_right:", on_click=set_gid,
                              args=(r.group_id,), help=f"{g['name']}역 행사 보기")
        st.markdown('<div class="evx-foot">행사 건수 기준이며 혼잡도 순위가 아닙니다.</div>', unsafe_allow_html=True)

    with b2, st.container(key="evx_overlap"):
        st.markdown(f'<div class="evx-title">{mi("event_upcoming")}동시 개최 행사 안내</div>', unsafe_allow_html=True)
        if status != "ok":
            st.markdown(f'<div class="evx-ovempty">{mi("cloud_sync" if status == "pending" else "error")}'
                        + ("행사 데이터 연동 예정 — 같은 역에서 시작·종료 시간이 겹치는 행사를 실제 시간 기준으로 표시합니다"
                           if status == "pending" else "데이터 조회 실패로 동시 개최 여부를 확인할 수 없습니다")
                        + "</div>", unsafe_allow_html=True)
            st.button("혼잡도 확인", key="ev_ov_go", icon=":material/monitoring:", disabled=True)
        else:
            scope = F.filter_events(ALL, cat, None, line, gid, q)
            days = [day] if day else [today + timedelta(days=i) for i in range(7)]  # 날짜 미선택: 오늘부터 7일
            ovs = F.overlaps(scope, days)
            if not ovs:
                st.markdown(f'<div class="evx-ovempty">{mi("event_available")}'
                            f'{"선택한 날짜" if day else "향후 7일"} 조건에서 같은 역의 행사 시간이 겹치지 않습니다'
                            '<small>시작·종료 시간이 모두 확인된 행사만 판단합니다 (여러 날 행사는 매일 운영 시간이 확인된 경우만)</small></div>', unsafe_allow_html=True)
                st.button("혼잡도 확인", key="ev_ov_go", icon=":material/monitoring:", disabled=True)
            else:
                k = 0
                if len(ovs) > 1:
                    k = st.selectbox("동시 개최 목록", range(len(ovs)), key="ev_ov_pick", label_visibility="collapsed",
                                     format_func=lambda i: f'{G.at[ovs[i]["group_id"], "name"]}역 · {ovs[i]["date"]:%m/%d} · '
                                                           f'{len(ovs[i]["events"])}건') or 0
                    k = min(k, len(ovs) - 1)
                ov = ovs[k]
                g = G.loc[ov["group_id"]]
                lo_m = min(x["s"] for x in ov["events"]) // 60 * 60
                hi_m = -(-max(x["e"] for x in ov["events"]) // 60) * 60
                span = max(hi_m - lo_m, 60)
                pct = lambda v: (v - lo_m) / span * 100
                rows = "".join(
                    f'<div class="evx-tl-row"><div class="nm">{esc(x["name"])}<small>{x["start"]} ~ {x["end"]}</small></div>'
                    f'<div class="tr"><i style="left:{pct(x["s"]):.2f}%;width:{pct(x["e"]) - pct(x["s"]):.2f}%;'
                    f'background:{cat_style(x["category"])[0]}"></i></div></div>' for x in ov["events"])
                segs = "".join(f'<b style="left:{pct(a):.2f}%;width:{pct(b) - pct(a):.2f}%"></b>' for a, b in ov["segments"])
                ticks = "".join(f'<span style="left:{pct(h * 60):.2f}%">{h}시</span>'
                                for h in range(lo_m // 60, hi_m // 60 + 1, max(1, span // 60 // 6)))
                seg_txt = ", ".join(f"{F.fmt_min(a)}~{F.fmt_min(b)}" for a, b in ov["segments"])
                st.markdown(
                    f'<div class="evx-ovhead"><span class="nm">{esc(g["name"])}역</span>'
                    + "".join(badge(l) for l in g["lines"])
                    + f'<span class="dt">{ov["date"]:%Y.%m.%d} ({WEEKDAY[ov["date"].weekday()]})</span>'
                    f'<span class="ct">동시 개최 <b>{len(ov["events"])}</b>건</span></div>'
                    f'<div class="evx-tl"><div class="ov">{segs}</div>{rows}<div class="ax">{ticks}</div></div>'
                    f'<div class="evx-ovseg"><i></i>일정 중첩 {seg_txt}</div>', unsafe_allow_html=True)
                st.button("혼잡도 확인", key="ev_ov_go", icon=":material/monitoring:", type="primary",
                          on_click=check_congestion, args=(ov, g["name"]))

    if ss.get("ev_detail"):
        detail_dialog(ss.pop("ev_detail"))

    footer()
