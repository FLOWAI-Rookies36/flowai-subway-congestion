"""
지하철역 기본 정보 (호선 · 환승 여부 · 소재 지역) → data/station_info.csv

입력  data/stations.json                       (서울시 역사마스터 기반: 역명 · 통합호선 · 좌표)
      통계청(KOSTAT) 2018 시군구 경계 GeoJSON   (southkorea/southkorea-maps, 없으면 자동 내려받기)
출력  data/station_info.csv   name, lines, transfer, region, lat, lon

검증 규칙
- 호선/환승: 같은 역명이고 서로 600m 이내인 역사만 한 역으로 묶는다.
    (실제 환승역 최대 거리 = 서울역 경의중앙선–4호선 510m, 이름만 같은 다른 역 = 신촌 2호선–경의중앙선 715m)
    역명이 다른 공식 환승역은 아래 ALIASES 만 허용 (300m 이내일 때)
- 소재 지역: 역 좌표가 들어가는 시군구 경계로 판정 (외부 추정·임의 입력 없음)
    · 인천 중구·동구·서구는 2026.7.1 행정체제 개편(제물포구·영종구·서해구·검단구)으로 2018 경계와 달라
      구 이름을 확정할 수 없으므로 "인천"까지만 표시
    · 인천 남구 → 미추홀구 (2018.7.1 명칭 변경)
    · 경계를 찾지 못하면 빈 값 (화면에는 '--')

실행: python scripts/build_station_info.py
"""
from __future__ import annotations

import json
import math
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
STATIONS = ROOT / "data" / "stations.json"
BOUNDARY = ROOT / "data" / "skorea-municipalities-2018-geo.json"
BOUNDARY_URL = ("https://raw.githubusercontent.com/southkorea/southkorea-maps/master/"
                "kostat/2018/json/skorea-municipalities-2018-geo.json")
OUT = ROOT / "data" / "station_info.csv"

GROUP_KM = 0.6
ALIASES = {"이수": "총신대입구", "서울": "서울역"}  # 역명이 다른 공식 환승역 (→ 대표 역명)
ALIAS_KM = 0.3
SIDO = {"11": "서울", "21": "부산", "22": "대구", "23": "인천", "24": "광주", "25": "대전", "26": "울산", "29": "세종",
        "31": "경기", "32": "강원", "33": "충북", "34": "충남", "35": "전북", "36": "전남", "37": "경북", "38": "경남",
        "39": "제주"}
INCHEON_REORG = {"23010", "23020", "23080"}  # 중구 · 동구 · 서구 → 2026.7.1 개편
RENAMED = {"23030": "미추홀구"}
LINE_ORDER = [f"{i}호선" for i in range(1, 10)] + [
    "GTX-A", "경의중앙선", "공항철도", "경춘선", "수인분당선", "신분당선", "경강선", "서해선", "인천1호선", "인천2호선",
    "우이신설선", "신림선", "김포골드라인", "용인에버라인", "의정부경전철"]


def hav(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def in_ring(x, y, ring):
    inside, j = False, len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def load_regions():
    if not BOUNDARY.exists():
        print("시군구 경계 내려받는 중 …")
        urllib.request.urlretrieve(BOUNDARY_URL, BOUNDARY)
    feats = json.loads(BOUNDARY.read_text(encoding="utf-8"))["features"]
    regions = []
    for f in feats:
        code, name = f["properties"]["code"], f["properties"]["name"]
        polys = f["geometry"]["coordinates"] if f["geometry"]["type"] == "MultiPolygon" else [f["geometry"]["coordinates"]]
        xs = [p[0] for poly in polys for p in poly[0]]
        ys = [p[1] for poly in polys for p in poly[0]]
        regions.append((code, name, polys, (min(xs), min(ys), max(xs), max(ys))))
    return regions


def region_of(lat, lon, regions) -> str:
    for code, name, polys, (x0, y0, x1, y1) in regions:
        if not (x0 <= lon <= x1 and y0 <= lat <= y1):
            continue
        for poly in polys:
            if in_ring(lon, lat, poly[0]) and not any(in_ring(lon, lat, h) for h in poly[1:]):
                sido = SIDO.get(code[:2], "")
                if code in INCHEON_REORG:
                    return sido
                name = RENAMED.get(code, name)
                if name.endswith("구") and "시" in name[:-1]:  # 수원시장안구 → 수원시 장안구
                    i = name.index("시") + 1
                    name = f"{name[:i]} {name[i:]}"
                return f"{sido} {name}"
    return ""


def main():
    st = pd.DataFrame(json.loads(STATIONS.read_text(encoding="utf-8")))
    st["key"] = st["name"].map(lambda n: ALIASES.get(n, n))
    regions = load_regions()

    rows = []
    for key, g in st.groupby("key"):
        recs = g.to_dict("records")
        # 600m(별칭은 300m) 이내끼리 묶기 (union-find)
        parent = list(range(len(recs)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for i in range(len(recs)):
            for j in range(i + 1, len(recs)):
                lim = ALIAS_KM if (recs[i]["name"] != recs[j]["name"]) else GROUP_KM
                if hav((recs[i]["lat"], recs[i]["lon"]), (recs[j]["lat"], recs[j]["lon"])) <= lim:
                    parent[find(i)] = find(j)
        groups = defaultdict(list)
        for i, r in enumerate(recs):
            groups[find(i)].append(r)
        for members in groups.values():
            lines = sorted({m["line"] for m in members},
                           key=lambda l: LINE_ORDER.index(l) if l in LINE_ORDER else 99)
            regs = Counter(r for r in (region_of(m["lat"], m["lon"], regions) for m in members) if r)
            region = " · ".join(r for r, _ in regs.most_common()) if regs else ""
            names = {m["name"] for m in members}
            for n in names:  # 별칭 역명(이수, 서울)으로도 찾을 수 있게
                rows.append({"name": n, "lines": "|".join(lines), "transfer": len(lines) >= 2, "region": region,
                             "lat": round(sum(m["lat"] for m in members) / len(members), 6),
                             "lon": round(sum(m["lon"] for m in members) / len(members), 6)})
    out = pd.DataFrame(rows).sort_values(["name", "lat"])
    out.to_csv(OUT, index=False, encoding="utf-8-sig")
    print(f"→ {OUT.name}: {len(out)}개 역 · 환승역 {int(out['transfer'].sum())}개 · 지역 미확인 {int((out['region'] == '').sum())}개")


if __name__ == "__main__":
    main()
