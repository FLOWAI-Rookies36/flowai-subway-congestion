# [보관용] Plotly + 브라우저 스크립트 버전 (클릭 이름표). Pydeck + CARTO 버전으로 교체됨
"""
[Part 3] 지하철 노선도 (홈 = 실시간 지도 화면)  —  Plotly 지도 + 브라우저 스크립트

- 데이터: data/subway_lines.csv  (scripts/build_subway_lines.py 로 생성, 서울시 역사마스터 정보 가공)
- 배경: Esri 회색 지도 타일 (키 필요 없음, 출처 자동 표기)
  인터넷이 없으면 배경만 빠지고 노선·역·이름표는 그대로 보인다
- 역 이름: 마우스를 올리면 말풍선 / 클릭하면 알약 모양 이름표 + 강조 원 (빈 곳 더블클릭하면 해제)
- 공식 노선도 이미지는 사용하지 않음(저작권)
- plotly.js 는 static/plotly.min.js 를 사용 (인터넷 없어도 동작)

※ C2: 혼잡도 색은 render(levels=...) 로 넘기면 역 점 색이 바뀐다.
   levels 예시: {"종합운동장": "혼잡", "잠실": "매우 혼잡"}  (키는 subway_lines.csv 의 name 컬럼)
   역 선택 드롭다운 등에서 render(highlight="종합운동장") 을 넘기면 그 역으로 이동 + 이름표 표시
"""
import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

DATA = Path(__file__).resolve().parent.parent / "data" / "subway_lines.csv"

LINE_COLORS = {
    "1호선": "#0052A4", "2호선": "#00A84D", "3호선": "#EF7C1C", "4호선": "#00A5DE", "5호선": "#996CAC",
    "6호선": "#CD7C2F", "7호선": "#747F00", "8호선": "#E6186C", "9호선": "#BDB092",
}
LEVEL_COLORS = {"여유": "#22c55e", "보통": "#facc15", "혼잡": "#fb923c", "매우 혼잡": "#ef4444"}

# 배경 지도 (Esri, 키 필요 없음). 어두운 지도: "World_Dark_Gray_Base"
BASEMAP = "World_Light_Gray_Base"
TILE_URL = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/{name}/MapServer/tile/{{z}}/{{y}}/{{x}}"
TILE_ATTRIBUTION = "Tiles © Esri — Esri, HERE, Garmin, © OpenStreetMap contributors"

DEFAULT_CENTER = {"lat": 37.535, "lon": 127.0}
DEFAULT_ZOOM = 10.6


@st.cache_data
def load_lines() -> pd.DataFrame:
    return pd.read_csv(DATA)


def _stations() -> pd.DataFrame:
    df = load_lines()
    return df.groupby("name", as_index=False).agg(
        lat=("lat", "mean"), lon=("lon", "mean"), transfer=("transfer", "max"),
        lines=("line", lambda s: ", ".join(sorted(set(s)))))


def subway_figure(levels: dict | None = None, center: dict | None = None, zoom: float | None = None) -> go.Figure:
    df = load_lines()
    levels = levels or {}
    fig = go.Figure()

    # ① 노선: 호선·구간별로 순서대로 연결
    for (line, _seg), g in df.groupby(["line", "segment"], sort=False):
        g = g.sort_values("seq")
        fig.add_trace(go.Scattermap(lat=g["lat"], lon=g["lon"], mode="lines", hoverinfo="skip", showlegend=False,
                                    line=dict(color=LINE_COLORS.get(line, "#999"), width=4)))

    # ② 역: 어두운 원(테두리 효과) 위에 흰 원. 혼잡도가 있으면 그 색
    st_df = _stations()
    st_df["color"] = st_df["name"].map(lambda n: LEVEL_COLORS.get(levels.get(n), "#ffffff"))
    st_df["size"] = st_df["transfer"].map(lambda t: 10 if t else 6)
    st_df["level"] = st_df["name"].map(lambda n: levels.get(n, "-"))
    fig.add_trace(go.Scattermap(lat=st_df["lat"], lon=st_df["lon"], mode="markers", hoverinfo="skip",
                                showlegend=False, marker=dict(size=st_df["size"] + 3, color="#1f2a37")))
    fig.add_trace(go.Scattermap(
        lat=st_df["lat"], lon=st_df["lon"], mode="markers", showlegend=False,
        marker=dict(size=st_df["size"], color=st_df["color"]),
        customdata=st_df[["name", "lines", "level"]],
        hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>혼잡도: %{customdata[2]}<extra></extra>",
    ))

    fig.update_layout(
        autosize=True, margin=dict(l=0, r=0, t=0, b=0), paper_bgcolor="rgba(0,0,0,0)",
        map=dict(
            style="white-bg",  # 인터넷 없이도 그려지는 기본 바탕
            center=center or DEFAULT_CENTER, zoom=zoom or DEFAULT_ZOOM,
            layers=[dict(below="traces", sourcetype="raster", sourceattribution=TILE_ATTRIBUTION,
                         source=[TILE_URL.format(name=BASEMAP)])],
        ),
        hoverlabel=dict(bgcolor="#ffffff", bordercolor="#e2e8e5",
                        font=dict(family="Pretendard, 'Malgun Gothic', sans-serif", size=13, color="#1f2a37")),
    )
    return fig


# 클릭한 역에 HTML 이름표를 붙이는 브라우저 스크립트 (지도 이동·확대 시 위치 따라감)
_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<script src="/app/static/plotly.min.js"></script>
<style>
  html,body{margin:0;height:100%;overflow:hidden;font-family:Pretendard,'Malgun Gothic',sans-serif}
  #wrap{position:relative;width:100%;height:100vh}
  #map{width:100%;height:100%}
  #pin{position:absolute;display:none;pointer-events:none;transform:translate(-50%,-50%);z-index:5}
  #pin .glow{position:absolute;left:50%;top:50%;width:46px;height:46px;margin:-23px 0 0 -23px;border-radius:50%;
             background:rgba(39,174,106,.22);animation:pulse 1.8s ease-out infinite}
  #pin .dot{position:absolute;left:50%;top:50%;width:16px;height:16px;margin:-8px 0 0 -8px;border-radius:50%;
            background:#27ae6a;border:3px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.3)}
  #pin .lbl{position:absolute;left:50%;top:18px;transform:translateX(-50%);white-space:nowrap;
            background:#134e48;color:#fff;font-weight:700;font-size:14px;padding:6px 14px;border-radius:999px;
            box-shadow:0 2px 8px rgba(0,0,0,.25)}
  @keyframes pulse{0%{transform:scale(.6);opacity:1}100%{transform:scale(1.4);opacity:0}}
</style></head><body>
<div id="wrap"><div id="map"></div><div id="pin"><div class="glow"></div><div class="dot"></div><div class="lbl"></div></div></div>
<script>
  const fig = __FIG__;
  const initial = __HIGHLIGHT__;   // {name, lat, lon} 또는 null
  const gd = document.getElementById("map");
  const pin = document.getElementById("pin");
  let current = null;

  function place() {
    if (!current) { pin.style.display = "none"; return; }
    const m = gd._fullLayout && gd._fullLayout.map && gd._fullLayout.map._subplot && gd._fullLayout.map._subplot.map;
    if (!m) return;
    const p = m.project([current.lon, current.lat]);
    pin.style.left = p.x + "px"; pin.style.top = p.y + "px"; pin.style.display = "block";
  }
  function select(st) { current = st; if (st) pin.querySelector(".lbl").textContent = st.name + "역"; place(); }

  let hooked = false;
  function hookMap() {   // 지도 준비가 끝난 뒤 이동·확대 이벤트에 이름표 위치 연결
    const m = gd._fullLayout && gd._fullLayout.map && gd._fullLayout.map._subplot && gd._fullLayout.map._subplot.map;
    if (!m || hooked) return !!m;
    m.on("move", place); m.on("resize", place); m.on("load", place); hooked = true; return true;
  }

  Plotly.newPlot(gd, fig.data, fig.layout, {displayModeBar:false, scrollZoom:true, responsive:true});
  gd.on("plotly_click", e => {
    const p = e.points.find(pt => pt.customdata);
    if (p) { hookMap(); select({name: p.customdata[0], lat: p.lat, lon: p.lon}); }
  });
  gd.on("plotly_doubleclick", () => select(null));
  gd.on("plotly_relayouting", place);
  gd.on("plotly_relayout", place);
  const timer = setInterval(() => { if (hookMap()) { clearInterval(timer); if (initial) select(initial); } }, 200);
</script></body></html>"""


def render(levels: dict | None = None, highlight: str | None = None, height: int = 600):
    """
    박스(area_map) 안에 노선도 표시 (실제 높이는 CSS가 박스에 맞춤, height는 최소값)
    - highlight 를 넘기면(예: 역 선택 드롭다운) 그 역으로 지도 이동 + 이름표 표시
    """
    init, center, zoom = None, None, None
    if highlight:
        s = _stations()
        row = s[s["name"] == highlight]
        if not row.empty:
            r = row.iloc[0]
            init = {"name": highlight, "lat": float(r["lat"]), "lon": float(r["lon"])}
            center, zoom = {"lat": init["lat"], "lon": init["lon"]}, 12.2
    fig = subway_figure(levels, center, zoom)
    page = _PAGE.replace("__FIG__", fig.to_json()).replace("__HIGHLIGHT__", json.dumps(init, ensure_ascii=False))
    components.html(page, height=height)
