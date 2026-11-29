"""
수도권 지하철 노선망(역 연결) 생성 — 공식 순번 기반

실행:  python scripts/build_subway_network.py
입력 (원본은 수정하지 않음)
  data/전국_도시철도_역사정보_20251211.csv   철도운영기관·노선명·순번·역명 (CP949)  ← 연결 순서의 근거
  data/stations_full.csv                    역사마스터 좌표 + 24개 통합호선 분류 (UTF-8)
출력
  data/subway_network.csv                   연결선(역-역) 목록  → 지도 PathLayer 로 표시
  data/subway_network_report.txt            검증 결과 (누락·보류 구간)

[연결 규칙]
 1) 같은 노선명은 운영기관이 달라도 순번이 이어진다 (예: 4호선 남양주 1~3, 서울교통공사 4~29, 코레일 30~51)
 2) 같은 순번을 가진 역들은 갈라지는 지선이다 (예: 2호선 12.대림 / 12.도림천)
 3) 각 역은 '바로 앞 순번(없으면 가장 가까운 앞 순번)' 역들 중 가장 가까운 역과 연결한다
 4) 연결 길이가 MAX_LINK_KM 를 넘으면 실제 인접 구간으로 보장할 수 없으므로 표시 보류
 5) 좌표를 찾지 못한 역은 표시 보류 (그 역과의 연결도 보류)
 6) 규칙 3으로 표현되지 않는 공식 운행 구조는 아래 OVERRIDES 로만 처리 (근거 주석 필수)
"""
import math
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SRC_ORDER = ROOT / "data" / "전국_도시철도_역사정보_20251211.csv"
SRC_COORD = ROOT / "data" / "stations_full.csv"
OUT = ROOT / "data" / "subway_network.csv"
REPORT = ROOT / "data" / "subway_network_report.txt"

MAX_LINK_KM = 12.0  # 실제 최장 인접 구간(공항철도 청라국제도시–영종 약 10km, GTX-A 약 11km) 포함, 비인접 점프(수십 km) 제외

# 공식 노선명 → stations_full.csv 의 통합호선
LINE_MAP = {
    "1호선": "1호선", "2호선": "2호선", "3호선": "3호선", "4호선": "4호선", "5호선": "5호선", "6호선": "6호선",
    "7호선": "7호선", "8호선": "8호선", "9호선": "9호선", "GTX-A": "GTX-A", "경강": "경강선", "경의중앙": "경의중앙선",
    "경춘": "경춘선", "공항": "공항철도", "김포골드라인": "김포골드라인", "서해선": "서해선", "수인분당": "수인분당선",
    "신림선": "신림선", "신분당": "신분당선", "에버라인": "용인에버라인", "우이신설": "우이신설선",
    "의정부": "의정부경전철", "인천1호선": "인천1호선", "인천2호선": "인천2호선",
}

# 역명 변경: 공식 순번 자료(2025)의 현재 역명 → 좌표 파일(역사마스터)의 이전 역명
ALIASES = {
    ("7호선", "자양"): "뚝섬유원지",        # 뚝섬유원지 → 자양(뚝섬한강공원) 역명 변경
    ("1호선", "평택지제"): "지제",           # 지제 → 평택지제 역명 변경
    ("GTX-A", "운정중앙"): "운정",           # GTX-A 운정중앙역 (좌표 파일에는 '운정')
}

# 규칙 3으로 표현되지 않는 공식 운행 구조
#  - remove: 규칙상 생기지만 실제로는 인접하지 않은 연결
#  - add:    공식 운행 구조상 실제 인접 연결
OVERRIDES = {
    # 2호선 본선은 순환선 (시청 → … → 을지로입구 → 시청)
    "2호선": {"add": [("을지로입구", "시청")]},
    # 6호선 응암순환: 응암→역촌→불광→독바위→연신내→구산→응암 (단방향 순환), 응암→새절 본선
    "6호선": {"remove": [("구산", "새절")], "add": [("구산", "응암"), ("응암", "새절")]},
    # 경의중앙선 서울역 방면 지선: 서울역–신촌–가좌 (가좌에서 분기)
    # (강매–신촌은 순번상 인접해 보이지만 실제로는 다른 갈래 → 제거)
    "경의중앙선": {"remove": [("강매", "신촌")], "add": [("신촌", "가좌")]},
}


def clean(name: str) -> str:
    """괄호 부제 제거 (예: 잠실(송파구청) → 잠실)"""
    return re.sub(r"\(.*?\)", "", str(name)).strip()


def km(a, b) -> float:
    (la1, lo1), (la2, lo2) = a, b
    p = math.pi / 180
    h = math.sin((la2 - la1) * p / 2) ** 2 + math.cos(la1 * p) * math.cos(la2 * p) * math.sin((lo2 - lo1) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def main():
    order = pd.read_csv(SRC_ORDER, encoding="cp949")
    order = order[(order["권역명"] == "수도권") & (order["노선명"].isin(LINE_MAP))].copy()
    order["line"] = order["노선명"].map(LINE_MAP)
    order["name"] = order["역명"].map(clean)

    coord = pd.read_csv(SRC_COORD, encoding="utf-8-sig")
    coord["name"] = coord["역명_정리"].map(clean)
    by_line = {(r["통합호선"], r["name"]): (r["위도"], r["경도"]) for _, r in coord.iterrows()}
    by_name = coord.groupby("name")[["위도", "경도"]].mean().apply(tuple, axis=1).to_dict()

    def locate(line, name):
        """같은 통합호선 좌표 우선 → 같은 역 이름(환승역) 좌표 → 끝의 '역' 제거 후 재시도"""
        name = ALIASES.get((line, name), name)
        for n in (name, name[:-1] if name.endswith("역") and len(name) > 2 else None):
            if not n:
                continue
            if (line, n) in by_line:
                return by_line[(line, n)], "line"
            if n in by_name:
                return by_name[n], "name"
        return None, None

    edges, report = [], []
    report.append("수도권 지하철 노선망 검증 결과\n" + "=" * 60)
    total_ok = total_hold = 0

    for line in LINE_MAP.values():
        g = order[order["line"] == line]
        if g.empty:
            report.append(f"\n[{line}] 공식 순번 자료 없음 → 표시 보류")
            continue
        st = {}
        missing, fallback = [], []
        for r in g.itertuples():
            pos, how = locate(line, r.name)
            if pos is None:
                missing.append(f"{r.순번}.{r.역명}")
                continue
            if how == "name":
                fallback.append(r.name)
            st.setdefault(r.순번, []).append((r.name, pos))

        nums = sorted(st)
        line_edges, held, gaps = [], [], []
        for i, n in enumerate(nums[1:], 1):
            prev = nums[i - 1]
            for name, pos in st[n]:
                cand = min(st[prev], key=lambda c: km(pos, c[1]))
                d = km(pos, cand[1])
                if d > MAX_LINK_KM:
                    held.append(f"{cand[0]}–{name} ({d:.1f}km)")
                    continue
                if n - prev > 1:
                    gaps.append(f"{cand[0]}({prev})–{name}({n})")
                line_edges.append((cand[0], cand[1], name, pos))

        ov = OVERRIDES.get(line, {})
        allpos = {nm: p for v in st.values() for nm, p in v}
        for a, b in ov.get("remove", []):
            line_edges = [e for e in line_edges if {e[0], e[2]} != {a, b}]
        for a, b in ov.get("add", []):
            if a in allpos and b in allpos:
                line_edges.append((a, allpos[a], b, allpos[b]))

        for a, pa, b, pb in line_edges:
            edges.append({"line": line, "from": a, "to": b,
                          "from_lat": pa[0], "from_lon": pa[1], "to_lat": pb[0], "to_lon": pb[1],
                          "km": round(km(pa, pb), 2)})
        total_ok += len(line_edges)
        total_hold += len(held) + len(missing)

        report.append(f"\n[{line}] 역 {sum(len(v) for v in st.values())}개 · 연결 {len(line_edges)}개")
        if ov:
            report.append(f"  · 공식 운행 구조 반영: {ov}")
        if missing:
            report.append(f"  · 좌표 없음(표시 보류): {', '.join(missing)}")
        if held:
            report.append(f"  · 거리 초과(표시 보류): {', '.join(held)}")
        if gaps:
            report.append(f"  · 순번 건너뜀(중간 역 자료 없음, 연결은 표시): {', '.join(gaps)}")
        if fallback:
            report.append(f"  · 환승역 좌표 사용: {', '.join(sorted(set(fallback)))}")

    pd.DataFrame(edges).to_csv(OUT, index=False, encoding="utf-8-sig")
    report.append(f"\n합계: 연결 {total_ok}개 표시 / 보류 {total_hold}건")
    REPORT.write_text("\n".join(report), encoding="utf-8")
    print("\n".join(report))


if __name__ == "__main__":
    main()
