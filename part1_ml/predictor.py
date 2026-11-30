"""Part 1 (A3). 프로젝트 루트에서 python -m part1_ml.predictor 로 예시 실행."""
import json
import pickle
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

import pandas as pd

from part1_ml.data_loader import get_forecast_weather

MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "model.pkl"


@lru_cache(maxsize=1)
def _model():
    with MODEL_PATH.open("rb") as file:
        return pickle.load(file)


def level_from_people(expected_people):
    if expected_people < 2000:
        return "여유"
    if expected_people < 5000:
        return "보통"
    if expected_people < 9000:
        return "약간 붐빔"
    return "붐빔"


def predict_congestion(station, date, hour, has_event=False, event_type="없음"):
    if not 0 <= hour <= 23:
        raise ValueError("hour는 0~23이어야 합니다.")
    day = datetime.strptime(date, "%Y-%m-%d")

    # 1. 날씨 예보 연동 (Open-Meteo 16일 예보 API + 범위 밖 날짜는 CSV 동월·동시간대 평균 자동 대체)
    forecast = get_forecast_weather(date, hour)
    weather = dict(
        temp=forecast["temp"],
        rain=forecast["rain"],
        wind=forecast["wind"],
        humidity=float(forecast["humidity"]),
        snow=forecast["snow"],
    )

    # TODO [행사 일정 API + 행사장↔역 매핑] 현재는 호출자가 넘긴 행사 여부·종류 사용.
    # has_event=True이면 해당 날짜의 18~21시 행사 1건을 가정한다.
    start = day + timedelta(hours=18)
    end = day + timedelta(hours=21)
    midpoint = day + timedelta(hours=hour + 0.5)
    event = bool(has_event)
    # TODO [행사장 수용 인원 / 사전 방문객 자료] 미확인은 NaN과 known=0으로 표시.
    row = dict(
        station=station, date=date, hour=hour, day_of_week=day.weekday(),
        is_weekend=int(day.weekday() >= 5), **weather,
        is_rain_or_snow=int(weather["rain"] > 0 or weather["snow"] > 0),
        has_event=int(event), event_type=event_type if event else "없음",
        event_count=int(event), event_scale="미확인" if event else "없음",
        scale_method="unknown" if event else "없음", scale_known=0,
        scale_unknown_event_count=int(event), capacity_known=0, visitors_known=0,
        event_capacity=float("nan") if event else 0.0,
        expected_visitors_daily=float("nan") if event else 0.0,
        event_start_times=json.dumps([str(start)] if event else []),
        event_end_times=json.dumps([str(end)] if event else []),
        event_duration_minutes=(end-start).total_seconds()/60 if event else 0.0,
        end_time_estimated=int(event),
        is_before_event=int(event and midpoint < start),
        is_during_event=int(event and start <= midpoint < end),
        is_after_event=int(event and midpoint >= end),
    )
    prediction = _model().predict(pd.DataFrame([row]))[0]
    people = max(0, round(float(prediction)))
    return dict(station=station, date=date, hour=hour, expected_people=people,
                level=level_from_people(people), is_dummy=False)


if __name__ == "__main__":
    print(predict_congestion("월드컵경기장", "2026-12-06", 19, True, "콘서트"))
    print(predict_congestion("광화문", "2026-12-08", 11))