"""
홈 = 실시간 지도 화면 (상단 '홈' / 왼쪽 '실시간 지도' 공통). AI 챗봇 패널도 여기서 열림

- 박스마다 고유 key(area_*)가 있다. 박스 크기·간격·디자인은 assets/style.css 에서 관리
- 화면에 나오는 값은 services/data.py 함수 결과 (현재는 예시 데이터 → A1·A2·A3 가 실제로 교체)
- 이전 예시 화면은 legacy/home_dashboard_v1.py 에 보관 (실행되지 않음)
"""
import math
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import services.data as data_service
from components import subway_map
from components import linemap  # 홈 노선도 (SVG). 지리 지도(subway_map)는 행사 안내 화면용으로 유지  # [C2] 지하철 노선도 → area_map

# [C2]: 새로운 혼잡 단계별 색상 매핑 불러오기 및 기존 혼잡도 계산 함수 제거
from components.charts import congestion_bar, CONGESTION_COLORS
from services.data import (get_station_info, get_stations, get_today_event, get_weather,
                           load_ridership, summarize)
# [C2]: 새로운 혼잡 단계별 색상 매핑 불러오기 및 기존 혼잡도 계산 함수 제거

from utils import chat_panel
from utils.ui import shell

main = shell()

# 챗봇 열렸을 때 왼쪽 대시보드 영역 배치 (박스 + 영역 이름만)
WIREFRAME = """
<div class="fa-wf">
  <div class="fa-wf-box wf-station">지하철역 정보</div>
  <div class="fa-wf-box wf-weather">날씨 정보</div>
  <div class="fa-wf-box wf-event">행사 정보</div>
  <div class="fa-wf-box wf-map">지하철 노선도 영역</div>
  <div class="fa-wf-box wf-chart">시간대별 혼잡도 예측</div>
  <div class="fa-wf-box wf-arrive">추천 도착 시간</div>
  <div class="fa-wf-box wf-return">추천 귀가 시간</div>
  <div class="fa-wf-box wf-guide">FlōAI 안내 영역</div>
</div>
"""

KST = ZoneInfo("Asia/Seoul")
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


station, target_date = ss.sel_station, ss.target_date
info = get_station_info(station)
if ss.sel_pt is None or ss.get("sel_pt_name") != station:
    pt = subway_map.station_coord(station, info["lines"], (info["lat"], info["lon"]))
    ss.sel_pt = pt or (info["lat"], info["lon"])
ss.sel_pt_name = station
sel_lat, sel_lon = ss.sel_pt
basic = station_basic(station, sel_lat, sel_lon)  # 호선·환승·소재지: 선택 역사 좌표 기준
now = station_now(station)
event = get_today_event(station, target_date)
df = load_ridership(station, target_date, event["start_hour"] if event else None)
s = summarize(df, event)
weather = get_weather(station)
now_hour = datetime.now(KST).hour
is_today = target_date == datetime.now(KST).date()

# [C2]: 현재 시간대의 ML 혼잡 단계 및 색상 적용
now_level = "데이터 없음"

if "level" in df.columns:
    now_row = df.loc[df["hour"] == now_hour, "level"]

    if not now_row.empty:
        level = now_row.iloc[0]

        if pd.notna(level) and level in CONGESTION_COLORS:
            now_level = level

now_color = CONGESTION_COLORS[now_level]
# [C2]: 현재 시간대의 ML 혼잡 단계 및 색상 적용


@st.dialog("지하철역 정보")
def station_dialog():
    """지도에서 선택 역 팝업을 누르면 열리는 창 (오른쪽 지하철역 정보와 같은 내용 + 주변 행사)"""
    html(station_card_html(station, basic, now))
    ev = (f'<b>{event["start"]}</b> {event["title"]} · {event["venue"]}' if event
          else "오늘 이 역 주변 예정된 행사가 없습니다")
    html(f'<div class="sti-dlg-ev"><span>주변 행사</span>{ev}</div>')


ctx = {"station": station, "date": target_date, "event": event, "df": df, "summary": s}

with main:
    chat_open = st.session_state.chat_open
    if ss.pop("station_dialog", False):
        station_dialog()
    body, chat = st.columns([0.6, 0.4], gap="medium") if chat_open else (st.container(), None)

    if chat_open:
        with body:
            html(WIREFRAME)
    else:
        with body, st.container(key="dash"):  # dash: 메인 대시보드 범위 (간격 CSS 적용 범위)
            map_col, info_col = st.columns([1, 1.6], gap="small")

            # ---------- 노선도: 오른쪽에서 고른 역 중심으로 이동 / '전체 노선 보기'로 서울 전체 화면 ----------
            with map_col:
                with box("area_map", "지하철 노선도 영역"):
                    st.button("전체 노선 보기", key="map_show_all", icon=":material/zoom_out_map:",
                              on_click=_redraw_map, args=("all",))
                    if ss.get("map_sel_name") == station and ss.get("map_sel_id"):
                        map_id = ss.map_sel_id  # 노선도에서 직접 누른 역사 (예: 신촌 2호선 / 경의선 구분)
                    else:
                        map_id = linemap.to_map_id(station, basic["lines"])

                    # [C2] 전체 지하철역 혼잡도 반영---
                    map_levels = {}

                    # 데이터 조회가 가능한 역 목록
                    available_stations = set(get_stations())

                    # 노선도에 등록된 전체 역 반복
                    for map_station in linemap.map_stations():

                        # 노선도 역 이름을 데이터용 역 이름으로 변환
                        name = linemap.to_floai(
                            map_station["name"],
                            available_stations
                        )

                        # 데이터에 없는 역 제외
                        if name is None:
                            continue

                        # 해당 역의 행사 정보 조회
                        station_event = get_today_event(name, target_date)

                        # 해당 역의 시간대별 예측 데이터 조회
                        station_df = load_ridership(
                            name,
                            target_date,
                            station_event["start_hour"] if station_event else None
                        )

                        # [C2]: 역별 ML 예측 데이터의 level 컬럼 기반 노선도 혼잡도 적용
                        # 혼잡 단계 컬럼이 없는 역 제외
                        if "level" not in station_df.columns:
                            continue

                        # 현재 시간대의 혼잡 단계 추출
                        row = station_df.loc[
                            station_df["hour"] == now_hour,
                            "level"
                        ]

                        # 해당 시간대 데이터가 없으면 제외
                        if row.empty:
                            continue

                        level = row.iloc[0]

                        # 유효하지 않은 혼잡 단계 처리
                        if pd.isna(level) or level not in CONGESTION_COLORS:
                            level = "데이터 없음"

                        # 역 고유 ID별 혼잡도 저장
                        map_levels[map_station["id"]] = level
                        # [C2]: 역별 ML 예측 데이터의 level 컬럼 기반 노선도 혼잡도 적용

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

            with info_col:
                c1, c2 = st.columns(2, gap="small")
                with c1:
                    with st.container(key="area_station"):
                        h1, h2 = st.columns([1, 1.25], vertical_alignment="center", gap="small")
                        h1.markdown('<div class="fa-box-title">지하철역 정보</div>', unsafe_allow_html=True)
                        h2.selectbox("역 선택", stations, key="station", label_visibility="collapsed",
                                     on_change=on_station_change)
                        html(station_card_html(station, basic, now))
                with c2:
                    with box("area_weather", "날씨 정보"):
                        html(f'<div class="v-row"><span class="v-ic">{weather["icon"]}</span>'
                             f'<span class="v-big">{weather["temp"]}°C</span><span class="v-sub">{weather["desc"]}</span></div>')
                with box("area_event", "주변 행사 정보"):
                    if event:
                        html(f'<div class="v-event"><b>{event["start"]}</b> {event["title"]}'
                             f'<span>· {event["venue"]}</span></div>')
                    else:
                        html('<div class="v-event muted">오늘 이 역 주변 예정된 행사가 없습니다</div>')
                with box("area_chart", "시간대별 혼잡도 예측"):
                    fig = congestion_bar(df, now_hour if is_today else None)
                    fig.update_layout(height=None, margin=dict(l=4, r=4, t=40, b=4))
                    st.plotly_chart(fig, height="stretch", config={"displayModeBar": False}, key="home_chart")
                c3, c4 = st.columns(2, gap="small")
                with c3:
                    with box("area_arrive", "추천 도착 시간"):
                        html(f'<div class="v-big">{s["arrive_hour"]}시 이전</div>'
                             f'<div class="v-sub">혼잡 시작 전에 여유롭게 이동하세요</div>')
                with c4:
                    with box("area_return", "추천 귀가 시간"):
                        if s["return_hour"]:
                            html(f'<div class="v-big">{s["return_hour"]}시 이후</div>'
                                 f'<div class="v-sub">행사 종료 직후 승차 인파를 피하세요</div>')
                        else:
                            html('<div class="v-big">-</div><div class="v-sub">행사 영향 없음</div>')

            # ---------- 2행: FlōAI AI 안내 | 오늘의 한마디 ----------
            g1, g2 = st.columns([3, 1], gap="small")
            with g1:
                with box("area_guide", "FlōAI AI 안내 영역"):
                    if event:
                        msg = (f'오늘 {event["start"]} {event["title"]}로 {s["peak_hour"]}시 전후 {station}역 하차 인원이 '
                               f'평소보다 <b>약 {s["ratio"]:.1f}배</b> 많을 것으로 예상돼요. '
                               f'<span class="g">{s["arrive_hour"]}시 이전 도착</span>을 추천해요.')
                    else:
                        msg = (f'오늘 {station}역은 평소와 비슷한 수준이에요. '
                               f'가장 붐비는 시간은 <b>{s["peak_hour"]}시</b>예요.')
                    html(f'<div class="v-guide">{msg}</div>')
            with g2:
                with box("area_tip", "오늘의 한마디"):
                    tip = "행사로 저녁 시간대 혼잡이 예상돼요!" if event else "오늘은 평소처럼 이용하셔도 좋아요!"
                    html(f'<div class="v-guide">💡 {tip}</div>'
                         f'<div class="v-sub">지금 {now_hour}시 · <span style="color:{now_color};font-weight:700">'
                         f'{now_level}</span></div>')

            # ---------- 3행: 혼잡 단계 안내 ----------
            # [C2]: 새로운 혼잡 단계 명칭 및 색상 기반 안내 범례 적용
            with box("area_levels", "혼잡 단계 안내"):
                dots = "".join(
                    f'<span><i style="background:{c}"></i>{n}</span>'
                    for n, c in CONGESTION_COLORS.items()
                )
                html(f'<div class="v-levels">{dots}</div>')
            # [C2]: 새로운 혼잡 단계 명칭 및 색상 기반 안내 범례 적용

    if chat_open:
        with chat:
            chat_panel.render(ctx)
