"""[C1] 실제 모델 기반 노선도 단일 시간대 예측. 행사 영향은 아직 미반영."""
from collections import Counter
from datetime import date
import math

import streamlit as st

from components import linemap
from services.data import get_model_stations, to_data_station

MODEL_LINES = {f"{i}호선" for i in range(1, 9)}
MODEL_LEVELS = {"여유", "보통", "약간 붐빔", "붐빔"}
# 2025 서울교통공사 원본: 신촌=2호선, 양평=5호선.
# 이수(7호선)와 총신대입구(4호선)는 모델에 별도 역명으로 존재하나
# SVG는 하나의 환승역 ID로 표현한다. 통합 판정 기준 확정 전에는 제외한다.
EXCLUDED_MAP_IDS = {"K253", "K295", "K463"}


@st.cache_data(show_spinner=False)
def get_map_model_mapping() -> dict[str, str]:
    supported = set(get_model_stations())
    candidates = {}
    for item in linemap.map_stations():
        if item["id"] in EXCLUDED_MAP_IDS:
            continue
        if not MODEL_LINES.intersection(item["lines"]):
            continue
        name = item["name"]
        mapped = linemap.MAP_TO_FLOAI.get(name, name)
        model_station = to_data_station(mapped)
        if model_station in supported:
            candidates[item["id"]] = model_station
    # 동일 모델 역이 복수 지도 노드로 매핑되면 임의 선택하지 않는다.
    counts = Counter(candidates.values())
    return {key: name for key, name in candidates.items() if counts[name] == 1}


@st.cache_data(ttl=1800, max_entries=64, show_spinner=False)
def get_map_prediction(target_date: date, hour: int) -> tuple[dict, int]:
    """지도 ID별 모델 결과 및 실패 건수. 역 변경 시 재계산하지 않는다."""
    if hour not in (0, *range(5, 24)):
        return {}, 0

    from part1_ml.predictor import predict_congestion

    results = {}
    failures = 0
    for map_id, station in get_map_model_mapping().items():
        try:
            result = predict_congestion(
                station=station, date=target_date.isoformat(), hour=hour,
                has_event=False, event_type="없음"
            )
            value = float(result["expected_people"])
            level = result["level"]
            if (result.get("is_dummy") is not False or not math.isfinite(value)
                    or value < 0 or level not in MODEL_LEVELS):
                failures += 1
                continue
            results[map_id] = {"station": station, "level": level, "count": int(value)}
        except Exception as exc:
            failures += 1
            print("[C1] Map prediction failed:", station, type(exc).__name__)
    return results, failures
