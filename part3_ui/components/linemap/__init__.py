"""홈 '지하철 노선도 영역' — 노선도 SVG 컴포넌트 (지도 ↔ 지하철역 정보 양방향)

- 노선도: frontend/linemap_ko.svg = Seoul_subway_linemap_ko.svg (IRTC1015 · Wikimedia Commons · Public Domain), 원본 그대로
- 역 인덱스: frontend/stations.json (seoulMetro-main/floai_map/tools/build_stations_ko.py 로 생성)
- 새 라이브러리 없음: Streamlit 기본 컴포넌트 API(components.v1.declare_component) 사용
- 기존 지리 지도(components/subway_map.py)는 그대로 둔다 → 행사 안내 화면은 계속 사용
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import streamlit.components.v1 as components

_DIR = Path(__file__).parent / "frontend"
_component = components.declare_component("floai_linemap", path=str(_DIR))

# 노선도 역 이름 → FlōAI 역 이름(드롭다운) : 같은 역사(같은 호선)일 때만. 이름만 비슷한 다른 역은 넣지 않는다
#   ※ 자양·용인중앙시장: 역명 변경 확인(2024). 나머지도 같은 호선 1개 역의 개정 전 이름
MAP_TO_FLOAI = {
    "신촌(지하)": "신촌",          # 2호선 신촌
    "신촌(경의선)": "신촌",        # 경의중앙선 신촌 (호선으로 역사 좌표를 따로 고름)
    "서울역": "서울역",
    "시청·용인대": "시청.용인대",
    "전대·에버랜드": "전대.에버랜드",
    "용인중앙시장": "운동장.송담대",  # 용인에버라인, 2024 역명 변경
    "자양": "뚝섬유원지",            # 7호선, 2024 역명 변경
    "평택지제": "지제",              # 1호선
    "한국항공대": "화전",            # 경의중앙선
    "시우": "원곡",                  # 서해선
}
# FlōAI 에만 있는 다른 표기 → 노선도 역 이름
FLOAI_ALIAS = {"서울": "서울역", "총신대입구": "이수"}


@lru_cache(maxsize=1)
def map_stations() -> list[dict]:
    return json.loads((_DIR / "stations.json").read_text(encoding="utf-8"))["stations"]


def to_floai(map_name: str | None, stations: set[str] | list[str]) -> str | None:
    """노선도에서 누른 역 → FlōAI 드롭다운 역 이름 (없으면 None: FlōAI 데이터에 없는 역)"""
    if not map_name:
        return None
    for cand in (MAP_TO_FLOAI.get(map_name), map_name):
        if cand and cand in stations:
            return cand
    return None


def to_map_id(name: str, lines: list[str] | None = None) -> str | None:
    """FlōAI 역 이름 → 노선도 역 ID. 같은 이름이 여러 개(신촌)면 선택 역의 호선이 겹치는 쪽"""
    want = {name, FLOAI_ALIAS.get(name, name)} | {m for m, f in MAP_TO_FLOAI.items() if f == name}
    cands = [s for s in map_stations() if s["name"] in want]
    if not cands:
        return None
    lines = set(lines or [])
    cands.sort(key=lambda s: (-len(lines & set(s["lines"])), s["name"] != name))
    return cands[0]["id"]


def render(selected: str | None, view: str, nonce: int, key: str, on_change=None, levels=None):
    """selected: 노선도 역 ID · view: "all"|"station" · nonce: 바뀔 때만 시점 이동
    levels: 역 ID별 혼잡도 데이터
    반환값(= st.session_state[key]): {type: "select"|"info", id, name, lines, seq} 또는 None"""

    return _component(
        selected=selected,
        view=view,
        nonce=nonce,
        key=key,
        default=None,
        on_change=on_change,
        levels=levels or {}
    )
