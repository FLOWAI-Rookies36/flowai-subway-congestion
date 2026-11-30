# [보관용] Pydeck 버전 (Streamlit 내 렌더링 문제로 보류)
"""
[Part 3] 지하철 노선도 (홈 = 실시간 지도 화면)  —  Pydeck (deck.gl, Streamlit 내장)

- 데이터: data/subway_lines.csv  (scripts/build_subway_lines.py 로 생성, 서울시 역사마스터 정보 가공)
- 배경: CARTO 무료 지도 (OpenStreetMap 기반, 키 필요 없음)
  인터넷이 없으면 배경만 빠지고 노선·역·이름표는 그대로 보인다
- 역 이름: 마우스를 올리면 말풍선, 클릭하면 지도 위에 이름표
- 공식 노선도 이미지는 사용하지 않음(저작권)

※ C2: 혼잡도 색은 render(levels=...) 로 넘기면 역 점 색이 바뀐다.
   levels 예시: {"종합운동장": "혼잡", "잠실": "매우 혼잡"}  (키는 subway_lines.csv 의 name 컬럼)
   역 선택 드롭다운 등에서 render(highlight="종합운동장") 을 넘기면 그 역으로 이동 + 강조
   클릭한 역 이름은 st.session_state["map_selected"] 에 저장된다
"""
from pathlib import Path

import pandas as pd
import pydeck as pdk
import streamlit as st

DATA = Path(__file__).resolve().parent.parent / "data" / "subway_lines.csv"

BASEMAP = "light"  # 밝은 지도: "light" / 어두운 지도: "dark" / 도로 강조: "road"
DEFAULT_VIEW = dict(latitude=37.535, longitude=127.0, zoom=10.6)

LINE_COLORS = {
    "1호선": "#0052A4", "2호선": "#00A84D", "3호선": "#EF7C1C", "4호선": "#00A5DE", "5호선": "#996CAC",
    "6호선": "#CD7C2F", "7호선": "#747F00", "8호선": "#E6186C", "9호선": "#BDB092",
}
LEVEL_COLORS = {"여유": "#22c55e", "보통": "#facc15", "혼잡": "#fb923c", "매우 혼잡": "#ef4444"}
BRAND = "#27ae6a"


def _rgb(hex_color: str, alpha: int = 255) -> list[int]:
    h = hex_color.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)] + [alpha]


@st.cache_data
def load_lines() -> pd.DataFrame:
    return pd.read_csv(DATA)


@st.cache_data
def _paths() -> pd.DataFrame:
    """(호선, 구간)별 좌표 목록 → PathLayer 데이터"""
    df = load_lines()
    rows = []
    for (line, seg), g in df.groupby(["line", "segment"], sort=False):
        g = g.sort_values("seq")
        rows.append({"line": line, "segment": seg, "path": g[["lon", "lat"]].values.tolist(),
                     "color": _rgb(LINE_COLORS.get(line, "#999999"))})
    return pd.DataFrame(rows)


@st.cache_data
def _stations() -> pd.DataFrame:
    df = load_lines()
    st_df = df.groupby("name", as_index=False).agg(
        lat=("lat", "mean"), lon=("lon", "mean"), transfer=("transfer", "max"),
        lines=("line", lambda s: ", ".join(sorted(set(s)))))
    return st_df


def subway_deck(levels: dict | None = None, selected: str | None = None, focus: bool = False) -> pdk.Deck:
    levels = levels or {}
    stations = _stations().copy()
    stations["fill"] = stations["name"].map(lambda n: _rgb(LEVEL_COLORS[levels[n]]) if n in levels else [255, 255, 255, 255])
    stations["radius"] = stations["transfer"].map(lambda t: 6 if t else 4)
    stations["level"] = stations["name"].map(lambda n: levels.get(n, "-"))

    layers = [
        pdk.Layer("PathLayer", _paths(), id="lines", get_path="path", get_color="color",
                  width_units="pixels", get_width=4, cap_rounded=True, joint_rounded=True),
        pdk.Layer("ScatterplotLayer", stations, id="stations", pickable=True, auto_highlight=True,
                  highlight_color=_rgb(BRAND, 160), get_position=["lon", "lat"], get_fill_color="fill",
                  get_radius="radius", radius_units="pixels", stroked=True, get_line_color=[31, 42, 55],
                  line_width_units="pixels", get_line_width=1.5),
    ]

    view = dict(DEFAULT_VIEW)
    if selected and selected in set(stations["name"]):
        sel = stations[stations["name"] == selected].copy()
        sel["label"] = sel["name"] + "역"
        layers += [
            # 퍼지는 원 (강조)
            pdk.Layer("ScatterplotLayer", sel, id="sel_glow", get_position=["lon", "lat"], radius_units="pixels",
                      get_radius=22, get_fill_color=_rgb(BRAND, 50), stroked=False),
            pdk.Layer("ScatterplotLayer", sel, id="sel_dot", get_position=["lon", "lat"], radius_units="pixels",
                      get_radius=9, get_fill_color=_rgb(BRAND), stroked=True, get_line_color=[255, 255, 255],
                      line_width_units="pixels", get_line_width=2),
            # 알약 모양 이름표
            pdk.Layer("TextLayer", sel, id="sel_label", get_position=["lon", "lat"], get_text="label",
                      character_set="auto", font_family="Pretendard, 'Malgun Gothic', sans-serif",
                      font_weight=700, get_size=14, get_color=[255, 255, 255],
                      get_pixel_offset=[0, 26], background=True, get_background_color=_rgb(BRAND),
                      background_padding=[10, 5, 10, 5]),
        ]
        if focus:
            r = sel.iloc[0]
            view = dict(latitude=float(r["lat"]), longitude=float(r["lon"]), zoom=13)

    return pdk.Deck(
        layers=layers,
        initial_view_state=pdk.ViewState(**view),
        map_provider="carto", map_style=BASEMAP,
        tooltip={"html": "<b>{name}</b><br/><span style='color:#6b7280'>{lines}</span><br/>혼잡도: {level}",
                 "style": {"backgroundColor": "#fff", "color": "#1f2a37", "fontSize": "13px",
                           "border": "1px solid #e2e8e5", "borderRadius": "8px", "padding": "8px 10px"}},
    )


def render(levels: dict | None = None, highlight: str | None = None):
    """
    박스(area_map) 높이에 맞춰 꽉 차게 표시
    - highlight 를 넘기면(예: 역 선택 드롭다운) 그 역으로 지도 이동 + 강조
    - 넘기지 않으면 사용자가 클릭한 역(st.session_state["map_selected"])에 이름표 표시
    """
    clicked = st.session_state.get("map_selected")
    selected, focus = (highlight, True) if highlight else (clicked, False)
    event = st.pydeck_chart(subway_deck(levels, selected, focus), key="subway_map", height="stretch",
                            on_select="rerun", selection_mode="single-object")
    try:
        objs = event.selection.objects.get("stations", [])
    except AttributeError:
        objs = []
    name = objs[0].get("name") if objs else None
    if name and name != clicked:
        st.session_state["map_selected"] = name
        st.rerun()
