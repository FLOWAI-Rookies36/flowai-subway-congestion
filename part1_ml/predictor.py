"""Part 1/A3. models/model.pkl 다중 MLP를 이용한 시간대별 승하차 예측.

프로젝트 루트에서 사용:
    from part1_ml.predictor import predict_congestion
    result = predict_congestion(
        station, service_date, hour,
        event_features=matched_row.to_dict() if matched_row is not None else None,
        source_statuses=source_statuses,
    )

호출자가 학습용 병합과 같은 기준으로 매칭한 한 행을 전달한다.
0은 수송일 24시 이후, 5는 06시 이전 구간이다.
"""
import pickle
from datetime import date as Date
from functools import lru_cache
from numbers import Integral
from pathlib import Path

import pandas as pd

if __package__:
    from .data_loader import get_forecast_weather, get_usual_people
else:
    from data_loader import get_forecast_weather, get_usual_people

MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "model.pkl"
EVENT_SOURCES = ("culture", "stadium", "olympic", "sisul")
WEATHER_COLUMNS = ("temp", "rain", "wind", "humidity", "snow")
EVENT_COLUMNS = (
    "has_event", "event_type", "event_capacity", "event_scale", "scale_known",
    "event_count", "capacity_known", "expected_visitors_daily", "visitors_known",
    "scale_method", "scale_unknown_event_count", "event_start_times",
    "event_end_times", "event_duration_minutes", "is_before_event",
    "is_during_event", "is_after_event", "end_time_estimated",
)


@lru_cache(maxsize=1)
def _model():
    with MODEL_PATH.open("rb") as stream:
        return pickle.load(stream)


def level_from_people(people):
    """기존 다중 MLP 예시의 임시 인원 기준."""
    if people < 2000:
        return "여유"
    if people < 5000:
        return "보통"
    if people < 9000:
        return "약간 붐빔"
    return "붐빔"


def prepare_event_inputs(event_features, source_statuses):
    statuses = source_statuses or {}

    def source_ok(name):
        info = statuses.get(name) or {}
        return info.get("status") in {"ok", "empty"} and not info.get("raw_cache_stale", False)

    complete = all(source_ok(name) for name in EVENT_SOURCES)
    if event_features is None:
        return {"has_event": 0}, "none" if complete else "unknown"

    missing = [key for key in EVENT_COLUMNS if key not in event_features]
    if missing:
        raise ValueError(f"실시간 행사 피처 열 누락: {missing}")
    if pd.isna(event_features["has_event"]) or event_features["has_event"] != 1:
        raise ValueError("행사 영향 행의 has_event는 1이어야 합니다.")

    values = {key: event_features[key] for key in EVENT_COLUMNS}
    for key in ("event_capacity", "expected_visitors_daily"):
        if pd.isna(values[key]):
            values[key] = float("nan")
    return values, "confirmed" if complete else "partial"


def predict_congestion(station, date, hour, has_event=False, event_type="없음", *,
                       event_features=None, source_statuses=None):
    """event_features에는 매칭된 한 행의 dict, source_statuses에는 같은 조회의 상태를 전달."""
    if isinstance(hour, bool) or not isinstance(hour, Integral) or hour not in (0, *range(5, 24)):
        raise ValueError("hour에는 수송일 기준 0 또는 5~23을 입력하세요.")
    hour = int(hour)
    service_date = Date.fromisoformat(date)
    if has_event and event_features is None:
        raise ValueError("행사 예측에는 해당 역·수송일·시간대의 event_features가 필요합니다.")
    if event_features is not None and event_type != "없음" and event_type != event_features.get("event_type"):
        raise ValueError("event_type 인자와 행사 피처의 event_type이 다릅니다.")

    event, status = prepare_event_inputs(event_features, source_statuses)
    # 학습용 날씨 병합과 동일한 date/hour 키로 조회한다.
    weather = get_forecast_weather(date, hour)
    weekday = service_date.weekday()
    row = {
        "station": station, "date": date, "hour": hour,
        "day_of_week": weekday, "is_weekend": int(weekday >= 5),
        **{key: weather[key] for key in WEATHER_COLUMNS},
        "is_rain_or_snow": weather["is_rain_or_snow"],
        **event,
    }
    predicted = _model().predict(pd.DataFrame([row]))[0]
    people = max(0, round(float(predicted)))
    usual = get_usual_people(station, date, hour)
    return {
        "station": station, "date": date, "hour": hour,
        "expected_people": people, "usual_people": usual,
        "ratio": people / usual if usual > 0 else None,
        "level": level_from_people(people), "is_dummy": False,
        "event_status": status,
    }



