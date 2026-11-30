# [보관용] Plotly 버전 노선도 (클릭 선택 미지원으로 Pydeck 버전으로 교체됨)
"""
[Part 3] 지하철 노선도 (홈 = 실시간 지도 화면)  —  Plotly

- 데이터: data/subway_lines.csv  (scripts/build_subway_lines.py 로 생성, 서울시 역사마스터 정보 가공)
- 무료 오픈 지도(CARTO / OpenStreetMap, 키 필요 없음) 위에 1~9호선 노선과 역을 겹쳐 그림
- 공식 노선도 이미지는 사용하지 않음(저작권). 지도 출처 표기는 지도 오른쪽 아래에 자동 표시
- (line, segment) 별로 seq 순서대로 이으면 노선이 된다

※ C2: 혼잡도 색은 subway_figure(levels=...) 로 넘기면 역 점 색이 바뀐다.
   levels 예시: {"종합운동장": "혼잡", "잠실": "매우 혼잡"}  (키는 subway_lines.csv 의 name 컬럼)
   선택 역 강조는 highlight="종합운동장"
"""
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

DATA = Path(__file__).resolve().parent.parent / "data" / "subway_lines.csv"

LINE_COLORS = {
    "1호선": "#0052A4", "2호선": "#00A84D", "3호선": "#EF7C1C", "4호선": "#00A5DE", "5호선": "#996CAC",
    "6호선": "#CD7C2F", "7호선": "#747F00", "8호선": "#E6186C", "9호선": "#BDB092",
}
LEVEL_COLORS = {"여유": "#22c55e", "보통": "#facc15", "혼잡": "#fb923c", "매우 혼잡": "#ef4444"}


@st.cache_data
def load_lines() -> pd.DataFrame:
    return pd.read_csv(DATA)


# 배경 지도 타일 (CARTO, OpenStreetMap 기반 · 키 필요 없음)
#  - 밝은 지도: light_all  /  어두운 지도: dark_all
#  - 인터넷이 없으면 타일만 빠지고, 흰 바탕(white-bg) 위에 노선·역은 그대로 보인다
BASEMAP_TILES = "light_all"
TILE_URL = "https://{s}.basemaps.cartocdn.com/%s/{z}/{x}/{y}.png"
TILE_ATTRIBUTION = "© OpenStreetMap contributors © CARTO"
DEFAULT_CENTER = {"lat": 37.535, "lon": 127.0}
DEFAULT_ZOOM = 10.6


def subway_figure(levels: dict | None = None, highlight: str | None = None, focus: bool = True) -> go.Figure:
    """highlight: 강조할 역 이름 / focus: True면 지도를 그 역으로 이동 (클릭 선택일 때는 False → 보던 위치 유지)"""
    df = load_lines()
    levels = levels or {}
    fig = go.Figure()

    # ① 노선: 호선·구간별로 순서대로 연결 (지도 위에 겹쳐 그리기)
    for (line, _seg), g in df.groupby(["line", "segment"], sort=False):
        g = g.sort_values("seq")
        fig.add_trace(go.Scattermap(lat=g["lat"], lon=g["lon"], mode="lines", name=line, hoverinfo="skip",
                                    line=dict(color=LINE_COLORS.get(line, "#999"), width=4), showlegend=False))

    # ② 역: 환승역은 크게. 혼잡도가 있으면 그 색, 없으면 흰색 (테두리 효과용으로 어두운 원을 아래에 한 번 더)
    st_df = df.groupby("name", as_index=False).agg(
        lat=("lat", "mean"), lon=("lon", "mean"), transfer=("transfer", "max"),
        lines=("line", lambda s: ", ".join(sorted(set(s)))))
    st_df["color"] = st_df["name"].map(lambda n: LEVEL_COLORS.get(levels.get(n), "#ffffff"))
    st_df["size"] = st_df["transfer"].map(lambda t: 10 if t else 6)
    st_df["level"] = st_df["name"].map(lambda n: levels.get(n, "-"))
    fig.add_trace(go.Scattermap(lat=st_df["lat"], lon=st_df["lon"], mode="markers", showlegend=False,
                                marker=dict(size=st_df["size"] + 3, color="#1f2a37"), hoverinfo="skip"))
    fig.add_trace(go.Scattermap(
        lat=st_df["lat"], lon=st_df["lon"], mode="markers", showlegend=False,
        marker=dict(size=st_df["size"], color=st_df["color"]),
        customdata=st_df[["name", "lines", "level"]],
        hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>혼잡도: %{customdata[2]}<extra></extra>",
    ))

    center, zoom = DEFAULT_CENTER, DEFAULT_ZOOM
    # ③ 선택 역 강조: 퍼지는 원 + 역 이름표, 지도 중심 이동
    if highlight and highlight in set(st_df["name"]):
        h = st_df[st_df["name"] == highlight].iloc[0]
        for size, color in [(46, "rgba(39,174,106,.18)"), (26, "rgba(39,174,106,.35)"), (14, "#27ae6a")]:
            fig.add_trace(go.Scattermap(lat=[h["lat"]], lon=[h["lon"]], mode="markers", hoverinfo="skip",
                                        marker=dict(size=size, color=color), showlegend=False))
        fig.add_trace(go.Scattermap(lat=[h["lat"]], lon=[h["lon"]], mode="text", text=[f"<b>{highlight}역</b>"],
                                    textposition="bottom center", textfont=dict(size=14, color="#134e48"),
                                    hoverinfo="skip", showlegend=False))
        if focus:
            center, zoom = {"lat": h["lat"], "lon": h["lon"]}, 13

    fig.update_layout(
        autosize=True, margin=dict(l=0, r=0, t=0, b=0), paper_bgcolor="rgba(0,0,0,0)",
        uirevision="subway",  # 다시 그려도 사용자가 이동·확대한 화면 유지
        clickmode="event+select",
        map=dict(
            style="white-bg",  # 인터넷 없이도 그려지는 기본 바탕
            center=center, zoom=zoom,
            layers=[dict(below="traces", sourcetype="raster", sourceattribution=TILE_ATTRIBUTION,
                         source=[TILE_URL.replace("{s}", sub) % BASEMAP_TILES for sub in "abc"])],
        ),
        hoverlabel=dict(bgcolor="#ffffff", font=dict(family="Pretendard, sans-serif", size=13)),
    )
    return fig


def render(levels: dict | None = None, highlight: str | None = None):
    """
    박스(area_map) 높이에 맞춰 꽉 차게 표시 (height="stretch")
    - 역 이름은 마우스를 올리면 말풍선으로, 역을 클릭하면 지도 위에 이름표로 표시
    - 클릭한 역 이름은 st.session_state["map_selected"] 에 저장 (다른 카드와 연결할 때 사용)
    - highlight 를 넘기면(예: 역 선택 드롭다운) 그 역으로 지도 이동 + 강조
    """
    clicked = st.session_state.get("map_selected")
    target, focus = (highlight, True) if highlight else (clicked, False)
    event = st.plotly_chart(
        subway_figure(levels, target, focus), key="subway_map", height="stretch",
        on_select="rerun", selection_mode="points",
        config={"displayModeBar": False, "scrollZoom": True, "responsive": True},
    )
    points = (event or {}).get("selection", {}).get("points", []) if isinstance(event, dict) else \
        (event.selection.points if event else [])
    for pt in points:
        cd = pt.get("customdata")
        if cd and cd[0] != clicked:  # 역 점을 클릭한 경우만 (노선·강조 원은 customdata 없음)
            st.session_state["map_selected"] = cd[0]
            st.rerun()
