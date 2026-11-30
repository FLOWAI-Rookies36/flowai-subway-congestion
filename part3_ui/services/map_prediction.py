# [C2]: 전체 지하철역 시간대별 ML 혼잡도 예측 및 캐싱

from datetime import date

import streamlit as st

from part1_ml.predictor import predict_congestion
from services.data import get_model_stations


@st.cache_data(ttl=1800, max_entries=48, show_spinner=False)
def get_map_prediction(target_date: date, hour: int) -> dict:
    """전체 지원 역의 특정 시간대 혼잡도 예측"""

    results = {}

    # 운행하지 않는 심야 시간대 제외
    if not 0 <= hour <= 23 or 1 <= hour <= 4:
        return results

    # ML 모델에서 지원하는 전체 역 목록
    stations = get_model_stations()

    for station in stations:
        try:
            result = predict_congestion(
                station=station,
                date=target_date.isoformat(),
                hour=hour,
                has_event=False,
                event_type="없음"
            )

            results[station] = {
                "level": result["level"],
                "count": result["expected_people"]
            }

        except Exception as exc:
            print(
                f"[C2] {station} 예측 실패: "
                f"{type(exc).__name__}: {exc}"
            )

    return results

# [C2]: 전체 지하철역 시간대별 ML 혼잡도 예측 및 캐싱