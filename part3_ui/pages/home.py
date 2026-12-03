"""
홈 = 실시간 지도 화면 (상단 '홈' / 왼쪽 '실시간 지도' 공통). AI 챗봇 패널도 여기서 열림

- 박스마다 고유 key(area_*)가 있다. 박스 크기·간격·디자인은 assets/style.css 에서 관리
- 화면에 나오는 값은 실제 ML 예측 및 수집된 행사 피처 결과
- 이전 예시 화면은 legacy/home_dashboard_v1.py 에 보관 (실행되지 않음)
"""
import math
from html import escape
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import services.data as data_service
from components import subway_map
from components import linemap  # 홈 노선도 (SVG). 지리 지도(subway_map)는 행사 안내 화면용으로 유지  # [C2] 지하철 노선도 → area_map
from components.charts import congestion_bar, CONGESTION_COLORS  # [C2] 혼잡도 그래프 → area_chart
from services.data import (get_station_info, get_stations, get_weather,
                           get_real_prediction, is_supported_station, summarize)
from services.map_prediction import get_map_prediction, EXCLUDED_MAP_IDS
from utils import chat_panel
from utils.ui import shell

def prediction_event_summary(statuses, unit="시간대"):
    """Summarize actual model statuses, not the event collection alone."""
    values = list(statuses)
    if not values:
        return "예측 데이터 없음"
    confirmed = values.count("confirmed")
    partial = values.count("partial")
    none = values.count("none")
    unknown = len(values) - confirmed - partial - none
    parts = []
    if confirmed:
        parts.append(f"행사 피처 반영 {confirmed}{unit}")
    if partial:
        parts.append(f"일부 행사 피처 반영 {partial}{unit}")
    if none:
        parts.append(f"수집 기준 일치 피처 없음 {none}{unit}")
    if unknown:
        parts.append(f"행사 영향 미확인 {unknown}{unit}")
    return " · ".join(parts)


main = shell()

KST = ZoneInfo("Asia/Seoul")
# [C1] 모델 반환 혼잡 단계의 표시 색상 (판정은 predictor에서 수행)
MODEL_LEVEL_COLORS = {
    "여유": "#22c55e",
    "보통": "#facc15",
    "약간 붐빔": "#fb923c",
    "붐빔": "#ef4444",
}
STATION_INFO = Path(__file__).resolve().parent.parent / "data" / "station_info.csv"  # scripts/build_station_info.py


@st.cache_data
def _station_table() -> pd.DataFrame:
    if not STATION_INFO.exists():
        return pd.DataFrame(columns=["name", "lines", "transfer", "region", "lat", "lon"])
    return pd.read_csv(STATION_INFO, encoding="utf-8-sig").fillna({"region": ""})


def station_basic(name: str, lat: float, lon: float) -> dict:
    """역사 기본 정보 (station_info.csv: stations.json 호선 + 통계청 경계 소재지). 같은 이름이 여러 곳이면 가까운 역"""
    t = _station_table()
    t = t[t["name"] == name]
    if t.empty:
        return {"lines": [], "transfer": None, "region": ""}
    r = t.loc[((t["lat"] - lat) ** 2 + ((t["lon"] - lon) * math.cos(math.radians(lat))) ** 2).idxmin()]
    return {"lines": r["lines"].split("|"), "transfer": bool(r["transfer"]), "region": r["region"]}


def station_now(name: str) -> dict:
    """현재 혼잡 단계 · 예상 이용객 수. 실제 데이터 함수(services.data.get_station_now)가 연동되기 전에는 '--'
       → 예시(더미) 데이터나 임의 값으로 채우지 않는다"""
    fn = getattr(data_service, "get_station_now", None)
    res = fn(name) if callable(fn) else None
    return res or {"level": None, "color": None, "count": None}


def station_card_html(name: str, basic: dict, now: dict) -> str:
    """지하철역 정보 카드 내용 (오른쪽 박스 · 지도 팝업 클릭 창 공통)"""
    badges = "".join(line_badge(l) for l in basic["lines"]) or '<span class="sti-none">--</span>'
    transfer = {True: '<span class="sti-tag on">환승역</span>',
                False: '<span class="sti-tag">환승 없음</span>'}.get(basic["transfer"], "--")
    level = f'<b style="color:{now["color"]}">{now["level"]}</b>' if now["level"] else "<b>--</b>"
    count = f'<b>{now["count"]:,}</b><i>명</i>' if now["count"] is not None else "<b>--</b>"
    return f'''<div class="sti">
  <div class="sti-name">{name}<span class="sti-badges">{badges}</span></div>
  <div class="sti-meta"><span>{basic["region"] or "--"}</span><span class="sti-sep"></span>{transfer}</div>
  <div class="sti-cards">
    <div class="sti-card"><span>현재 혼잡 단계</span>{level}</div>
    <div class="sti-card"><span>예상 이용객 수</span>{count}</div>
  </div>
</div>'''


def line_badge(line: str) -> str:
    color = subway_map.LINE_COLORS.get(line, "#7a8580")
    return f'<span class="sti-badge" style="background:{color}">{line}</span>'


@contextmanager
def box(key: str, title: str):
    """영역 박스: 고유 key + 영역 이름. with 블록 안에 실제 컴포넌트를 넣으면 된다."""
    with st.container(key=key):
        st.markdown(f'<div class="fa-box-title">{title}</div>', unsafe_allow_html=True)
        yield


def html(s: str):
    st.markdown(s, unsafe_allow_html=True)


# ---------- 선택 역 상태 (지도 ↔ 지하철역 정보 양방향 공통) ----------
#   sel_station : 선택 역 이름 (위젯이 아닌 키 → 챗봇을 열어 드롭다운이 사라져도 유지)
#   sel_pt      : 선택 역사의 실제 좌표 (stations.json 1곳. 이름이 같은 다른 역과 합치지 않음)
#   map_view    : "all"(서울 전체) | "station"(선택 역 중심)  ·  map_nonce: 바뀔 때만 지도를 새로 그림
#   → 이벤트는 콜백에서 한 번만 처리하고 상태만 바꾼다 (콜백 뒤 rerun 1회, 무한 반복 없음)
ss = st.session_state
stations = sorted(set(get_stations()) | set(subway_map.load_stations()["station"]))  # 지도에서 고를 수 있는 모든 역
ss.setdefault("sel_station", "종합운동장" if "종합운동장" in stations else stations[0])
if ss.sel_station not in stations:
    ss.sel_station = stations[0]
ss.station = ss.sel_station  # 드롭다운(key="station") 값 복원
ss.setdefault("sel_pt", None)
ss.setdefault("map_view", "all")
ss.setdefault("map_nonce", 0)


def _redraw_map(view: str):
    ss.map_view = view
    ss.map_nonce += 1


def on_station_change():
    """오른쪽 드롭다운에서 역 선택 → 그 역 중심으로 지도 이동"""
    ss.sel_station = ss.station
    ss.sel_pt = None  # 아래에서 그 역의 실제 역사 좌표로 다시 찾음
    ss.map_sel_id = ss.sel_pt_line = None
    _redraw_map("station")


def on_linemap():
    """노선도에서 역 클릭(select) / 선택 역 팝업 클릭(info) → 오른쪽 지하철역 정보·차트·추천 시간·챗봇 대상 변경
    노선도가 이미 그 역으로 이동했으므로 시점(map_nonce)은 바꾸지 않는다"""
    ev = ss.get("home_linemap") or {}
    name = linemap.to_floai(ev.get("name"), stations)
    if name is None:  # FlōAI 데이터에 없는 역 (예: 도라산·운정중앙) → 선택을 바꾸지 않음
        ss.linemap_notice = f"{ev.get('name', '')}역은 아직 FlōAI 데이터에 없는 역입니다"
        _redraw_map("station")  # 노선도를 지금 선택된 역으로 되돌림
        return
    ss.map_sel_id, ss.map_sel_name = ev.get("id"), name
    ss.map_view = "station"  # 챗봇을 열었다 닫아 노선도를 다시 그려도 이 역 중심으로 표시
    if name != ss.sel_station or ss.get("sel_pt_line") != (ev.get("lines") or [None])[0]:
        ss.sel_station = ss.station = name
        ss.sel_pt = subway_map.station_coord(name, ev.get("lines"))  # 누른 역사(호선) 좌표 1곳
        ss.sel_pt_name = name
        ss.sel_pt_line = (ev.get("lines") or [None])[0]
    if ev.get("type") == "info":
        ss.station_dialog = True


# [C1] 홈 화면 조회 날짜 선택
# 공통 날짜 상태와 위젯 키를 분리하여 페이지 이동 후에도 날짜 유지
def on_home_date_change():
    ss.target_date = ss.home_target_date


ss.home_target_date = ss.target_date
with main:
    date_col, _ = st.columns([1, 3])
    with date_col:
        st.date_input(
            "조회 날짜",
            key="home_target_date",
            format="YYYY-MM-DD",
            on_change=on_home_date_change
        )


station, target_date = ss.sel_station, ss.target_date
info = get_station_info(station)
if ss.sel_pt is None or ss.get("sel_pt_name") != station:
    pt = subway_map.station_coord(station, info["lines"], (info["lat"], info["lon"]))
    ss.sel_pt = pt or (info["lat"], info["lon"])
ss.sel_pt_name = station
sel_lat, sel_lon = ss.sel_pt
basic = station_basic(station, sel_lat, sel_lon)  # 호선·환승·소재지: 선택 역사 좌표 기준
# [C1] 실제 평균 및 행사 피처 기반 ML 예측 연결
now_hour = datetime.now(KST).hour
is_today = target_date == datetime.now(KST).date()
weather = get_weather(station)
event = None  # 단일 행사 기반 귀가 추천은 아직 미구현
# [C1] Start collection without waiting; refresh predictions on completion.
initial_event_state, _, _ = data_service.poll_live_station_events(station, target_date)
# [C1] Avoid presenting another line's model result for an ambiguous map node.
selected_map_id = (ss.map_sel_id if ss.get("map_sel_name") == station and ss.get("map_sel_id")
                   else linemap.to_map_id(station, basic["lines"]))
prediction_status = "ready"
if selected_map_id in EXCLUDED_MAP_IDS or not is_supported_station(station):
    prediction_status = "unsupported"
    df = pd.DataFrame(columns=["hour", "normal", "predicted"])
else:
    try:
        with st.spinner("실제 혼잡도 예측 데이터를 불러오는 중..."):
            df = get_real_prediction(station, target_date)
    except Exception:
        prediction_status = "error"
        df = pd.DataFrame(columns=["hour", "normal", "predicted"])

if df.empty and prediction_status == "ready":
    prediction_status = "empty"

s = summarize(df, None) if not df.empty else {
    "peak_hour": None, "ratio": None, "arrive_hour": None, "return_hour": None
}
# 기존 summarize의 임의 추천 시각 fallback은 실제 추천으로 사용하지 않는다.
if not df.empty:
    candidates = df[(df["hour"] >= 6) & (df["hour"] < s["peak_hour"])
                    & df["level"].isin(["여유", "보통"])]
    s["arrive_hour"] = int(candidates["hour"].max()) if not candidates.empty else None

now = {"level": None, "color": None, "count": None}
row = df.loc[df["hour"] == now_hour]
if is_today and not row.empty and "level" in row.columns:
    value = float(row.iloc[0]["predicted"])
    level = row.iloc[0]["level"]
    if math.isfinite(value) and value >= 0 and level in MODEL_LEVEL_COLORS:
        now = {"level": level, "color": MODEL_LEVEL_COLORS[level], "count": int(value)}


@st.dialog("지하철역 정보")
def station_dialog():
    """지도에서 선택 역 팝업을 누르면 열리는 창 (오른쪽 지하철역 정보와 같은 내용 + 주변 행사)"""
    html(station_card_html(station, basic, now))
    status, items, sources = data_service.poll_live_station_events(station, target_date)
    html(live_event_html(status, items, sources))
    if status == "loading":
        st.caption("수집 완료 후 홈의 행사 카드에서 확인할 수 있습니다.")


ctx = {"station": station, "date": target_date, "event": event, "df": df, "summary": s,
       "prediction_status": prediction_status, "events_ready": False}


def render_map():
    with box("area_map", "지하철 노선도 영역"):
        st.button("전체 노선 보기", key="map_show_all", icon=":material/zoom_out_map:",
                  on_click=_redraw_map, args=("all",))
        if ss.get("map_sel_name") == station and ss.get("map_sel_id"):
            map_id = ss.map_sel_id  # 노선도에서 직접 누른 역사 (예: 신촌 2호선 / 경의선 구분)
        else:
            map_id = linemap.to_map_id(station, basic["lines"])
        # [C2] 전체 지하철역 혼잡도 반영---
        # [C1] 선택 날짜의 현재 시각과 같은 시간대, 전체 지원 역사 기준 예측.
        # 날짜·시간 및 행사 피처 기반 예측 캐시를 재사용한다.
        with st.spinner("전체 노선 혼잡도 예측 중..."):
            map_results, failures = get_map_prediction(target_date, now_hour)
        map_levels = {
            key: value["level"]
            for key, value in map_results.items()
        }
        if 1 <= now_hour <= 4:
            st.caption("01~04시 미수집 시간대 · 혼잡도 색상 미표시")
        else:
            total = len(linemap.map_stations())
            st.caption(f"{target_date:%m/%d} {now_hour:02d}시 기준 예측 · "
                       f"{len(map_levels)}/{total}개 지도 역사 표시")
            st.caption(prediction_event_summary(
                (v.get("event_status") for v in map_results.values()), "개 역"))
            if failures:
                st.caption(f"예측 실패 또는 무효 결과 {failures}개 제외")

        # 노선도에 혼잡도 데이터 전달
        linemap.render(
            selected=map_id,
            view=ss.map_view,
            nonce=ss.map_nonce,
            key="home_linemap",
            on_change=on_linemap,
            levels=map_levels
        )
        # [C2] 전체 지하철역 혼잡도 반영---

        if ss.get("linemap_notice"):
            st.toast(ss.pop("linemap_notice"), icon=":material/info:")

def render_station():
    with st.container(key="area_station"):
        h1, h2 = st.columns([1, 1.25], vertical_alignment="center", gap="small")
        h1.markdown('<div class="fa-box-title">지하철역 정보</div>', unsafe_allow_html=True)
        h2.selectbox("역 선택", stations, key="station", label_visibility="collapsed",
                     on_change=on_station_change)
        html(station_card_html(station, basic, now))
        if selected_map_id in EXCLUDED_MAP_IDS:
            st.caption("호선별 모델 미지원 또는 환승역 통합 기준 미확정")
        elif prediction_status == "unsupported":
            st.caption("현재 예측 지원 대상이 아닌 역사입니다.")
        elif not is_today:
            st.caption("현재 시간대 카드는 당일 조회에서만 표시됩니다.")
        elif now["count"] is None:
            st.caption("현재 시간대 예측 데이터 없음")
        else:
            st.caption("현재 시간대 모델 예측 · 실측 혼잡도 아님")

def render_weather():
    with box("area_weather", "서울 현재 날씨"):
        html(f'<div class="v-row"><span class="v-ic">{weather["icon"]}</span>'
             f'<span class="v-big">{weather["temp"]}°C</span><span class="v-sub">{weather["desc"]}</span></div>')

# [C1] Preserve successful events and disclose incomplete or stale sources.
def live_event_html(event_status, live_events, event_source_statuses):
    if event_status == "loading":
        return '<div class="v-event muted">행사 데이터 수집 중 · 다른 기능은 이용할 수 있습니다.</div>'
    if event_status == "error":
        return '<div class="v-event muted">행사 데이터를 불러오지 못했습니다.</div>'

    source_names = {
        "culture": "서울시 문화행사",
        "stadium": "서울시 체육시설",
        "olympic": "올림픽공원",
        "sisul": "서울시설공단",
    }
    failed = []
    stale = []
    unknown = []
    for source, name in source_names.items():
        status = event_source_statuses.get(source, {})
        if status.get("status") == "failed":
            failed.append(name)
        elif status.get("status") not in {"ok", "empty"}:
            unknown.append(name)
        if status.get("raw_cache_stale"):
            stale.append(name)

    items = []
    if failed:
        items.append('<div class="v-sub" style="color:#b45309">일부 출처 수집 실패: '
                     + escape(", ".join(failed)) + '</div>')
    if unknown:
        items.append('<div class="v-sub" style="color:#b45309">수집 상태 미확인: '
                     + escape(", ".join(unknown)) + '</div>')
    if stale:
        items.append('<div class="v-sub" style="color:#b45309">이전 수집 데이터 사용: '
                     + escape(", ".join(stale)) + '</div>')
    if not live_events:
        message = ("확보된 데이터에서 행사가 확인되지 않았습니다."
                   if failed or unknown or stale else
                   "수집 데이터에서 선택 날짜·역에 표시할 행사가 확인되지 않았습니다.")
        items.append(f'<div class="v-event muted">{message}</div>')
        return "".join(items)
    for item in live_events:
        if item.get("display_time"):
            items.append(f'<div class="v-event"><b>{escape(item["title"])}</b>'
                         f'<div class="v-sub">{escape(item["display_time"])} · {escape(item["venue"])}</div></div>')
            continue
        start = escape(item["start"][11:16])
        end = escape(item["end"][11:16])
        if item["start"][:10] != item["end"][:10]:
            end = "익일 " + end
        if item["end_time_estimated"]:
            end += " (추정 포함)"
        items.append(f'<div class="v-event"><b>{escape(item["title"])}</b>'
                     f'<div class="v-sub">{start} ~ {end} · {escape(item["venue"])}</div></div>')
    return "".join(items)


@st.fragment(run_every=2)
def render_event(selected_station, selected_date):
    # [C1] Prevent the fixed 84px card from clipping status messages or multiple events.
    html('<style>.st-key-area_event { height: auto !important; min-height: 84px !important; }</style>')
    with box("area_event", "주변 행사 정보"):
        status, items, sources = data_service.poll_live_station_events(selected_station, selected_date)
        html(live_event_html(status, items, sources))
        if initial_event_state == "loading" and status != "loading":
            st.rerun(scope="app")


def render_chart():
    with box("area_chart", "시간대별 혼잡도 예측"):
        if prediction_status == "unsupported":
            st.info("해당 역은 현재 예측 지원 대상이 아닙니다.")
        elif prediction_status == "error":
            st.warning("예측 데이터를 불러오지 못했습니다.")

        fig = congestion_bar(df, now_hour if is_today else None)
        fig.update_layout(height=280, margin=dict(l=4, r=4, t=40, b=20))
        st.plotly_chart(fig, height=280, config={"displayModeBar": False}, key="home_chart")

        # [C2] : 혼잡도 예측 안내 문구 하단 배치
        # [C2] : 안내 문구 상단 여백 및 줄 간격 개선
        if prediction_status == "ready":
            st.markdown(
                f"""
                <div style="
                    font-size:13px;
                    color:#808080;
                    line-height:1.4;
                    margin-top:-12px;
                    margin-bottom:0;
                    padding:0;
                ">
                    승하차 합산 · 01~04시 미수집
                    (00시: 24시 이후, 05시: 06시 이전)
                    <br>
                    {prediction_event_summary(df.get("event_status", []))}
                </div>
                """,
                unsafe_allow_html=True
            )
        # [C2] : 안내 문구 상단 여백 및 줄 간격 개선
        # [C2] : 혼잡도 예측 안내 문구 하단 배치


def render_arrive():
    with box("area_arrive", "추천 도착 시간"):
        if s["arrive_hour"] is None:
            html('<div class="v-big">-</div><div class="v-sub">추천 가능한 시간 없음</div>')
        else:
            html(f'<div class="v-big">{s["arrive_hour"]}시</div>'
                 '<div class="v-sub">피크 이전 여유·보통 시간대</div>')


def render_return():
    with box("area_return", "추천 귀가 시간"):
        html('<div class="v-big">-</div><div class="v-sub">귀가 시간 추천 기능 준비 중</div>')


def render_guide():
    with box("area_guide", "FlōAI AI 안내 영역"):
        if df.empty:
            msg = "현재 선택 역사에 표시할 예측 데이터가 없습니다."
        else:
            msg = (f'{target_date} {escape(station)}역의 모델 예측에서 가장 이용객이 많은 시간은 '
                   f'<b>{s["peak_hour"]}시</b>입니다. '
                   + escape(prediction_event_summary(df.get("event_status", []))) + ".")
        html(f'<div class="v-guide">{msg}</div>')


def render_tip():
    with box("area_tip", "오늘의 한마디"):
        if now["level"] is None:
            html('<div class="v-guide">현재 시간대 예측 데이터 없음</div>')
        else:
            html(f'<div class="v-guide">현재 시간대 모델 예측</div>'
                 f'<div class="v-sub">{now_hour}시 · <span style="color:{now["color"]};font-weight:700">'
                 f'{now["level"]}</span></div>')


def render_levels():
    with box("area_levels", "혼잡 단계 안내"):
        dots = "".join(f'<span><i style="background:{c}"></i>{n}</span>' for n, c in CONGESTION_COLORS.items())
        html(f'<div class="v-levels">{dots}</div>')


def render_info_top():
    c1, c2 = st.columns(2, gap="small")
    with c1:
        render_station()
    with c2:
        render_weather()


def render_times():
    c3, c4 = st.columns(2, gap="small")
    with c3:
        render_arrive()
    with c4:
        render_return()


# 챗봇이 열린 화면에만 적용한다. 일반 대시보드의 CSS는 유지한다.
CHAT_DASH_STYLE = """
<style>
.st-key-dash_chat [data-testid="stVerticalBlock"],
.st-key-dash_chat [data-testid="stHorizontalBlock"] { gap: 12px; }
.st-key-dash_chat .st-key-area_station,
.st-key-dash_chat .st-key-area_weather { height: auto !important; min-height: 196px; }
.st-key-dash_chat .st-key-area_event,
.st-key-dash_chat .st-key-area_arrive,
.st-key-dash_chat .st-key-area_return,
.st-key-dash_chat .st-key-area_guide,
.st-key-dash_chat .st-key-area_tip,
.st-key-dash_chat .st-key-area_levels { height: auto !important; }
.st-key-dash_chat .st-key-area_map { height: 420px !important; }
.st-key-dash_chat .st-key-area_map iframe { height: 370px !important; }
.st-key-dash_chat .st-key-area_chart { height: auto !important; min-height: 380px !important; }
.st-key-dash_chat .st-key-area_levels { flex-wrap: wrap; gap: 12px !important; }
</style>
"""

with main:
    chat_open = st.session_state.chat_open
    if ss.pop("station_dialog", False):
        station_dialog()
    body, chat = st.columns([0.6, 0.4], gap="medium") if chat_open else (st.container(), None)

    if chat_open:
        with body, st.container(key="dash_chat"):
            html(CHAT_DASH_STYLE)
            render_info_top()
            render_event(station, target_date)
            render_map()
            render_chart()
            render_times()
            render_guide()
            render_tip()
            render_levels()
    else:
        with body, st.container(key="dash"):
            map_col, info_col = st.columns([1, 1.6], gap="small")
            with map_col:
                render_map()
            with info_col:
                render_info_top()
                render_event(station, target_date)
                render_chart()
                render_times()
            g1, g2 = st.columns([3, 1], gap="small")
            with g1:
                render_guide()
            with g2:
                render_tip()
            render_levels()

    if chat_open:
        with chat:
            if df.empty:
                st.info("선택 역사 예측 데이터가 없어 AI 분석을 제공할 수 없습니다.")
                if st.button("챗봇 닫기", key="home_chat_no_data_close"):
                    ss.chat_open = False
                    st.rerun()
            else:
                st.caption(prediction_event_summary(df.get("event_status", [])))
                st.caption("챗봇은 별도 행사 조회 결과를 사용할 수 있습니다.")
                chat_panel.render(ctx, station_info=basic)
