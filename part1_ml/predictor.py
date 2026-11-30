"""Part 1 (A3). 프로젝트 루트에서 python -m part1_ml.predictor 로 예시 실행."""
import json
import pickle
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

import pandas as pd

from part1_ml.data_loader import get_forecast_weather, get_usual_people

MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "model.pkl"


@lru_cache(maxsize=1)
def _model():
    with MODEL_PATH.open("rb") as file:
        return pickle.load(file)


def level_from_people(expected_people: int, usual_people: int | None = None) -> str:
    """예측 인원과 비행사일 동시간대 중앙값 비율·상하한선을 결합해 4단계 혼잡도를 반환합니다."""
    if usual_people is None:
        ratio = 1.0  # 인자 1개만 넘겨 호출해도 에러 없이 절대 상·하한선으로 판정
    elif usual_people <= 0:
        ratio = float("inf") if expected_people > 0 else 0.0  # 0으로 나누기 방지
    else:
        ratio = expected_people / usual_people

    # 1. 붐빔: 평소 대비 1.6배 이상(최소 3,000명) 또는 절대 상한 15,000명 이상
    if (ratio >= 1.6 and expected_people >= 3000) or expected_people >= 15000:
        return "붐빔"
    # 2. 약간 붐빔: 평소 대비 1.25배 이상(최소 1,800명) 또는 절대 상한 9,000명 이상
    if (ratio >= 1.25 and expected_people >= 1800) or expected_people >= 9000:
        return "약간 붐빔"
    # 3. 여유: 평소 대비 0.85배 미만 또는 절대 하한 1,200명 미만
    if ratio < 0.85 or expected_people < 1200:
        return "여유"
    # 4. 보통: 평소 대비 0.85배 ~ 1.25배 미만 (일상적 변동 범위)
    return "보통"


def predict_congestion(station, date, hour, has_event=False, event_type="없음"):
    if not 0 <= hour <= 23:
        raise ValueError("hour는 0~23이어야 합니다.")
    day = datetime.strptime(date, "%Y-%m-%d")

    # 1. 날씨 예보 연동 (Open-Meteo 16일 예보 캐싱 + 범위 밖 날짜는 CSV 동월·동시간대 평균 자동 대체)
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
    usual_people = get_usual_people(station, date, hour)
    ratio = round(people / usual_people, 2) if usual_people > 0 else 1.0

    return dict(
        station=station,
        date=date,
        hour=hour,
        expected_people=people,
        usual_people=usual_people,
        ratio=ratio,
        level=level_from_people(people, usual_people),
        is_dummy=False,
    )


if __name__ == "__main__":
    print(predict_congestion("월드컵경기장", "2026-12-06", 19, True, "콘서트"))
    print(predict_congestion("광화문", "2026-12-08", 11))