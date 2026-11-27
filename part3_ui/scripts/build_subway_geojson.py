"""
실제 철도 경로(OpenStreetMap) → data/subway_routes.geojson 변환 + 누락 구간 검증

입력  data/osm_subway_routes.json   (Overpass API 로 내려받은 OSM 노선 relation, out geom)
      data/subway_network.csv       (24개 통합 노선 역-역 연결: 검증 기준으로만 사용, 그리지 않음)
출력  data/subway_routes.geojson    (노선별 실제 선로 LineString)
      data/subway_routes_report.txt (노선별 매칭 relation, 실제 경로가 확인되지 않은 역 구간 목록)

원칙
- OSM 에 실제로 그려진 선로 좌표만 사용한다. 역 좌표끼리 직선 연결·임의 곡선 생성은 하지 않는다.
- 실제 경로가 확인되지 않은 구간은 지도에 그리지 않고 보고서에만 남긴다.

실행: python scripts/build_subway_geojson.py
데이터 출처: © OpenStreetMap contributors (ODbL)
"""
from __future__ import annotations

import heapq
import json
import math
import re
from collections import defaultdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "osm_subway_routes.json"
NET = ROOT / "data" / "subway_network.csv"
OUT = ROOT / "data" / "subway_routes.geojson"
REPORT = ROOT / "data" / "subway_routes_report.txt"

# OSM relation 이름 → 24개 통합 노선. 위에서부터 먼저 맞는 규칙 적용 (인천·경전철을 숫자 호선보다 먼저)
RULES: list[tuple[str, str]] = [
    (r"인천.*1호선|Incheon.*Line\s*1", "인천1호선"),
    (r"인천.*2호선|Incheon.*Line\s*2", "인천2호선"),
    (r"의정부\s*경전철", "의정부경전철"),
    (r"에버라인|용인\s*경전철", "용인에버라인"),
    (r"골드라인", "김포골드라인"),
    (r"우이신설", "우이신설선"),
    (r"신림선|Sillim", "신림선"),
    (r"신분당|Shinbundang|Sinbundang", "신분당선"),
    (r"수인|분당|Suin|Bundang", "수인분당선"),
    (r"경의|중앙선|Gyeongui|Jungang", "경의중앙선"),
    (r"경춘|Gyeongchun", "경춘선"),
    (r"경강|Gyeonggang", "경강선"),
    (r"서해|Seohae", "서해선"),
    (r"공항철도|AREX|Airport", "공항철도"),
    (r"GTX\s*-?\s*A|광역급행철도\s*A", "GTX-A"),
    (r"(?<![0-9])([1-9])\s*호선|Line\s*([1-9])\b", "{n}호선"),
]
EXCLUDE = re.compile(r"KTX|SRT|ITX|무궁화|새마을|누리로|화물|freight|관광|tram|트램|자기부상|셔틀|바다열차|홍성", re.I)


def classify(tags: dict) -> str | None:
    # 노선명만 사용: "수도권 전철 1호선: 의정부 → 광운대" 의 ':' 뒤(운행 구간 역 이름)는 버린다
    text = " ".join(tags.get(k, "").split(":")[0] for k in ("name", "name:ko", "name:en"))
    if EXCLUDE.search(text):
        return None
    for pat, line in RULES:
        m = re.search(pat, text, re.I)
        if m:
            if "{n}" in line:
                n = next(g for g in m.groups() if g)
                return line.format(n=n)
            return line
    return None


def hav(a, b) -> float:  # (lon, lat) 두 점 거리 km
    lon1, lat1, lon2, lat2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def seg_dist_km(p, a, b) -> float:  # 점 p 와 선분 ab 사이 거리 (근거리 평면 근사)
    kx = 111.32 * math.cos(math.radians(p[1]))
    ky = 110.57
    px, py = p[0] * kx, p[1] * ky
    ax, ay, bx, by = a[0] * kx, a[1] * ky, b[0] * kx, b[1] * ky
    dx, dy = bx - ax, by - ay
    t = 0 if dx == dy == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def track_graph(paths, join_km: float = 0.025):
    """선로 좌표 그래프. 상·하행 선로처럼 25m 이내로 나란한 점끼리도 이어 준다 (선로 자체는 바꾸지 않음)"""
    G = defaultdict(dict)
    for path in paths:
        for a, b in zip(path, path[1:]):
            ka, kb, d = tuple(a), tuple(b), hav(a, b)
            G[ka][kb] = G[kb][ka] = d
    cell, grid = 0.0005, defaultdict(list)  # 약 50m 격자
    for n in G:
        grid[(int(n[0] / cell), int(n[1] / cell))].append(n)
    for (cx, cy), ns in list(grid.items()):
        near = [m for i in (-1, 0, 1) for j in (-1, 0, 1) for m in grid.get((cx + i, cy + j), ())]
        for n in ns:
            for m in near:
                if n < m and m not in G[n]:
                    d = hav(n, m)
                    if d <= join_km:
                        G[n][m] = G[m][n] = d
    return G


def nearest(G, p):
    return min(G, key=lambda n: hav(n, p))


def nodes_near(G, p, km):
    return [n for n in G if abs(n[1] - p[1]) < km / 100 and abs(n[0] - p[0]) < km / 80 and hav(n, p) <= km]


def along_track_km(G, sources, targets, limit):
    """선로를 따라 sources 중 하나 → targets 중 하나 최단 거리 (limit km 넘으면 None)"""
    T = set(targets)
    D = {s: 0.0 for s in sources}
    q = [(0.0, s) for s in sources]
    heapq.heapify(q)
    while q:
        d, u = heapq.heappop(q)
        if u in T:
            return d
        if d > D[u] or d > limit:
            continue
        for v, w in G[u].items():
            if d + w < D.get(v, 9e9):
                D[v] = d + w
                heapq.heappush(q, (d + w, v))
    return None


def main():
    data = json.loads(SRC.read_text(encoding="utf-8"))
    rels = [e for e in data.get("elements", []) if e.get("type") == "relation"]

    ways: dict[str, dict[int, list[list[float]]]] = defaultdict(dict)  # line → way id → 좌표
    matched, unmatched = defaultdict(list), []
    for r in rels:
        tags = r.get("tags", {})
        line = classify(tags)
        if not line:
            unmatched.append(tags.get("name") or tags.get("ref") or str(r["id"]))
            continue
        matched[line].append(f'{tags.get("name", "")} (r{r["id"]})')
        for m in r.get("members", []):
            if m.get("type") != "way" or m.get("role") in ("platform", "stop", "station") \
                    or m["ref"] in ways[line]:  # 같은 선로가 여러 운행계통 relation 에 중복 → 한 번만
                continue
            seg: list[list[float]] = []
            for g in m.get("geometry") or []:  # 범위 밖 노드는 null → 선을 끊는다
                if g is None:
                    if len(seg) > 1:
                        ways[line].setdefault(m["ref"], []).append(seg)
                    seg = []
                else:
                    seg.append([round(g["lon"], 5), round(g["lat"], 5)])  # 약 1m 정밀도
            if len(seg) > 1:
                ways[line].setdefault(m["ref"], []).append(seg)

    features, line_paths = [], {}
    for line, wd in ways.items():
        paths = [s for segs in wd.values() for s in segs]
        line_paths[line] = paths
        for wid, segs in wd.items():
            for s in segs:
                features.append({"type": "Feature", "properties": {"line": line, "osm_way": wid},
                                 "geometry": {"type": "LineString", "coordinates": s}})
    OUT.write_text(json.dumps({"type": "FeatureCollection",
                               "attribution": "© OpenStreetMap contributors (ODbL)",
                               "features": features}, ensure_ascii=False), encoding="utf-8")

    # ---- 검증: 24개 노선 역-역 구간마다 실제 선로로 이어지는지 확인 ----
    #   확인   : 두 역이 선로에서 400m 이내 + 선로를 따라 연결됨 (거리 ≤ 직선거리×2 + 2km)
    #   역좌표 : 선로는 연속이지만 역 좌표(stations_full.csv)가 선로에서 400m 넘게 떨어짐 → 선로는 그려짐
    #   미확인 : 실제 선로 데이터로 연결되지 않음 → 그리지 않음
    net = pd.read_csv(NET)
    lines24 = list(dict.fromkeys(net["line"]))
    missing, offset, ok_count = defaultdict(list), defaultdict(list), 0
    for line in lines24:
        G = track_graph(line_paths.get(line, []))
        for r in net[net["line"] == line].itertuples():
            a, b = (r.from_lon, r.from_lat), (r.to_lon, r.to_lat)
            name = f"{r._2}–{r.to}"
            if not G:
                missing[line].append(name)
                continue
            da, db = hav(a, nearest(G, a)), hav(b, nearest(G, b))
            ra, rb = max(0.4, da + 0.05), max(0.4, db + 0.05)  # 역 주변 선로 점 (역 좌표가 멀면 가장 가까운 선로까지)
            d = along_track_km(G, nodes_near(G, a, ra), nodes_near(G, b, rb), hav(a, b) * 2 + 2) \
                if max(da, db) <= 1.5 else None
            if d is None:
                missing[line].append(name)
            else:
                ok_count += 1
                if max(da, db) > 0.4:
                    far = r._2 if da >= db else r.to
                    offset[line].append(f"{name}({far}역 좌표가 선로에서 {max(da, db):.2f}km)")

    total = len(net)
    lines = ["[실제 철도 경로 GeoJSON 검증 보고서]",
             f"출처: OpenStreetMap (© OpenStreetMap contributors, ODbL) · 입력 relation {len(rels)}개",
             f"선로 조각(LineString): {len(features)}개 · 검증 구간 {total}개 중 선로 연결 확인 {ok_count}개, 실제 경로 없음 {total - ok_count}개",
             "※ 미확인 구간은 지도에 그리지 않았으며 직선·임의 곡선으로 대체하지 않았음", ""]
    for line in lines24:
        miss = missing.get(line, [])
        n = int((net["line"] == line).sum())
        lines.append(f"■ {line}: 구간 {n}개 중 확인 {n - len(miss)}개"
                     + ("" if line in matched else "  ← OSM 노선 relation 없음"))
        for name in matched.get(line, []):
            lines.append(f"    · OSM: {name}")
        if offset.get(line):
            lines.append("    · 선로는 연결됨, 역 좌표 차이: " + ", ".join(offset[line]))
        if miss:
            lines.append("    · 실제 경로 없음(그리지 않음): " + ", ".join(miss))
    lines += ["", "[24개 노선에 매칭되지 않은 OSM relation (참고)]", ", ".join(sorted(set(unmatched)))]
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:4]))
    print(f"→ {OUT.name}, {REPORT.name} 생성")


if __name__ == "__main__":
    main()
