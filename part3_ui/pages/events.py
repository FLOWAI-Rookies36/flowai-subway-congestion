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

데이터: utils/event_feed.py → 공통 A2 주간 스냅샷 (행사 값은 만들지 않음)
지도: components/subway_map.py 의 지리 지도(subway_deck)를 그대로 쓰고 행사·역 표시만 덧붙인다 (C2 코드 수정 없음)
이전 화면: legacy/events_v1.py
"""
from __future__ import annotations

import ast
import calendar
import html

# [C2] : SVG 행사 마커 이미지 변환
import base64
# [C2] : SVG 행사 마커 이미지 변환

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

# [C2] 혼잡도 예측 데이터 연동---
from services.data import to_data_station
from services.map_prediction import get_map_prediction
# [C2] 혼잡도 예측 데이터 연동---

# [C2] : 행사 상세 정보 ML 혼잡도 예측 함수 연동
from services.data import (
    get_real_prediction,
    is_supported_station
)
# [C2] : 행사 상세 정보 ML 혼잡도 예측 함수 연동

# [C2] : 행사 상세 창 혼잡도 그래프 연동
from components.charts import congestion_bar
# [C2] : 행사 상세 창 혼잡도 그래프 연동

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
# [C2] : 행사 분류별 지도 마커 아이콘 설정
EVENT_MAP_ICONS = {
    "스포츠": '<circle cx="12" cy="12" r="9"/><path d="M6 5 Q15 12 6 19 M18 5 Q9 12 18 19"/>',

    "공연": '<path d="M9 18V5L20 3V16 M9 8L20 6"/><ellipse cx="6" cy="18" rx="3" ry="2"/><ellipse cx="17" cy="16" rx="3" ry="2"/>',

    "축제": '<path d="M3 21L8 8L16 16Z M13 3L12 7 M21 5L17 9 M21 13L18 13"/>',

    "전시·문화": '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8" cy="8" r="2"/><path d="M3 17L10 11L15 16L18 13L21 16"/>',

    "기타": '<rect x="4" y="6" width="16" height="15" rx="2"/><path d="M8 3V9 M16 3V9 M4 11H20"/>',
}
# [C2] : 행사 분류별 지도 마커 아이콘 설정


# [C2] : SVG 아이콘을 Pydeck 이미지 데이터로 변환
def make_event_icon(category):
    shape = EVENT_MAP_ICONS.get(
        category, EVENT_MAP_ICONS["기타"]
    )

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'width="48" height="48" viewBox="0 0 24 24" '
        'fill="none" stroke="white" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round">'
        f'{shape}</svg>'
    )

    encoded = base64.b64encode(
        svg.encode("utf-8")
    ).decode("ascii")

    return {
        "url": f"data:image/svg+xml;base64,{encoded}",
        "width": 48,
        "height": 48,
        "anchorX": 24,
        "anchorY": 24,
    }
# [C2] : SVG 아이콘을 Pydeck 이미지 데이터로 변환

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
    ss.ev_day = None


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
    today = date.today()
    query_day = ss.ev_day or (today if (today.year, today.month) == (ss.ev_month.year, ss.ev_month.month) else ss.ev_month)
    week_start = query_day - timedelta(days=query_day.weekday())
    week_end = week_start + timedelta(days=6)
    status, ALL, err = F.load_events(query_day)
    loading.empty()
    st.caption(f"수집 대상: {week_start:%Y-%m-%d} ~ {week_end:%Y-%m-%d} · 다른 주간은 날짜 선택 시 조회합니다.")
    source_names = {"culture": "서울시 문화행사", "stadium": "서울시 체육시설",
                    "olympic": "올림픽공원", "sisul": "서울시설공단"}
    sources = ALL.attrs.get("source_statuses", {})
    if status == "ok":
        incomplete = [label for key, label in source_names.items()
                      if sources.get(key, {}).get("status") not in {"ok", "empty"}
                      or sources.get(key, {}).get("raw_cache_stale")]
        if incomplete:
            st.warning("일부 출처 수집 실패 또는 이전 자료 사용: " + ", ".join(incomplete))
    @st.fragment(run_every=2)
    def watch_event_collection():
        from services import data as D
        state, _, _ = D.poll_live_event_rows(query_day)
        if state != "loading":
            st.rerun(scope="app")
    if status == "pending":
        watch_event_collection()

    cat, q, day, line, gid = ss.ev_cat or "전체", ss.ev_q or "", ss.ev_day, ss.ev_line, ss.ev_gid
    gsel = F.group_row(gid)
    base = F.filter_events(ALL, cat, None, line, gid, q)           # 날짜 제외 조건 (캘린더 점)
    shown = F.filter_events(base, "전체", day)                      # 목록·지도
    sig = (cat, day, line, gid, q.strip(), ss.ev_per)
    if ss.get("ev_sig") != sig:
        ss.ev_sig, ss.ev_page = sig, 1
    today = date.today()

    @st.dialog("행사 상세 정보", width="large")
    def detail_dialog(eid: str | list):

        # [C2] : 통합 행사의 회차별 일정 선택
        if isinstance(eid, list):
            options = ALL[ALL["event_id"].isin(eid)].sort_values(
                ["date", "start"]
            )

            if options.empty:
                st.warning("행사 정보를 찾을 수 없습니다.")
                return

            if len(options) > 1:
                labels = {
                    r.event_id: (
                        f"{r.date:%Y-%m-%d} · "
                        f"{r.start or '시간 미정'}"
                    )
                    for r in options.itertuples()
                }

                eid = st.selectbox(
                    "행사 일정 선택",
                    options["event_id"].tolist(),
                    format_func=lambda x: labels[x],
                    key="ev_detail_schedule",
                )
            else:
                eid = options.iloc[0]["event_id"]
        # [C2] : 통합 행사의 회차별 일정 선택

        hit = ALL[ALL["event_id"] == eid]
        if hit.empty:
            st.markdown('<div class="evx-state">행사 정보를 찾을 수 없습니다.</div>', unsafe_allow_html=True)
            return
        r = hit.iloc[0]

        # [C2] : 행사 상세 정보 및 혼잡도 그래프 2열 배치
        detail_left, detail_right = st.columns(
            [1, 1],
            gap="large"
        )

        # 좌측: 기존 행사 상세 정보
        with detail_left:
            st.markdown(
                card_html(r, detail=True),
                unsafe_allow_html=True
            )

            if r["description"] and str(r["description"]) != "nan":
                st.markdown(
                    f'<div class="evx-desc">{esc(r["description"])}</div>',
                    unsafe_allow_html=True
                )

            if isinstance(r["detail_url"], str) and r["detail_url"].startswith(("http://", "https://")):
                st.link_button(
                    "행사 출처 페이지",
                    r["detail_url"],
                    icon=":material/open_in_new:"
                )

            # [C2] : 행사 방문 추천 시간 출력 영역 생성
            recommendation_slot = st.empty()
            # [C2] : 행사 방문 추천 시간 출력 영역 생성

        # 우측: 행사 시간대별 예상 혼잡도
        with detail_right:
            st.markdown("**시간대별 예상 혼잡도**")

            # [C2] : 행사 혼잡도 예측에 필요한 데이터 추출

            # 행사 날짜 및 시간
            event_date = r["date"]
            event_start = r["start"]
            event_end = r["end"]

            # 연관 지하철역 정보 조회
            station_group = F.group_row(r["group_id"])

            if station_group:
                station_name = station_group["name"]
                station_lines = station_group["lines"]

                # ML 예측 모델에서 사용하는 역 이름으로 변환
                model_station = to_data_station(station_name)
                
                # [C2] : 행사 개최일 기준 실제 ML 혼잡도 예측

                # 모델 지원 역사 확인
                if not is_supported_station(station_name):
                    st.warning(
                        "현재 ML 모델이 지원하지 않는 지하철역입니다."
                    )

                else:
                    try:
                        # 행사 개최일의 시간대별 예측 데이터 조회
                        with st.spinner("혼잡도 예측 데이터를 불러오는 중..."):
                            prediction_df = get_real_prediction(
                                station_name,
                                event_date
                            )

                        # 기존 모델 혼잡도 등급 기준 유지
                        valid_levels = [
                            "여유",
                            "보통",
                            "약간 붐빔",
                            "붐빔"
                        ]

                        # 유효한 예측 데이터만 추출
                        prediction_df = prediction_df.loc[
                            prediction_df["hour"].between(0, 23)
                            & prediction_df["level"].isin(valid_levels)
                            & prediction_df["predicted"].map(
                                lambda v: math.isfinite(v) and v >= 0
                            )
                            & prediction_df["normal"].map(
                                lambda v: math.isfinite(v) and v >= 0
                            )
                        ].copy()

                        # 시간대 기준 정렬
                        prediction_df = prediction_df.sort_values(
                            "hour"
                        ).reset_index(drop=True)

                        if prediction_df.empty:
                            st.info("유효한 혼잡도 예측 데이터가 없습니다.")

                        else:
                            # [C2] : 행사 상세 창 Plotly 혼잡도 그래프

                            # ML 예측 데이터 연동 확인용
                            # 기존 데이터프레임 출력에서 그래프 출력으로 변경

                            # [C2] : 행사 전후 2시간 혼잡도 데이터 필터링

                            # 행사 시간을 그래프 시간 좌표로 변환
                            def to_hour(value):
                                if not value:
                                    return None

                                try:
                                    h, m = map(
                                        int,
                                        str(value).split(":")[:2]
                                    )

                                    if h == 24 and m == 0:
                                        return 24.0

                                    if not (0 <= h <= 23 and 0 <= m <= 59):
                                        return None

                                    return h + m / 60

                                except (ValueError, TypeError):
                                    return None

                            start_hour = to_hour(event_start)
                            end_hour = to_hour(event_end)

                            # [C2] : 행사 중심 및 전체 시간대 전환 기능

                            # 행사 시간 정보 유효성 확인
                            has_event_time = (
                                start_hour is not None
                                and end_hour is not None
                                and start_hour < end_hour
                            )

                            # [C2] : 행사 시간 정보에 따른 그래프 선택 버튼 제어

                            # 그래프 표시 범위 선택
                            chart_mode = st.segmented_control(
                                "그래프 표시 범위",
                                options=(
                                    [
                                        "전체 시간대",
                                        "행사 전후 2시간"
                                    ]
                                    if has_event_time
                                    else ["전체 시간대"]
                                ),
                                default=(
                                    "행사 전후 2시간"
                                    if has_event_time
                                    else "전체 시간대"
                                ),
                                required=True,
                                label_visibility="collapsed",
                                key=f"ev_detail_chart_mode_{eid}"
                            )

                            # [C2] : 행사 시간 정보에 따른 그래프 선택 버튼 제어

                            # 기본값: 전체 시간대
                            lo = 0
                            hi = 23

                            # 행사 시작 2시간 전 ~ 종료 2시간 후
                            if (
                                chart_mode == "행사 전후 2시간"
                                and has_event_time
                            ):
                                lo = max(
                                    0,
                                    math.floor(start_hour - 2)
                                )

                                hi = min(
                                    23,
                                    math.ceil(end_hour + 2)
                                )

                            # 선택된 시간대의 예측 데이터 추출
                            chart_df = prediction_df[
                                prediction_df["hour"].between(lo, hi)
                            ].copy()

                            # [C2] : 행사 중심 및 전체 시간대 전환 기능

                            # 해당 시간대 데이터가 없으면 전체 시간대 사용
                            if chart_df.empty:
                                chart_df = prediction_df.copy()
                                lo = 0
                                hi = 23

                            # [C2] : 행사 전후 2시간 혼잡도 데이터 필터링

                            # 기존 공통 혼잡도 그래프 함수 재사용
                            fig = congestion_bar(
                                chart_df,
                                now_hour=None,
                                height=300,
                                compact=False
                            )

                            # 예측 범례 이름 변경
                            for trace in fig.data:
                                if (
                                    trace.type == "bar"
                                    and "예측" in str(trace.name)
                                ):
                                    trace.name = "기준 예측"

                            # 상세 창 그래프 크기 및 여백 설정
                            fig.update_layout(
                                height=300,
                                margin=dict(
                                    l=4,
                                    r=4,
                                    t=40,
                                    b=35
                                ),
                                paper_bgcolor="rgba(0,0,0,0)",
                                plot_bgcolor="rgba(0,0,0,0)"
                            )

                            # [C2] : 행사 시간대 기준 X축 범위 조절

                            # X축 시간대 표시 설정
                            fig.update_xaxes(
                                range=[lo - 0.5, hi + 0.5],
                                tickmode="linear",
                                tick0=lo,
                                dtick=1 if hi - lo <= 10 else 3,
                                ticksuffix="시",
                                showticklabels=True,
                                automargin=True
                            )

                            # [C2] : 행사 시간대 기준 X축 범위 조절

                            # Y축 이용 인원 표시 설정
                            fig.update_yaxes(
                                tickformat=",.0f",
                                automargin=True
                            )

                            # [C2] : 그래프 내 행사 시작 및 종료 시간 강조

                            # [C2] : 행사 진행 시간 통합 표시

                            # 행사 시간을 그래프 시간 좌표로 변환
                            # 상단 데이터 필터링 영역에서 변환 완료

                            # 행사 분류별 색상 적용
                            event_color = cat_style(
                                r["category"]
                            )[0]

                            # 행사 진행 시간대 배경 음영 표시
                            if (
                                start_hour is not None
                                and end_hour is not None
                                and start_hour < end_hour
                            ):
                                fig.add_vrect(
                                    x0=start_hour,
                                    x1=end_hour,
                                    fillcolor=event_color,
                                    opacity=0.15,
                                    layer="below",
                                    line_width=0
                                )

                                # 행사 진행 시간 중앙 텍스트 표시
                                fig.add_annotation(
                                    x=(start_hour + end_hour) / 2,
                                    y=1.02,
                                    xref="x",
                                    yref="paper",
                                    text="<b>행사 진행 시간</b>",
                                    showarrow=False,
                                    font=dict(
                                        size=11,
                                        color=event_color
                                    ),
                                    bgcolor="rgba(255,255,255,0.9)",
                                    borderpad=3,
                                    xanchor="center",
                                    yanchor="bottom"
                                )

                            # 행사 시작 시간 표시
                            if start_hour is not None:
                                fig.add_vline(
                                    x=start_hour,
                                    line_width=1.5,
                                    line_dash="dash",
                                    line_color=event_color
                                )

                            # 행사 종료 시간 표시
                            if (
                                end_hour is not None
                                and (
                                    start_hour is None
                                    or end_hour > start_hour
                                )
                            ):
                                fig.add_vline(
                                    x=end_hour,
                                    line_width=1.5,
                                    line_dash="dash",
                                    line_color=event_color
                                )
                            
                            # [C2] : 행사 진행 시간 통합 표시

                            # [C2] : 그래프 내 행사 시작 및 종료 시간 강조

                            # 행사 시간을 그래프 시간 좌표로 변환
                            def to_hour(value):
                                if not value:
                                    return None

                                try:
                                    h, m = map(
                                        int,
                                        str(value).split(":")[:2]
                                    )

                                    if h == 24 and m == 0:
                                        return 24.0

                                    if not (0 <= h <= 23 and 0 <= m <= 59):
                                        return None

                                    return h + m / 60

                                except (ValueError, TypeError):
                                    return None

                            start_hour = to_hour(event_start)
                            end_hour = to_hour(event_end)

                            # 행사 분류별 색상 적용
                            event_color = cat_style(
                                r["category"]
                            )[0]

                            # 행사 진행 시간대 배경 음영 표시
                            if (
                                start_hour is not None
                                and end_hour is not None
                                and start_hour < end_hour
                            ):
                                fig.add_vrect(
                                    x0=start_hour,
                                    x1=end_hour,
                                    fillcolor=event_color,
                                    opacity=0.15,
                                    layer="below",
                                    line_width=0
                                )

                            # [C2] : 행사 시간 텍스트 겹침 방지

                                                        # [C2] : 행사 시작 및 종료 문구 제거

                            # 행사 시작 시간 표시
                            if start_hour is not None:
                                fig.add_vline(
                                    x=start_hour,
                                    line_width=1.5,
                                    line_dash="dash",
                                    line_color=event_color
                                )

                            # 행사 종료 시간 표시
                            if (
                                end_hour is not None
                                and (
                                    start_hour is None
                                    or end_hour > start_hour
                                )
                            ):
                                fig.add_vline(
                                    x=end_hour,
                                    line_width=1.5,
                                    line_dash="dash",
                                    line_color=event_color
                                )

                            
                            # [C2] : 행사 시간 텍스트 겹침 방지
                            
                            # [C2] : 그래프 내 행사 시작 및 종료 시간 강조

                            # Plotly 혼잡도 그래프 출력
                            st.plotly_chart(
                                fig,
                                use_container_width=True,
                                config={
                                    "displayModeBar": False
                                },
                                key="ev_detail_chart"
                            )

                            # [C2] : 혼잡도 예측 안내 문구 하단 배치
                            st.caption(
                                "승하차 합산 · 행사 영향 미반영 · "
                                "01~04시 미수집"
                            )
                            # [C2] : 혼잡도 예측 안내 문구 하단 배치

                            # [C2] : ML 예측 기반 행사 도착 및 귀가 시간 추천

                            # 행사 시작 및 종료 시간이 모두 있는 경우
                            if has_event_time:

                                # 추천 시간 계산용 데이터 추출
                                # 미수집 및 특수 집계 시간대 제외
                                recommend_df = prediction_df[
                                    prediction_df["hour"].between(6, 23)
                                ].copy()

                                # 행사 시작 전 2시간 이내 도착 후보
                                arrival_df = recommend_df[
                                    (recommend_df["hour"] >= start_hour - 2)
                                    & (recommend_df["hour"] + 1 <= start_hour)
                                ]

                                # 행사 종료 후 2시간 이내 귀가 후보
                                departure_df = recommend_df[
                                    (recommend_df["hour"] >= end_hour)
                                    & (recommend_df["hour"] + 1 <= end_hour + 2)
                                ]

                                # 좌측 행사 상세 정보 아래 추천 시간 출력
                                with recommendation_slot.container():

                                    st.divider()

                                    st.markdown(
                                        "**행사 방문 추천 시간**"
                                    )

                                    # [C2] : 추천 시간 카드 디자인 및 가로 배치 개선

                                    # 혼잡도 등급별 색상 설정
                                    level_colors = {
                                        "여유": "#22c55e",
                                        "보통": "#facc15",
                                        "약간 붐빔": "#fb923c",
                                        "붐빔": "#ef4444"
                                    }

                                    # 추천 카드 가로 2열 배치
                                    arrival_col, departure_col = st.columns(
                                        2,
                                        gap="small"
                                    )

                                    # 추천 도착 및 귀가 시간 출력
                                    for col, title, icon, candidates in [
                                        (
                                            arrival_col,
                                            "추천 도착",
                                            "login",
                                            arrival_df
                                        ),
                                        (
                                            departure_col,
                                            "추천 귀가",
                                            "logout",
                                            departure_df
                                        )
                                    ]:

                                        with col:
                                            with st.container(border=True):

                                                st.markdown(
                                                    f"**:material/{icon}: {title}**"
                                                )

                                                if not candidates.empty:

                                                    best = candidates.loc[
                                                        candidates["predicted"].idxmin()
                                                    ]

                                                    hour = int(best["hour"])
                                                    level = best["level"]

                                                    # 기존 혼잡도 등급에 따른 색상 적용
                                                    color = level_colors.get(
                                                        level,
                                                        "#808080"
                                                    )

                                                    # 추천 시간 및 이용 인원 표시
                                                    st.markdown(
                                                        f"""
                                                        <div style="
                                                            font-size:19px;
                                                            font-weight:700;
                                                            color:#39765A;
                                                            margin:4px 0 12px;
                                                        ">
                                                            {hour:02d}:00 ~ {hour + 1:02d}:00
                                                        </div>

                                                        <div style="
                                                            font-size:12px;
                                                            color:#808080;
                                                        ">
                                                            예상 이용 인원
                                                        </div>

                                                        <div style="
                                                            font-size:22px;
                                                            font-weight:700;
                                                            margin:2px 0 8px;
                                                        ">
                                                            {best['predicted']:,.0f}명
                                                        </div>

                                                        <div style="
                                                            display:flex;
                                                            align-items:center;
                                                            gap:6px;
                                                            font-size:13px;
                                                            font-weight:600;
                                                        ">
                                                            <span style="
                                                                width:9px;
                                                                height:9px;
                                                                border-radius:50%;
                                                                background:{color};
                                                            "></span>
                                                            {level}
                                                        </div>
                                                        """,
                                                        unsafe_allow_html=True
                                                    )

                                                else:
                                                    st.caption(
                                                        "추천 가능한 시간대의 "
                                                        "예측 데이터가 없습니다."
                                                    )

                                    # [C2] : 추천 시간 카드 디자인 및 가로 배치 개선

                                    st.caption(
                                        "※ 행사 영향이 반영되지 않은 "
                                        "ML 기준 예측에 따른 추천입니다."
                                    )

                            # [C2] : ML 예측 기반 행사 도착 및 귀가 시간 추천

                            # [C2] : 행사 상세 창 Plotly 혼잡도 그래프

                    except Exception as exc:
                        print(
                            "[C2] Event prediction failed:",
                            type(exc).__name__,
                            str(exc)
                        )

                        st.error(
                            "혼잡도 예측 데이터를 불러오지 못했습니다."
                        )

                # [C2] : 행사 개최일 기준 실제 ML 혼잡도 예측

            else:
                st.warning(
                    "연관 지하철역 정보가 없어 "
                    "혼잡도를 예측할 수 없습니다."
                )

            # [C2] : 행사 혼잡도 예측에 필요한 데이터 추출

        # [C2] : 행사 상세 정보 및 혼잡도 그래프 2열 배치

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
            ev_days = F.active_days(base, week_start, week_end)  # 여러 날 축제·전시는 실제 기간 전체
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
            note = ("선택 주간 행사 수집 중 · 다른 주간은 날짜 선택 시 조회" if status == "pending" else
                    "데이터 조회 실패로 행사 예정일을 표시할 수 없습니다" if status == "error"
                    else f"수집 주간 내 {'' if cat == '전체' else cat + ' '}행사 기간 표시일 "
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
                    "pending": ("cloud_sync", "행사 데이터 수집 중",
                                "수집 완료 후 선택 주간의 실제 행사가 자동으로 표시됩니다."),
                    "error": ("error", "행사 데이터를 불러오지 못했습니다", esc(err) or "잠시 후 다시 시도해 주세요."),
                    "empty": ("search_off", "수집된 자료에서 조건에 맞는 행사가 확인되지 않습니다", "분류·날짜·호선·지하철역·검색어 조건을 바꿔 보세요."),
                }[kind]
                st.markdown(f'<div class="evx-empty {kind}">{mi(msg[0])}<b>{msg[1]}</b><span>{msg[2]}</span></div>',
                            unsafe_allow_html=True)

            if view == "지도 보기":
                # ---- 지도 보기: 현재 조건의 전체 행사 (페이지 제한 없음) ----
                # [C2]: 행사 좌표 누락 시 연관 지하철역 좌표 활용
                pts = shown[
                    shown["venue_lat"].notna() &
                    shown["venue_lon"].notna()
                ] if not shown.empty else shown

                venue_rows = []
                fallback_count = 0

                for r in shown.itertuples():

                    # 실제 행사 장소 좌표 확인
                    try:
                        lat = float(r.venue_lat)
                        lon = float(r.venue_lon)
                        valid = (
                            math.isfinite(lat)
                            and math.isfinite(lon)
                            and -90 <= lat <= 90
                            and -180 <= lon <= 180
                        )
                    except (TypeError, ValueError):
                        valid = False

                    if valid:
                        position_text = "실제 행사 장소"

                    # 행사 좌표가 없으면 연관 역 좌표 활용
                    elif r.group_id in G.index:
                        lat = float(G.at[r.group_id, "lat"])
                        lon = float(G.at[r.group_id, "lon"])

                        if not math.isfinite(lat) or not math.isfinite(lon):
                            continue

                        station_name = G.at[r.group_id, "name"]
                        position_text = f"{station_name}역 기준 표시 (실제 행사 위치 아님)"
                        fallback_count += 1

                    else:
                        continue

                    venue_rows.append({
                        # [C2]: 행사 마커 위치 유형 구분
                        "pos": [lon, lat],
                        "is_fallback": not valid,
                        # [C2]: 행사 마커 위치 유형 구분
                        
                        # [C2]: 지도 위 행사명 표시 데이터 추가
                        "name": esc(r.event_name),
                        "label": (
                            str(r.event_name)[:12] + "…"
                            if len(str(r.event_name)) > 12
                            else str(r.event_name)
                        ),
                        # [C2]: 지도 위 행사명 표시 데이터 추가
                        "sub": (
                            f"{esc(r.venue)} · "
                            f"{r.date:%m/%d} {r.start or ''}"
                        ),
                        "event_id": r.event_id,

                        # [C2] : 동일 행사 그룹화에 필요한 데이터 추가
                        "event_name": str(r.event_name).strip(),
                        "venue": esc(r.venue).strip(),
                        "venue_key": str(r.venue).strip(),
                        "group_id": str(r.group_id),
                        "event_date": r.date.strftime("%Y-%m-%d"),
                        "event_time": str(r.start or ""),
                        # [C2] : 동일 행사 그룹화에 필요한 데이터 추가

                        "color": subway_map._rgb(cat_style(r.category)[0]) + [235],

                        # [C2] : 행사 분류별 아이콘 데이터 추가
                        "map_icon": make_event_icon(r.category),
                        # [C2] : 행사 분류별 아이콘 데이터 추가

                        "tooltip_level": esc(position_text),
                        "tooltip_count": ""
                    })
                # [C2]: 행사 좌표 누락 시 연관 지하철역 좌표 활용

                # [C2] : 동일 행사 마커 그룹화
                mapped_event_count = len(venue_rows)
                grouped_events = {}

                for row in venue_rows:
                    key = (
                        row["event_name"],
                        row["venue_key"],
                        row["group_id"],
                    )

                    # 장소 정보가 없으면 잘못 통합되지 않도록 개별 유지
                    if row["venue_key"].lower() in ("", "none", "nan"):
                        key = (row["event_id"],)

                    if key not in grouped_events:
                        grouped_events[key] = {
                            **row,
                            "event_ids": [],
                            "schedules": [],
                        }

                    group = grouped_events[key]

                    if row["event_id"] not in group["event_ids"]:
                        group["event_ids"].append(row["event_id"])
                        group["schedules"].append(
                            f'{row["event_date"]} {row["event_time"]}'
                        )

                    # 실제 행사 좌표가 존재하면 우선 사용
                    if group["is_fallback"] and not row["is_fallback"]:
                        group["pos"] = row["pos"]
                        group["is_fallback"] = False
                        group["tooltip_level"] = row["tooltip_level"]

                venue_rows = list(grouped_events.values())

                for row in venue_rows:
                    row["event_count"] = len(row["event_ids"])
                    row["schedules"].sort()

                    if row["event_count"] > 1:
                        row["label"] += f' ({row["event_count"]}회)'
                        row["sub"] = (
                            f'{row["venue"]} · '
                            f'{row["event_count"]}회 일정'
                        )

                    # [C2] : 단일 행사 일정 표시 형식 통일
                    else:
                        row["sub"] = row["venue"]

                    # [C2] : 행사 툴팁 회차별 일정 줄바꿈
                    row["tooltip_count"] = (
                        "행사 일정\n"
                        + "\n".join(row["schedules"])
                    )
                    # [C2] : 행사 툴팁 회차별 일정 줄바꿈
                    # [C2] : 단일 행사 일정 표시 형식 통일

                # [C2] : 동일 행사 마커 그룹화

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

                # [C2] 보정된 역사 좌표와 행사 연관 역사 좌표 동기화
                corrected_stations = subway_map.load_stations()

                def nearest_station(name, lat, lon, sub):
                    candidates = corrected_stations[corrected_stations["station"] == name]
                    wanted = set(subway_map.station_key(name, sub)[1])
                    candidates = candidates[candidates["sub"].map(
                        lambda value: bool(wanted.intersection(subway_map.station_key(name, value)[1]))
                    ).astype(bool)]
                    if candidates.empty:
                        return None
                    distances = (candidates["lat"] - lat) ** 2 + (candidates["lon"] - lon) ** 2
                    return candidates.loc[distances.idxmin()]

                for row in stn_rows:
                    lon, lat = row["pos"]
                    nearest = nearest_station(row["station"], lat, lon, row["sub"])
                    row["prediction_key"] = None
                    if nearest is not None:
                        row["pos"] = nearest["pos"]
                        row["prediction_key"] = subway_map.station_key(nearest["station"], nearest["sub"])

                focus = (float(gsel["lat"]), float(gsel["lon"])) if gsel else None
                if gsel:
                    nearest = nearest_station(gsel["name"], *focus, " · ".join(gsel["lines"]))
                    if nearest is not None:
                        focus = (float(nearest["lat"]), float(nearest["lon"]))

                # [C1] 홈과 동일한 날짜·시간대 ML 예측 캐시 재사용
                now = datetime.now(ZoneInfo("Asia/Seoul"))
                target_date = day if day else query_day
                now_hour = now.hour
                with st.spinner("지하철역 혼잡도를 불러오는 중..."):
                    map_results, failures = get_map_prediction(target_date, now_hour)

                # [C1] 지원 호선에 속하는 유일한 역사에만 ML 예측값 배정
                predictions = {value["station"]: value for value in map_results.values()}
                supported_lines = {f"{i}호선" for i in range(1, 9)}
                supported = corrected_stations[corrected_stations["sub"].map(
                    lambda sub: bool(supported_lines.intersection(subway_map.station_key("", sub)[1]))
                ).astype(bool)]
                name_counts = supported["station"].map(to_data_station).value_counts()
                map_levels, map_counts = {}, {}
                for item in supported.itertuples():
                    model_name = to_data_station(item.station)
                    if name_counts.get(model_name, 0) != 1:
                        continue
                    prediction = predictions.get(model_name)
                    if prediction is None:
                        continue
                    key = subway_map.station_key(item.station, item.sub)
                    map_levels[key] = prediction["level"]
                    map_counts[key] = prediction["count"]

                # [C2] 행사 연관 역사 툴팁 및 색상
                for row in stn_rows:
                    key = row.pop("prediction_key", None)
                    level = map_levels.get(key, "데이터 없음")
                    count = map_counts.get(key)
                    row["level"] = level
                    row["color"] = subway_map.congestion_color(level)
                    row["count_text"] = f"{count:,.0f}명" if count is not None else "데이터 없음"
                    row["tooltip_level"] = f"예상 혼잡도: {level}"
                    row["tooltip_count"] = f"예측 이용 인원: {row['count_text']}"

                # [C2]: 행사 마커와 혼잡도 마커 겹침 방지

                # [C2] : 동일 역 주변 행사 마커 원형 분산
                event_offsets = {}

                # 연관 지하철역 좌표별 행사 그룹화
                for row in venue_rows:
                    if not row["is_fallback"]:
                        continue

                    lon, lat = row["pos"]
                    key = (lon, lat)

                    event_offsets.setdefault(key, []).append(row)

                # 같은 역의 여러 행사를 좌우로 분산
                # 기존 좌우 분산 방식에서 원형 분산 방식으로 개선
                for (lon, lat), rows in event_offsets.items():

                    count = len(rows)

                    # 행사 수에 따라 분산 반경 조절
                    radius = min(
                        650,
                        max(250, count * 100)
                    )

                    for index, row in enumerate(rows):

                        # 행사 수에 따라 각도 균등 분배
                        angle = (
                            math.pi / 2
                            + 2 * math.pi * index / count
                        )

                        # 미터 단위 거리를 위도·경도로 변환
                        offset_lat = (
                            radius * math.sin(angle) / 111320
                        )

                        offset_lon = (
                            radius * math.cos(angle)
                            / (111320 * math.cos(math.radians(lat)))
                        )

                        row["pos"] = [
                            lon + offset_lon,
                            lat + offset_lat
                        ]

                # [C2] : 동일 역 주변 행사 마커 원형 분산
                # [C2]: 행사 마커와 혼잡도 마커 겹침 방지

                deck = subway_map.subway_deck(focus, levels=map_levels, counts=map_counts)

                # C2 행사 연관 역 레이어 수정-----
                deck.layers.append(pdk.Layer("ScatterplotLayer", stn_rows, id="ev_station", get_position="pos",
                                             get_radius=120, radius_min_pixels=6, radius_max_pixels=10,
                                             get_fill_color="color", stroked=True,
                                             get_line_color=[41, 76, 70, 255], line_width_min_pixels=3, pickable=True))
                # C2 행사 연관 역 레이어 수정-----
                # [C2] : 행사 마커 배경 디자인 개선
                deck.layers.append(
                    pdk.Layer(
                        "ScatterplotLayer",
                        venue_rows,
                        id="ev_venue",
                        get_position="pos",
                        # [C2] : 행사 마커 배경 크기 확대
                        get_radius=160,
                        radius_min_pixels=16,
                        radius_max_pixels=18,
                        # [C2] : 행사 마커 배경 크기 확대
                        get_fill_color="color",
                        stroked=True,
                        get_line_color=[255, 255, 255, 255],
                        line_width_min_pixels=2,
                        pickable=True,
                    )
                )
                # [C2] : 행사 마커 배경 디자인 개선

                # [C2] : 행사 마커 중앙에 분류별 아이콘 표시
                if venue_rows:
                    deck.layers.append(
                        pdk.Layer(
                            "IconLayer",
                            venue_rows,
                            id="ev_icon",
                            get_position="pos",
                            get_icon="map_icon",

                            # 아이콘 크기
                            # [C2] : 행사 아이콘 크기 확대
                            get_size=24,
                            size_units="'pixels'",
                            # [C2] : 행사 아이콘 크기 확대

                            # 아이콘 중앙 정렬
                            get_pixel_offset=[0, 0],

                            billboard=True,
                            pickable=False,
                        )
                    )
                # [C2] : 행사 마커 중앙에 분류별 아이콘 표시

                # [C2]: 행사명 겹침 방지를 위한 위치 분산 (추가)
                for idx, row in enumerate(venue_rows):
                    offsets = [
                        [0, -20],   # 위쪽
                        [0, 25],    # 아래쪽
                        [0, -40],   # 위쪽 두 번째
                        [0, 45],    # 아래쪽 두 번째
                    ]

                    row["label_offset"] = offsets[idx % 4]

                # [C2]: 행사 마커 주변에 행사명 표시
                if venue_rows:
                    deck.layers.append(
                        pdk.Layer(
                            "TextLayer",
                            data=venue_rows,
                            id="ev_label",
                            get_position="pos",
                            get_text="label",

                            # [C2] : 행사명 가독성 개선
                            get_size=12,
                            size_units="'pixels'",
                            size_min_pixels=12,
                            size_max_pixels=12,
                            # [C2] : 행사명 가독성 개선

                            get_color=[0, 0, 0, 255],
                            get_angle=0,
                            get_text_anchor="'middle'",

                            # 수정: 텍스트 중앙 정렬
                            get_alignment_baseline="'center'",

                            # 수정: 행사명 위치 분산
                            get_pixel_offset="label_offset",

                            font_family="'Malgun Gothic'",
                            character_set="'auto'",

                            # 추가: 행사명 흰색 배경
                            background=True,
                            get_background_color=[255, 255, 255, 230],
                            background_padding=[5, 3, 5, 3],

                            billboard=True,
                            pickable=False,
                        )
                    )

                ss.setdefault("ev_map_n", 0)
                mkey = f"ev_map_{ss.ev_map_n}"

                # [C2] : 통합 행사 마커 클릭 처리
                def on_map(k=mkey):
                    objs = ((ss.get(k) or {}).get("selection") or {}).get("objects") or {}

                    if objs.get("ev_venue"):
                        selected = objs["ev_venue"][0]

                        ss.ev_detail = selected.get(
                            "event_ids",
                            [selected["event_id"]]
                        )

                        ss.ev_map_n += 1
                # [C2] : 통합 행사 마커 클릭 처리

                # [C2] 혼잡도 예측 기준 안내
                st.caption(
                    f"혼잡도 예측 기준: {target_date:%Y-%m-%d} "
                    f"{now_hour:02d}시 · ML 예측 {len(map_levels)}개 역 반영 · 행사 영향 미반영"
                )
                # [C2] 혼잡도 예측 기준 안내
                if 1 <= now_hour <= 4:
                    st.caption("01~04시 미수집 시간대 · 혼잡도 색상 미표시")
                if failures:
                    st.caption(f"예측 실패 또는 무효 결과 {failures}개 제외")

                # [C2] : 지도 내부 표시 설정 패널 CSS
                st.markdown("""
                <style>

                /* 지도 전체 컨테이너 */
                .st-key-evx_map_overlay {
                    position: relative;
                }

                /* [C2] : 지도 표시 설정 패널 반투명 디자인 개선 */

                /* 지도 내부 표시 설정 패널 */
                .st-key-evx_map_controls {
                    position: absolute !important;
                    top: 12px;
                    right: 48px;
                    width: 175px !important;
                    z-index: 20;

                    background: rgba(255, 255, 255, 0.85);
                    backdrop-filter: blur(8px);
                    -webkit-backdrop-filter: blur(8px);

                    border: 1px solid rgba(255, 255, 255, 0.9);
                    border-radius: 12px;
                    box-shadow: 0 4px 16px rgba(41, 76, 70, 0.12);

                    overflow: hidden;
                }

                /* [C2] : 지도 표시 설정 패널 반투명 디자인 개선 */
                /* 설정 패널 테두리 정리 */
                .st-key-evx_map_controls [data-testid="stExpander"] {
                    border: none;
                    background: transparent;
                }

                /* 체크박스 글자 크기 */
                .st-key-evx_map_controls label p {
                    font-size: 12px !important;
                    color: #294C46;
                }

                /* 지도 영역 */
                .st-key-evx_mapbox {
                    position: relative;
                    z-index: 1;
                }

                /* [C2] : 지도 내부 범례 패널 디자인 */

                /* [C2] : 지도 내부 범례 여백 최적화 */

                /* [C2] : 지도 범례 하단 위치 보정 */

                /* 범례 패널 위치 */
                .st-key-evx_map_legend {
                    position: absolute !important;
                    bottom: 32px;
                    left: 12px;
                    width: 220px !important;
                    max-width: calc(100% - 24px);
                    z-index: 20;
                }

                /* [C2] : 지도 범례 하단 위치 보정 */

                /* [C2] : 지도 내부 범례 여백 최적화 */

                /* [C2] : 지도 범례 패널 반투명 디자인 개선 */

                /* 범례 패널 배경 */
                .evx-overlay-legend {
                    background: rgba(255, 255, 255, 0.85);
                    backdrop-filter: blur(8px);
                    -webkit-backdrop-filter: blur(8px);

                    border: 1px solid rgba(255, 255, 255, 0.9);
                    border-radius: 12px;
                    padding: 12px;

                    box-shadow: 0 4px 16px rgba(41, 76, 70, 0.12);

                    color: #294C46;
                    font-size: 11px;
                }

                /* [C2] : 지도 범례 패널 반투명 디자인 개선 */

                /* 범례 제목 */
                .evx-legend-title {
                    font-size: 12px;
                    font-weight: 700;
                    margin-bottom: 8px;
                }

                /* 범례 2열 배치 */
                .evx-legend-grid {
                    display: grid;
                    grid-template-columns: 1fr 1fr;
                    gap: 7px;
                }

                /* 범례 개별 항목 */
                .evx-legend-item {
                    display: inline-flex;
                    align-items: center;
                    gap: 5px;
                    white-space: nowrap;
                }

                /* 행사 분류와 혼잡도 구분선 */
                .evx-legend-divider {
                    border-top: 1px solid #e2e8e5;
                    margin: 10px 0;
                }

                /* [C2] : 지도 내부 범례 패널 디자인 */

                /* [C2] : 지도 범례 접기 및 펼치기 디자인 */

                /* 범례 제목 클릭 영역 */
                .evx-legend-summary {
                    display: flex;
                    align-items: center;
                    justify-content: space-between;
                    font-size: 13px;
                    font-weight: 700;
                    cursor: pointer;
                    list-style: none;
                    user-select: none;
                }

                /* 기본 화살표 제거 */
                .evx-legend-summary::-webkit-details-marker {
                    display: none;
                }

                /* [C2] : 지도 범례 화살표 방향 반전 */

                /* 접힌 상태 화살표 */
                .evx-legend-summary::after {
                    content: "";
                    width: 7px;
                    height: 7px;
                    border-right: 2px solid #294C46;
                    border-bottom: 2px solid #294C46;
                    transform: rotate(225deg);
                    margin-right: 3px;
                }

                /* 펼쳐진 상태 화살표 */
                .evx-overlay-legend[open] > .evx-legend-summary::after {
                    transform: rotate(45deg);
                }

                /* [C2] : 지도 범례 화살표 방향 반전 */

                /* 범례 내부 콘텐츠 */
                .evx-legend-content {
                    border-top: 1px solid #e2e8e5;
                    margin-top: 10px;
                    padding-top: 10px;
                }

                /* 접힌 상태의 범례 패널 크기 */
                .evx-overlay-legend:not([open]) {
                    padding: 10px 12px;
                }

                /* [C2] : 지도 범례 접기 및 펼치기 디자인 */

                </style>
                """, unsafe_allow_html=True)
                # [C2] : 지도 내부 표시 설정 패널 CSS

                # [C2] : 지도 내부 표시 설정 패널 구현
                with st.container(key="evx_map_overlay"):

                    # [C2] : 지도 레이어 표시 설정
                    with st.container(key="evx_map_controls"):
                        # [C2] : 지도 표시 설정 기본 접힘 적용
                        with st.expander("지도 표시 설정", expanded=False):
                            # [C2] : 지도 표시 설정 기본 접힘 적용

                            show_lines = st.checkbox(
                                "지하철 노선",
                                value=True,
                                key="ev_show_lines"
                            )

                            show_congestion = st.checkbox(
                                "역별 혼잡도",
                                value=True,
                                key="ev_show_congestion"
                            )

                            show_events = st.checkbox(
                                "행사 마커",
                                value=True,
                                key="ev_show_events"
                            )

                            # [C2] : 행사명 기본 표시 비활성화

                            # [C2] : 행사명 체크박스 세션 상태 초기화
                            if "ev_show_labels_v2" not in st.session_state:
                                st.session_state["ev_show_labels_v2"] = False

                            show_labels = st.checkbox(
                                "행사명",
                                key="ev_show_labels_v2",
                                disabled=not show_events
                            )
                            # [C2] : 행사명 체크박스 세션 상태 초기화

                            # [C2] : 행사명 기본 표시 비활성화
                    # [C2] : 지도 레이어 표시 설정

                    # [C2] : 체크박스 선택에 따른 지도 레이어 ON/OFF
                    layer_visibility = {
                        "subway_lines": show_lines,
                        "station_dots": show_congestion,
                        "station_hit": show_congestion,
                        "ev_station": show_congestion,
                        "ev_venue": show_events,
                        "ev_icon": show_events,
                        "ev_label": show_events and show_labels,
                    }

                    for layer in deck.layers:
                        layer.visible = layer_visibility.get(
                            layer.id, True
                        )
                    # [C2] : 체크박스 선택에 따른 지도 레이어 ON/OFF

                    with st.container(key="evx_mapbox"):
                        st.pydeck_chart(
                            deck,
                            height=600,
                            key=mkey,
                            on_select=on_map,
                            selection_mode="single-object"
                        )

                    # [C2] : 지도 내부 범례 패널 구현
                    with st.container(key="evx_map_legend"):

                        # [C2] : 행사 및 혼잡도 지도 범례 디자인 통일

                        # 행사 분류별 아이콘 범례
                        legend = "".join(
                            f'<span class="evx-legend-item">'
                            f'<span style="display:inline-flex; '
                            f'align-items:center; justify-content:center; '
                            f'width:22px; height:22px; '
                            f'background:{c}; border-radius:50%;">'
                            f'<img src="{make_event_icon(n)["url"]}" '
                            f'width="15" height="15">'
                            f'</span>{n}</span>'
                            for n, (c, *_r) in CAT_STYLE.items()
                            if n != "전체"
                        )

                        # 혼잡도 등급별 색상 범례
                        congestion_legend = "".join(
                            f'<span class="evx-legend-item">'
                            f'<span style="width:10px; height:10px; '
                            f'background:{color}; border-radius:50%;"></span>'
                            f'{level}</span>'
                            for level, color in subway_map.CONGESTION_COLORS.items()
                        )

                        # 행사 및 혼잡도 범례 통합 출력
                        # [C2] : 지도 범례 접기 및 펼치기 기능 추가
                        st.markdown(
                            # [C2] : 지도 범례 기본 접힘 상태 적용
                            '<details class="evx-overlay-legend">'
                            # [C2] : 지도 범례 기본 접힘 상태 적용

                            '<summary class="evx-legend-summary">'
                            '지도 범례</summary>'

                            '<div class="evx-legend-content">'

                            '<div class="evx-legend-title">'
                            '행사 분류</div>'

                            '<div class="evx-legend-grid">'
                            + legend +
                            '</div>'

                            '<div class="evx-legend-item" '
                            'style="margin-top:6px;">'
                            '<span style="width:12px; height:12px; '
                            'border:2px solid #294C46; '
                            'border-radius:50%;"></span>'
                            '연관 지하철역</div>'

                            '<div class="evx-legend-divider"></div>'

                            '<div class="evx-legend-title">'
                            '예상 혼잡도</div>'

                            '<div class="evx-legend-grid">'
                            + congestion_legend +
                            '</div></div></details>',

                            unsafe_allow_html=True
                        )
                        # [C2] : 지도 범례 접기 및 펼치기 기능 추가

                        # [C2] : 행사 및 혼잡도 지도 범례 디자인 통일

                    # [C2] : 지도 내부 범례 패널 구현

                # [C2] : 지도 내부 표시 설정 패널 구현
                # [C2] : 행사 지도 이용 안내 줄 간격 개선
                if venue_rows:
                    notes = [
                        "행사 마커를 클릭하면 상세 일정과 행사 정보를 확인할 수 있습니다."
                    ]

                    if any(row["event_count"] > 1 for row in venue_rows):
                        notes.append(
                            "행사명 옆 (N회)는 현재 검색 조건에 포함된 동일 행사의 일정 수입니다."
                        )

                    if any(row["is_fallback"] for row in venue_rows):
                        notes.append(
                            "※ 실제 장소 좌표가 없는 행사는 연관 지하철역 주변에 표시됩니다."
                        )

                    st.markdown(
                        '<div style="font-size:13px; color:#808080; '
                        'line-height:1.4; margin:0; padding:0;">'
                        + "<br>".join(notes)
                        + "</div>",
                        unsafe_allow_html=True
                    )
                # [C2] : 행사 지도 이용 안내 줄 간격 개선

                if status == "pending":
                    st.markdown(f'<div class="evx-mapnote">{mi("cloud_sync")}행사 데이터 수집 중 — 완료 후 행사 위치가 표시됩니다</div>',
                                unsafe_allow_html=True)
                elif status == "error":
                    state_box("error")
                elif shown.empty:
                    st.markdown(f'<div class="evx-mapnote">{mi("search_off")}수집 자료에서 조건에 맞는 행사가 확인되지 않습니다</div>',
                                unsafe_allow_html=True)
                else:
                    # [C2] : 통합 행사 마커 표시 건수 안내
                    miss = len(shown) - mapped_event_count

                    fallback_markers = sum(
                        row["is_fallback"] for row in venue_rows
                    )

                    st.markdown(
                        f'<div class="evx-mapnote">{mi("place")}'
                        f'행사 일정 {mapped_event_count}건'
                        f' · 통합 마커 {len(venue_rows)}개'
                        f' · 실제 행사 위치 {len(venue_rows) - fallback_markers}개'
                        f' · 연관 역 기준 {fallback_markers}개'
                        + (f' · 위치 정보 없는 행사 {miss}건 제외' if miss else "")
                        + "</div>",
                        unsafe_allow_html=True
                    )
                    # [C2] : 통합 행사 마커 표시 건수 안내
                    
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
        top_covered = week_start <= today and today + timedelta(days=6) <= week_end
        top = F.top_stations(F.filter_events(ALL, cat, None, line, None, ""), today) if status == "ok" and top_covered else None
        if top is None or top.empty:
            rows = "".join(f'<div class="evx-rank skel"><b>{i:02d}</b><span class="nm">--</span>'
                           f'<span class="bar"><i style="width:0"></i></span><span class="ct">--</span></div>'
                           for i in range(1, 6))
            msg = ("행사 수집 완료 후 순위가 표시됩니다" if status == "pending" else
                   "데이터 조회 실패로 순위를 표시할 수 없습니다" if status == "error" else
                   "향후 7일 전체가 현재 수집 범위에 포함되지 않습니다" if not top_covered else
                   "수집된 향후 7일 자료에서 조건에 맞는 행사가 확인되지 않습니다")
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
                        + ("행사 데이터 수집 중 — 완료 후 확인된 회차를 비교합니다"
                           if status == "pending" else "데이터 조회 실패로 동시 개최 여부를 확인할 수 없습니다")
                        + "</div>", unsafe_allow_html=True)
            st.button("혼잡도 확인", key="ev_ov_go", icon=":material/monitoring:", disabled=True)
        else:
            scope = F.filter_events(ALL, cat, None, line, gid, q)
            days = [day] if day else [week_start + timedelta(days=i) for i in range(7)]  # 조회 주간
            ovs = F.overlaps(scope, days)
            if not ovs:
                st.markdown(f'<div class="evx-ovempty">{mi("event_available")}'
                            f'{"선택한 날짜" if day else "수집 주간"} 수집 자료에서 같은 역의 확인된 행사 시간 중첩이 없습니다'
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
