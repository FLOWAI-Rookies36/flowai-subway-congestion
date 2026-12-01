"""
[Part 3] 수도권 지하철 노선도 (홈 = 실시간 지도 화면)  —  Pydeck + CARTO

- 배경: CARTO 밝은 지도 (Streamlit 내장 CARTO 키 사용, 별도 키 필요 없음)
- 노선: data/subway_routes.geojson 의 실제 철도 경로(OpenStreetMap 선로 좌표)를 PathLayer 로 표시 (24개 통합 노선)
        생성: python scripts/build_subway_geojson.py  (누락 구간 보고: data/subway_routes_report.txt)
        역 좌표끼리 직선 연결하지 않음 → 실제 경로가 없는 구간은 그리지 않는다
- 지도 확대·축소·드래그 가능 · 선 두께 3px · 투명도 90%
- 홈: 역을 선택하면 그 역(stations.json 좌표) 중심으로 확대 13.5 · '전체 노선 보기'로 서울 전체 화면 복귀

역: stations.json 역사 좌표마다 작은 흰 점(확대할수록 커짐) + 마우스를 올리면 "역 이름 + 지나는 노선" 툴팁
    (같은 이름이라도 좌표를 합치지 않음 · 노선 목록은 data/station_info.csv 의 검증된 환승 묶음)
선택 역: 홈에서 고른 역 하나에만 전용 핀(#294C46, 흰 외곽선) + 반투명 그린 원 + 위쪽 역명 팝업 + 아래쪽 호선 배지
    - pydeck 은 HTML 팝업을 지원하지 않으므로 팝업·핀·배지를 SVG 이미지로 만들어 IconLayer 로 표시 (크기는 화면 픽셀 고정)
    - 지도에서 역 점을 클릭하거나 팝업을 클릭하면 on_select 로 파이썬에 전달 (render 의 on_select 인자)
혼잡도: 역사명과 호선 묶음별 예측 색상 및 이용객 툴팁 표시
"""
import base64
import json
from html import escape
from pathlib import Path

import pandas as pd
import pydeck as pdk
import streamlit as st

# [C2] 라이브러리 추가
from itertools import combinations
from shapely.geometry import Point, LineString
from shapely.ops import nearest_points, unary_union
# [C2] 라이브러리 추가

DATA = Path(__file__).resolve().parent.parent / "data" / "subway_routes.geojson"
STATION_INFO = Path(__file__).resolve().parent.parent / "data" / "station_info.csv"  # 검증된 환승 묶음(호선 목록)
STATIONS_JSON = Path(__file__).resolve().parent.parent / "data" / "stations.json"  # 역 선택 시 지도 이동 좌표
FOCUS_ZOOM = 13.5  # 역 선택 시 확대 수준

# [C2] : 지도 배경 미니멀 스타일 적용
BASEMAP = "https://basemaps.cartocdn.com/gl/positron-nolabels-gl-style/style.json"
# [C2] : 지도 배경 미니멀 스타일 적용
INITIAL_VIEW = dict(latitude=37.5665, longitude=126.9780, zoom=10.5, min_zoom=8, max_zoom=16)  # 서울시청 중심 · 서울 전체

# 노선 고유 색상 (24개 통합 노선)
LINE_COLORS = {
    "1호선": "#0052A4", "2호선": "#00A84D", "3호선": "#EF7C1C", "4호선": "#00A5DE", "5호선": "#996CAC",
    "6호선": "#CD7C2F", "7호선": "#747F00", "8호선": "#E6186C", "9호선": "#BDB092",
    "GTX-A": "#9A6292", "경강선": "#0054A6", "경의중앙선": "#77C4A3", "경춘선": "#0C8E72", "공항철도": "#0090D2",
    "김포골드라인": "#A17800", "서해선": "#81A914", "수인분당선": "#F5A200", "신림선": "#6789CA",
    "신분당선": "#D4003B", "용인에버라인": "#56AD2D", "우이신설선": "#B0CE18", "의정부경전철": "#FDA600",
    "인천1호선": "#7CA8D5", "인천2호선": "#ED8B00",
}

# [C2]: 새로운 혼잡 단계별 색상 매핑 적용
CONGESTION_COLORS = {
    "여유": "#22c55e",
    "보통": "#facc15",
    "약간 붐빔": "#fb923c",
    "붐빔": "#ef4444",
    "데이터 없음": "#d1d5db"
}
# [C2]: 새로운 혼잡 단계별 색상 매핑 적용

def _rgb(hex_color: str) -> list[int]:
    h = hex_color.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]

# [C2] 혼잡도 등급을 Pydeck 색상으로 변환----
def congestion_color(level: str | None) -> list[int]:
    hex_color = CONGESTION_COLORS.get(
        level,
        CONGESTION_COLORS["데이터 없음"]
    )

    return _rgb(hex_color) + [255]
# [C2] 혼잡도 등급을 Pydeck 색상으로 변환----

@st.cache_data
def load_network() -> pd.DataFrame:
    """실제 선로 GeoJSON → PathLayer 데이터 (파일이 없으면 빈 표)"""
    if not DATA.exists():
        return pd.DataFrame(columns=["line", "path", "color"])
    feats = json.loads(DATA.read_text(encoding="utf-8"))["features"]
    df = pd.DataFrame({"line": [f["properties"]["line"] for f in feats],
                       "path": [f["geometry"]["coordinates"] for f in feats]})
    df["color"] = df["line"].map(lambda l: _rgb(LINE_COLORS.get(l, "#888888")))
    df["name"], df["sub"] = df["line"], ""

    # [C2] 노선 툴팁에는 혼잡도 정보 미표시
    df["tooltip_level"] = ""
    df["tooltip_count"] = ""
    # [C2] 노선 툴팁에는 혼잡도 정보 미표시

    return df


@st.cache_data
def _station_lines() -> pd.DataFrame:
    if not STATION_INFO.exists():
        return pd.DataFrame(columns=["name", "lines", "lat", "lon"])
    return pd.read_csv(STATION_INFO, encoding="utf-8-sig")[["name", "lines", "lat", "lon"]]


def lines_at(name: str, lat: float, lon: float, fallback: str | None = None) -> list[str]:
    """그 역사가 속한 검증된 환승 묶음의 호선 목록 (같은 이름 중 가장 가까운 묶음)"""
    t = _station_lines()
    t = t[t["name"] == name]
    if t.empty:
        return [fallback] if fallback else []
    r = t.loc[((t["lat"] - lat) ** 2 + (t["lon"] - lon) ** 2).idxmin()]
    return str(r["lines"]).split("|")

# [C2] 호선별 지하철 노선 경로 생성
@st.cache_data
def load_route_geometries():

    if not DATA.exists():
        return {}

    with open(DATA, encoding="utf-8") as f:
        geojson = json.load(f)

    routes = {}

    for feature in geojson["features"]:

        line = feature["properties"].get("line")
        geometry = feature.get("geometry") or {}

        if not line:
            continue

        coords = geometry.get("coordinates", [])

        if geometry.get("type") == "LineString":
            paths = [coords]

        elif geometry.get("type") == "MultiLineString":
            paths = coords

        else:
            continue

        for path in paths:
            if len(path) >= 2:
                routes.setdefault(line, []).append(
                    LineString(path)
                )

    return {
        line: unary_union(paths)
        for line, paths in routes.items()
    }
# [C2] 호선별 지하철 노선 경로 생성

# [C2] 지하철역 마커 좌표 보정
def snap_station(lat, lon, lines, routes):

    point = Point(lon, lat)

    # 최대 보정 거리 (위경도 단위, 약 200m 전후)
    max_distance = 0.002

    # 해당 지하철역의 호선만 추출
    station_lines = [
        routes[line.strip()]
        for line in str(lines).split("|")
        if line.strip() in routes
    ]

    if not station_lines:
        return lat, lon

    # 역 주변의 노선만 추출
    area = point.buffer(max_distance)

    nearby_lines = [
        route.intersection(area)
        for route in station_lines
    ]

    nearby_lines = [
        route for route in nearby_lines
        if not route.is_empty
    ]

    if not nearby_lines:
        return lat, lon

    # 환승역: 가까운 노선 교차점 탐색
    intersections = []

    for route1, route2 in combinations(nearby_lines, 2):

        cross = route1.intersection(route2)

        if not cross.is_empty:
            candidate = nearest_points(point, cross)[1]
            intersections.append(candidate)

    # 교차점이 있으면 가장 가까운 교차점 선택
    if intersections:

        best = min(
            intersections,
            key=lambda p: point.distance(p)
        )

    # 교차점이 없으면 가장 가까운 해당 노선 선택
    else:

        candidates = [
            nearest_points(point, route)[1]
            for route in nearby_lines
        ]

        best = min(
            candidates,
            key=lambda p: point.distance(p)
        )

    # 지나치게 멀리 이동하는 경우 기존 좌표 유지
    if point.distance(best) > max_distance:
        return lat, lon

    return best.y, best.x
# [C2] 지하철역 마커 좌표 보정

# [C2] 환승역 통합 마커 생성
@st.cache_data
def load_stations() -> pd.DataFrame:

    # 기존 반환 데이터 구조 유지
    columns = [
        "name", "sub", "pos",
        "station", "lat", "lon"
    ]

    if not STATION_INFO.exists():
        return pd.DataFrame(columns=columns)

    # 환승역이 통합된 지하철역 정보 불러오기
    raw = pd.read_csv(STATION_INFO)

    # 좌표 데이터 검증
    raw["lat"] = pd.to_numeric(raw["lat"], errors="coerce")
    raw["lon"] = pd.to_numeric(raw["lon"], errors="coerce")

    raw = raw.dropna(
        subset=["name", "lat", "lon"]
    ).copy()

    # [C2] 노선 경로 불러오기
    routes = load_route_geometries()

    # [C2] 지도 표시용 좌표 보정
    raw[["lat", "lon"]] = raw.apply(
        lambda r: pd.Series(
            snap_station(
                r["lat"],
                r["lon"],
                r["lines"],
                routes
            )
        ),
        axis=1
    )

    # 지하철역 원본 이름
    raw["station"] = raw["name"]

    # 툴팁에 표시할 호선 정보
    raw["sub"] = (
        raw["lines"]
        .fillna("")
        .str.replace("|", " · ", regex=False)
    )

    # 지도 마커 위치 [경도, 위도]
    raw["pos"] = raw.apply(
        lambda r: [float(r["lon"]), float(r["lat"])],
        axis=1
    )

    # 지도에 표시할 역 이름
    raw["name"] = raw["station"].apply(
        lambda name: name if name.endswith("역") else f"{name}역"
    )

    return raw[columns].reset_index(drop=True)

# [C1/C2] 같은 이름의 서로 다른 역사 구분
def station_key(name: str, sub: str) -> tuple[str, tuple[str, ...]]:
    lines = tuple(sorted({v.strip() for v in str(sub).split("·") if v.strip()}))
    return name, lines


# [C2] 지하철역별 혼잡도 데이터 및 색상 툴팁 적용
def load_congestion_stations(
    levels: dict | None = None,
    counts: dict | None = None
) -> pd.DataFrame:

    df = load_stations().copy()

    show_congestion = levels is not None

    levels = levels or {}
    counts = counts or {}

    # [C2]: 새로운 혼잡 단계 적용 및 유효하지 않은 혼잡 데이터 처리
    # [C1/C2] 호선 묶음 키 우선, 기존 역사명 키는 이름이 유일한 경우만 허용
    name_counts = df["station"].value_counts()

    def lookup(values, name, sub):
        key = station_key(name, sub)
        if key in values:
            return values[key]
        if name_counts.get(name, 0) == 1:
            return values.get(name)
        return None

    df["level"] = [lookup(levels, r.station, r.sub) for r in df.itertuples()]

    df["level"] = df["level"].where(
        df["level"].isin(CONGESTION_COLORS),
        "데이터 없음"
    )

    df["color"] = df["level"].apply(congestion_color)
    # [C2]: 새로운 혼잡 단계 적용 및 유효하지 않은 혼잡 데이터 처리

    # 역별 예측 인원 적용
    df["count"] = [lookup(counts, r.station, r.sub) for r in df.itertuples()]

    df["count_text"] = df["count"].apply(
        lambda count: (
            f"{count:,.0f}명"
            if pd.notna(count)
            else "데이터 없음"
        )
    )

    # [C2] 지하철역 전용 툴팁
    if show_congestion:
        df["tooltip_level"] = "예상 혼잡도: " + df["level"]
        df["tooltip_count"] = "예측 이용 인원: " + df["count_text"]
    else:
        df["tooltip_level"] = ""
        df["tooltip_count"] = ""

    return df
# [C2] 지하철역별 혼잡도 데이터 및 색상 툴팁 적용

@st.cache_data
def _station_points() -> pd.DataFrame:
    if not STATIONS_JSON.exists():
        return pd.DataFrame(columns=["name", "line", "lat", "lon"])
    return pd.DataFrame(json.loads(STATIONS_JSON.read_text(encoding="utf-8")))[["name", "line", "lat", "lon"]]


def station_coord(name: str, lines: list[str] | None = None,
                  near: tuple[float, float] | None = None) -> tuple[float, float] | None:
    """stations.json 에서 역 좌표 1개를 고른다 (여러 호선 좌표를 평균·병합하지 않음).
    선택한 역의 호선(lines) 중 첫 호선의 역사 좌표 → 없으면 near 에서 가장 가까운 같은 이름 역사"""
    pts = _station_points()
    pts = pts[pts["name"] == name]
    if pts.empty:
        return None
    for line in lines or []:
        hit = pts[pts["line"] == line]
        if not hit.empty:
            pts = hit
            break
    if near is not None and len(pts) > 1:
        lat0, lon0 = near
        r = pts.loc[((pts["lat"] - lat0) ** 2 + (pts["lon"] - lon0) ** 2).idxmin()]
    else:
        r = pts.iloc[0]
    return float(r["lat"]), float(r["lon"])


# ---------------- 선택 역 표시 (SVG → IconLayer) ----------------
PIN, PIN_LINE = "#294C46", "#FFFFFF"
FONT = "Pretendard, 'Malgun Gothic', 'Apple SD Gothic Neo', 'Noto Sans KR', sans-serif"
K = 2  # 선명도를 위해 2배 크기로 그린 뒤 화면 픽셀 크기로 표시


def _url(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode()


def _text_w(text: str, size: float) -> float:
    return sum(size if ord(c) > 0x1100 else size * 0.6 for c in text)


def _pin_icon() -> dict:
    w, h = 28, 38
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w*K}" height="{h*K}" viewBox="0 0 {w} {h}">'
           f'<path d="M14 36 C14 36 3 23.5 3 14 A11 11 0 0 1 25 14 C25 23.5 14 36 14 36 Z" fill="{PIN}" '
           f'stroke="{PIN_LINE}" stroke-width="2.4" stroke-linejoin="round"/>'
           f'<circle cx="14" cy="14" r="4.2" fill="{PIN_LINE}"/></svg>')
    return {"url": _url(svg), "width": w * K, "height": h * K, "anchorY": 37 * K, "id": "sel_pin"}


def _popup_icon(name: str) -> tuple[dict, int]:
    fs, pad, icon, gap, arrow, h, tail, m = 13, 11, 14, 6, 7, 30, 6, 4  # m: 그림자 여백
    tw = _text_w(name, fs)
    bw = int(pad + icon + gap + tw + gap + arrow + pad)
    W, H = bw + m * 2, h + tail + m * 2
    x0, y0 = m, m
    tx = x0 + pad + icon + gap
    ax = tx + tw + gap
    cy = y0 + h / 2
    train = (f'<g transform="translate({x0 + pad},{cy - 7})" fill="none" stroke="#fff" stroke-width="1.5" '
             f'stroke-linecap="round" stroke-linejoin="round"><rect x="1.5" y="0.5" width="11" height="10.5" rx="2.6"/>'
             f'<path d="M1.5 6 H12.5"/><circle cx="4.6" cy="8.4" r="0.6" fill="#fff"/>'
             f'<circle cx="9.4" cy="8.4" r="0.6" fill="#fff"/><path d="M3.8 11 L2.4 13.5 M10.2 11 L11.6 13.5"/></g>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W*K}" height="{H*K}" viewBox="0 0 {W} {H}">'
           f'<defs><filter id="s" x="-20%" y="-30%" width="140%" height="170%">'
           f'<feDropShadow dx="0" dy="1.5" stdDeviation="1.6" flood-color="#0b2a22" flood-opacity="0.28"/></filter></defs>'
           f'<g filter="url(#s)"><rect x="{x0}" y="{y0}" width="{bw}" height="{h}" rx="9" fill="{PIN}"/>'
           f'<path d="M{x0 + bw/2 - tail} {y0 + h - 0.5} L{x0 + bw/2} {y0 + h + tail} L{x0 + bw/2 + tail} {y0 + h - 0.5} Z" '
           f'fill="{PIN}"/></g>{train}'
           f'<text x="{tx}" y="{cy}" dominant-baseline="central" font-family="{FONT}" font-size="{fs}" '
           f'font-weight="700" fill="#FFFFFF">{escape(name)}</text>'
           f'<path d="M{ax + 1.5} {cy - 4} L{ax + 5.5} {cy} L{ax + 1.5} {cy + 4}" fill="none" stroke="#fff" '
           f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    return {"url": _url(svg), "width": W * K, "height": H * K, "anchorY": (H - m) * K, "id": f"sel_popup_{name}"}, H


def _badges_icon(lines: list[str]) -> tuple[dict, int]:
    fs, ph, gap, h = 11, 7, 4, 20
    widths = [int(_text_w(l, fs) + ph * 2) for l in lines]
    W = max(sum(widths) + gap * (len(lines) - 1), 1)
    x, parts = 0, []
    for l, w in zip(lines, widths):
        parts.append(f'<rect x="{x}" y="0" width="{w}" height="{h}" rx="{h/2}" fill="{LINE_COLORS.get(l, "#7a8580")}" '
                     f'stroke="#fff" stroke-width="1.2"/>'
                     f'<text x="{x + w/2}" y="{h/2}" text-anchor="middle" dominant-baseline="central" '
                     f'font-family="{FONT}" font-size="{fs}" font-weight="700" fill="#fff">{escape(l)}</text>')
        x += w + gap
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W*K}" height="{h*K}" viewBox="0 0 {W} {h}">'
           + "".join(parts) + "</svg>")
    return {"url": _url(svg), "width": W * K, "height": h * K, "anchorY": 0, "id": "sel_lines_" + "_".join(lines)}, h


def selected_layers(sel: dict) -> list[pdk.Layer]:
    """sel = {"name", "lat", "lon", "lines"} → 강조 원 · 핀 · 팝업 · 호선 배지 (모두 화면 픽셀 크기 고정)"""
    pos = [sel["lon"], sel["lat"]]
    label = sel["name"] if sel["name"].endswith("역") else f'{sel["name"]}역'

    # [C2] 공통 툴팁 필드 작업
    base = {
        "pos": pos,
        "name": label,
        "sub": " · ".join(sel["lines"]),
        "station": sel["name"],
        "tooltip_level": "",
        "tooltip_count": ""
    }
    # [C2] 공통 툴팁 필드 작업

    pin = _pin_icon()
    pop, pop_h = _popup_icon(label)
    layers = [
        pdk.Layer("ScatterplotLayer", [base], id="sel_halo", get_position="pos", get_radius=1,
                  radius_min_pixels=22, radius_max_pixels=22, get_fill_color=[39, 174, 106, 56],
                  stroked=True, get_line_color=[39, 174, 106, 140], line_width_min_pixels=1.5, pickable=False),
        pdk.Layer("IconLayer", [{**base, "icon": pin}], id="sel_pin", get_position="pos", get_icon="icon",
                  get_size=38, size_scale=1, pickable=True),
        pdk.Layer("IconLayer", [{**base, "icon": pop}], id="sel_popup", get_position="pos", get_icon="icon",
                  get_size=pop_h, size_scale=1, get_pixel_offset=[0, -40], pickable=True),
    ]
    if sel["lines"]:
        badge, b_h = _badges_icon(sel["lines"])
        layers.append(pdk.Layer("IconLayer", [{**base, "icon": badge}], id="sel_lines", get_position="pos",
                                get_icon="icon", get_size=b_h, size_scale=1, get_pixel_offset=[0, 9],
                                pickable=False))
    return layers

# C2 levels 인자 추가---
def subway_deck(
    focus: tuple[float, float] | None = None,
    selected: dict | None = None,
    levels: dict | None = None,
    counts: dict | None = None
) -> pdk.Deck:
# C2 levels 인자 추가---
    
    # [C2] : 지하철 노선 두께 및 투명도 개선
    layer = pdk.Layer(
        "PathLayer", load_network(), id="subway_lines",
        # 주의: pydeck 은 문자열 값을 '컬럼 표현식(@@=)'으로 바꾸므로 width_units="pixels" 같은 문자열 옵션을 쓰지 않는다
        #       (선 두께가 수천 배로 커져 지도 전체를 덮는 원인이었음) → 미터 단위 + 최소/최대 픽셀로 두께 고정
        #       → 최소·최대 픽셀을 모두 3 으로 두어 확대 수준과 관계없이 3px 고정

        # 기존 3px에서 2px로 변경하여 노선 가독성 개선
        get_path="path", get_color="color", get_width=1,
        width_min_pixels=2, width_max_pixels=2,

        # 기존 불투명도 90%에서 45%로 변경
        opacity=0.45,
        cap_rounded=True, joint_rounded=True,
        pickable=True, auto_highlight=True,
    )
    # [C2] : 지하철 노선 두께 및 투명도 개선
    
    # 역 위치 점: 흰 바탕 + 회색 테두리의 작은 점. 반지름을 미터로 주어 축소하면 작게(2.5px), 확대하면 크게(최대 6px)
    # [C2] 역별 혼잡도 데이터 불러오기----
    station_df = load_congestion_stations(levels, counts)

    # [C2] 혼잡도 등급별 역 위치 점 표시

    # [C2] : 혼잡도 마커 크기 및 테두리 개선
    dots = pdk.Layer(
        "ScatterplotLayer", station_df, id="station_dots",
        get_position="pos",

        # [C2] : 확대 및 축소에 따른 혼잡도 마커 크기 최적화
        get_radius=70,

        # 기존 2.5~6px에서 4~8px로 변경
        # 전체 지도에서 마커 겹침을 줄이기 위해 최소 크기 재조정
        radius_min_pixels=2.5,
        radius_max_pixels=8,
        # [C2] : 확대 및 축소에 따른 혼잡도 마커 크기 최적화

        get_fill_color="color" if levels is not None else [255, 255, 255, 255],

        # 혼잡도 마커는 흰색 테두리 적용
        # 일반 역 마커는 기존 회색 테두리 유지
        stroked=True,
        get_line_color=[255, 255, 255, 255] if levels is not None else [90, 100, 98, 255],
        line_width_min_pixels=1.5,

        pickable=False,
    )
    # [C2] : 혼잡도 마커 크기 및 테두리 개선

    # [C2] 혼잡도 등급별 역 위치 점 표시----

    # 역 이름 안내: 점보다 넓은 보이지 않는 감지 영역(알파 1/255) → 마우스를 올리면 역 이름·노선 툴팁
    # [C2] 마우스 감지 레이어 수정------------------

    # [C2] : 혼잡도 마커와 마우스 감지 영역 디자인 동기화
    hit = pdk.Layer(
        "ScatterplotLayer",
        station_df,
        id="station_hit",
        get_position="pos",
        get_fill_color="color" if levels is not None else [255, 255, 255, 1],
        # [C2] : 확대 및 축소에 따른 마우스 감지 영역 동기화
        get_radius=70,

        # dots 레이어와 동일한 마커 크기 적용
        radius_min_pixels=2.5,
        radius_max_pixels=8,
        # [C2] : 확대 및 축소에 따른 마우스 감지 영역 동기화

        # dots 레이어와 동일한 테두리 적용
        stroked=True,
        get_line_color=[255, 255, 255, 255] if levels is not None else [90, 100, 98, 255],
        line_width_min_pixels=1.5,

        pickable=True
    )
    # [C2] : 혼잡도 마커와 마우스 감지 영역 디자인 동기화

    # [C2] 마우스 감지 레이어 수정------------------

    return pdk.Deck(
        layers=[layer, dots, hit] + (selected_layers(selected) if selected else []),
        initial_view_state=pdk.ViewState(**(INITIAL_VIEW if focus is None else
                                            {**INITIAL_VIEW, "latitude": focus[0], "longitude": focus[1],
                                             "zoom": FOCUS_ZOOM})),
        map_provider="carto", map_style=BASEMAP,

        # [C2] 툴팁 수정-------------
        # [C2] : 지도 툴팁 디자인 개선
        tooltip={
            "html": (
                # 역명 또는 행사명
                "<div style='font-size:14px; font-weight:700; "
                "color:#294C46; margin-bottom:5px;'>"
                "{name}</div>"

                # 노선 또는 행사 장소 정보
                "<div style='font-size:12px; color:#6b7a76; "
                "margin-bottom:8px;'>"
                "{sub}</div>"

                # 구분선
                "<div style='border-top:1px solid #e2e8e5; "
                "margin:8px 0;'></div>"

                # 혼잡도 등급 또는 행사 위치 안내
                "<div style='font-size:12px; font-weight:600; "
                "color:#294C46; margin-bottom:5px;'>"
                "{tooltip_level}</div>"

                # 예측 이용 인원 및 행사 회차별 일정
                "<div style='white-space:pre-line; "
                "line-height:1.6; font-size:12px; color:#475569;'>"
                "{tooltip_count}</div>"
            ),

            "style": {
                "backgroundColor": "#ffffff",
                "color": "#1f2a37",
                "fontSize": "12px",
                "border": "1px solid #e2e8e5",
                "borderRadius": "10px",
                "padding": "12px 14px",
                "boxShadow": "0 4px 16px rgba(0,0,0,0.12)",
                "maxWidth": "320px",
                "fontFamily": "Malgun Gothic, sans-serif",
            },
        },
        # [C2] : 지도 툴팁 디자인 개선
        # [C2] 툴팁 수정-------------
    )


def render(levels: dict | None = None, highlight: str | None = None, height: int | str = "stretch",
           focus: tuple[float, float] | None = None, key: str | None = None,
           selected: dict | None = None, on_select=None):
    """박스 높이에 맞춰 노선도 표시.
    focus=(위도, 경도) → 그 좌표 중심 · 확대 13.5 / None → 서울 전체 초기 화면
    key 가 바뀌면 지도를 새로 그려 시점을 다시 적용 (같은 key 면 사용자가 옮긴 시점 유지)
    selected={"name","lat","lon","lines"} → 선택 역 핀·팝업·배지 표시
    on_select=콜백 → 역 점(station_hit) · 팝업(sel_popup) 클릭을 받는다. 없으면 클릭 무시(기존 동작)
    levels: 역 이름별 혼잡도 등급 데이터."""
    if not DATA.exists():
        st.caption("노선 경로 파일(data/subway_routes.geojson)이 없습니다. scripts/build_subway_geojson.py 를 실행하세요.")
    
    # C2 levels 인자 추가-------
    deck = subway_deck(focus, selected, levels=levels)
    # C2 levels 인자 추가------

    if on_select is None:
        st.pydeck_chart(deck, height=height, key=key)
    else:
        st.pydeck_chart(deck, height=height, key=key, on_select=on_select, selection_mode="single-object")


def clicked(key: str) -> tuple[str, dict] | None:
    """on_select 콜백 안에서 호출: 클릭된 (레이어 id, 객체) — 역 점 또는 선택 역 팝업·핀만"""
    state = st.session_state.get(key)
    objs = (state or {}).get("selection", {}).get("objects", {}) if state else {}
    for layer in ("sel_popup", "sel_pin", "station_hit"):
        if objs.get(layer):
            return layer, objs[layer][0]
    return None
