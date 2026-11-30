"""
Part 1: 지하철 승하차 및 기상청(ASOS) 데이터 전처리·마스터 병합 모듈 (담당: 이진)
"""

import json
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[1] / "data/subway_weather"
DEFAULT_MASTER_PATH = str(DATA_DIR / "master_subway_weather.csv")

# 행사가 서울시 기준으로 수집되었으므로 경기도 소재 15개 역은 UI 검색 지원에서 제외
EXCLUDE_STATIONS = [
    "광명사거리", "남위례", "남한산성입구", "단대오거리", "모란", "미사",
    "산성", "수진", "신흥", "장암", "지축", "철산", "하남검단산", "하남시청", "하남풍산",
]

# Streamlit UI 및 반복 예측 호출 시 디스크·네트워크 지연을 막기 위한 메모리 캐시
_MASTER_CACHE: dict[str, pd.DataFrame] = {}
_HISTORICAL_WEATHER_CACHE: dict[tuple[str, int, int], dict] = {}
_CURRENT_WEATHER_CACHE: dict[str, object] = {"fetched_at": 0.0, "data": None}
_FORECAST_CACHE: dict[str, object] = {"fetched_at": 0.0, "hourly_map": {}}

_CURRENT_TTL_SEC = 600    # 현재 날씨 캐시 유지 시간 (10분)
_FORECAST_TTL_SEC = 1800  # 16일 시간대별 예보 캐시 유지 시간 (30분)


def load_and_merge_data(
    subway_path: str = str(DATA_DIR / "서울교통공사_역별 일별 시간대별 승하차인원 정보_20251231.csv"),
    weather_path: str = str(DATA_DIR / "종관기상관측(ASOS)2025서울.csv"),
    save_path: str | None = DEFAULT_MASTER_PATH,
) -> pd.DataFrame:
    """지하철·날씨 원본 CSV를 정제 및 병합하여 마스터 DataFrame을 반환합니다."""

    # 1. 지하철 승하차 데이터 전처리
    sub = pd.read_csv(subway_path, encoding="cp949")
    sub = sub.dropna(how="all")  # 원본 하단 빈 행(134개) 제거

    # Join Key 통일: 부역명 괄호 제거(예: '월드컵경기장(성산)' -> '월드컵경기장') 및 날짜 정제
    sub["station"] = sub["역명"].str.replace(r"\(.*\)", "", regex=True).str.strip()
    sub["date"] = sub["수송일자"].str.strip()

    # Wide -> Long 변환 (가로 시간대 컬럼을 세로 행으로 변환해 병합 키 구조 통일)
    time_cols = [c for c in sub.columns if "시간대" in c or "시이전" in c or "시이후" in c]
    sub_long = sub.melt(
        id_vars=["date", "station", "승하차구분"],
        value_vars=time_cols,
        var_name="time_slot",
        value_name="people",
    )

    def _parse_hour(slot: str) -> int:
        if slot == "06시이전":
            return 5
        if slot == "24시이후":
            return 0
        return int(slot.split("-")[0])

    sub_long["hour"] = sub_long["time_slot"].apply(_parse_hour)

    # 환승역(다중 호선) 및 승·하차 인원 합산 -> 역·시간대별 총 유동인구(Y) 산출
    sub_master = (
        sub_long.groupby(["date", "station", "hour"], as_index=False)["people"]
        .sum()
        .rename(columns={"people": "expected_people"})
    )
    sub_master["expected_people"] = sub_master["expected_people"].astype(int)

    # 2. 기상청 날씨 데이터 전처리
    wea = pd.read_csv(weather_path, encoding="cp949")
    wea["dt"] = pd.to_datetime(wea["일시"])
    wea["date"] = wea["dt"].dt.strftime("%Y-%m-%d")
    wea["hour"] = wea["dt"].dt.hour

    wea_clean = wea[["date", "hour", "기온(°C)", "강수량(mm)", "풍속(m/s)", "습도(%)", "적설(cm)"]].copy()
    wea_clean.columns = ["date", "hour", "temp", "rain", "wind", "humidity", "snow"]
    wea_clean[["rain", "snow"]] = wea_clean[["rain", "snow"]].fillna(0)  # 무강수·무적설 NaN -> 0 처리

    # 3. 마스터 데이터 병합 및 결측치 보정
    master = pd.merge(sub_master, wea_clean, on=["date", "hour"], how="left")

    # 1/1 00시(첫 행) 및 12/31 01~23시 경계 구간 결측치까지 채우기 위해 ffill 후 bfill 연속 적용
    weather_cols = ["temp", "rain", "wind", "humidity", "snow"]
    master[weather_cols] = master[weather_cols].ffill().bfill()

    # 4. 파생변수 생성
    dt_series = pd.to_datetime(master["date"])
    master["day_of_week"] = dt_series.dt.day_of_week  # Pandas 경고(Warning) 방지를 위해 day_of_week 사용
    master["is_weekend"] = (master["day_of_week"] >= 5).astype(int)
    master["is_rain_or_snow"] = ((master["rain"] > 0) | (master["snow"] > 0)).astype(int)

    # 5. 결과 저장 및 반환 (모듈 import 시 불필요한 출력 방지를 위해 내부 print문 생략)
    if save_path:
        # 원본 CSV 보존을 위해 별도 파일로 저장 (엑셀·파이썬 한글 호환용 utf-8-sig)
        Path(save_path).parent.mkdir(parents=True, exist_ok=True)
        master.to_csv(save_path, index=False, encoding="utf-8-sig")

    return master


def _get_master_df(master_path: str = DEFAULT_MASTER_PATH) -> pd.DataFrame:
    """마스터 CSV를 최초 1회만 메모리에 로드하고 경기도 15개 역을 제외한 DataFrame을 반환합니다."""
    if master_path not in _MASTER_CACHE:
        df = pd.read_csv(master_path)
        _MASTER_CACHE[master_path] = df[~df["station"].isin(EXCLUDE_STATIONS)].copy()
    return _MASTER_CACHE[master_path]


def get_supported_stations(master_path: str = DEFAULT_MASTER_PATH) -> list[str]:
    """UI 검색·선택창에 표시할 지원 지하철역 목록(서울시 내 226개 역)을 가나다순으로 반환합니다."""
    df = _get_master_df(master_path)
    return sorted(df["station"].unique().tolist())


def get_usual_hourly_traffic(
    station: str,
    is_weekend: int | None = None,
    master_path: str = DEFAULT_MASTER_PATH,
) -> list[dict]:
    """
    특정 역의 평소 시간대별 평균 이용객 수(승차+하차 합산)를 반환합니다.
    - is_weekend: None(전체 평균), 0(평일 평균), 1(주말 평균)
    """
    df = _get_master_df(master_path)
    sub = df[df["station"] == station]
    if sub.empty:
        return []

    if is_weekend in (0, 1):
        sub = sub[sub["is_weekend"] == is_weekend]

    hourly = (
        sub.groupby("hour", as_index=False)["expected_people"]
        .mean()
        .round()
        .astype({"hour": int, "expected_people": int})
        .sort_values("hour")
    )
    return hourly.rename(columns={"expected_people": "avg_people"}).to_dict(orient="records")

EVENT_MASTER_PATH = str(Path(__file__).resolve().parents[1] / "data/training/master_subway_weather_event.csv")
DEFAULT_BASELINE_PATH = str(Path(__file__).resolve().parents[1] / "models" / "station_baseline.json")
_USUAL_MEDIAN_CACHE: dict[str, int] = {}


def build_station_baseline(
    source_path: str | None = None,
    save_path: str = DEFAULT_BASELINE_PATH,
) -> dict[str, int]:
    """
    마스터 CSV에서 (역, 평일/주말, 시간대)별 이용객 중앙값(median) 기준표를 생성해 JSON으로 저장합니다.
    - 'has_event' 열이 포함된 행사 병합 CSV가 있으면 비행사일(has_event == 0)만 걸러 순수 평상시 기준선을 만듭니다.
    """
    if source_path is None:
        source_path = EVENT_MASTER_PATH if Path(EVENT_MASTER_PATH).exists() else DEFAULT_MASTER_PATH

    df = pd.read_csv(source_path, low_memory=False)
    df = df[~df["station"].isin(EXCLUDE_STATIONS)].copy()
    if "has_event" in df.columns:
        df = df[df["has_event"] == 0]

    grouped = (
        df.groupby(["station", "is_weekend", "hour"])["expected_people"]
        .median()
        .round()
        .astype(int)
    )
    baseline = {f"{s}|{int(w)}|{int(h)}": int(v) for (s, w, h), v in grouped.items()}

    Path(save_path).parent.mkdir(parents=True, exist_ok=True)
    Path(save_path).write_text(json.dumps(baseline, ensure_ascii=False), encoding="utf-8")
    _USUAL_MEDIAN_CACHE.clear()
    _USUAL_MEDIAN_CACHE.update(baseline)
    return baseline


def _get_usual_median_map(
    master_path: str | None = None,
    baseline_path: str = DEFAULT_BASELINE_PATH,
) -> dict[str, int]:
    """평소 이용객 중앙값 딕셔너리를 메모리 -> 경량 JSON -> 마스터 CSV 순으로 로드합니다."""
    if _USUAL_MEDIAN_CACHE:
        return _USUAL_MEDIAN_CACHE

    bp = Path(baseline_path)
    if bp.exists():
        loaded = json.loads(bp.read_text(encoding="utf-8"))
        _USUAL_MEDIAN_CACHE.update({k: int(v) for k, v in loaded.items()})
        return _USUAL_MEDIAN_CACHE

    return build_station_baseline(source_path=master_path, save_path=baseline_path)


def get_usual_people(
    station: str,
    date: str,
    hour: int,
    master_path: str | None = None,
    baseline_path: str = DEFAULT_BASELINE_PATH,
) -> int:
    """특정 역·날짜(평일/주말 구분)·시간대의 평소 이용객 중앙값(승차+하차 합산)을 반환합니다."""
    baseline = _get_usual_median_map(master_path=master_path, baseline_path=baseline_path)
    is_weekend = int(datetime.strptime(date.strip(), "%Y-%m-%d").weekday() >= 5)
    key = f"{station}|{is_weekend}|{int(hour)}"
    if key in baseline:
        return baseline[key]

    suffix = f"|{is_weekend}|{int(hour)}"
    same_hour_vals = [v for k, v in baseline.items() if k.endswith(suffix)]
    return int(round(sum(same_hour_vals) / len(same_hour_vals))) if same_hour_vals else 0

def _get_historical_avg_weather(
    month: int,
    hour: int,
    master_path: str = DEFAULT_MASTER_PATH,
) -> dict:
    """마스터 CSV에서 해당 월·시간대의 평균 날씨를 조회하며, 결과를 메모리에 캐싱합니다."""
    cache_key = (master_path, int(month), int(hour))
    if cache_key in _HISTORICAL_WEATHER_CACHE:
        return _HISTORICAL_WEATHER_CACHE[cache_key].copy()

    df = _get_master_df(master_path)
    month_series = pd.to_datetime(df["date"]).dt.month
    sub = df[(month_series == int(month)) & (df["hour"] == int(hour))]
    if sub.empty:
        sub = df

    result = {
        "temp": round(float(sub["temp"].mean()), 1),
        "rain": round(float(sub["rain"].mean()), 1),
        "wind": round(float(sub["wind"].mean()), 1),
        "humidity": int(round(float(sub["humidity"].mean()))),
        "snow": round(float(sub["snow"].mean()), 1),
        "is_rain_or_snow": int((sub["rain"].mean() > 0) or (sub["snow"].mean() > 0)),
        "source": "historical_avg",
    }
    _HISTORICAL_WEATHER_CACHE[cache_key] = result
    return result.copy()


def get_current_weather(master_path: str = DEFAULT_MASTER_PATH) -> dict:
    """
    서울 현재 날씨를 실시간 조회(Open-Meteo 무료 API, 10분 캐싱)하고, 실패 시 CSV 평균으로 대체합니다.
    """
    now_ts = time.time()
    cached = _CURRENT_WEATHER_CACHE.get("data")
    if cached is not None and (now_ts - float(_CURRENT_WEATHER_CACHE["fetched_at"])) < _CURRENT_TTL_SEC:
        return dict(cached)

    url = (
        "https://api.open-meteo.com/v1/forecast"
        "?latitude=37.5665&longitude=126.9780"
        "&current=temperature_2m,precipitation,wind_speed_10m,relative_humidity_2m,snowfall"
        "&wind_speed_unit=ms"
        "&timezone=Asia%2FSeoul"
    )
    try:
        with urllib.request.urlopen(url, timeout=3) as resp:
            current = json.loads(resp.read().decode("utf-8"))["current"]
            temp = float(current["temperature_2m"])
            rain = float(current["precipitation"])
            wind = float(current["wind_speed_10m"])
            humidity = float(current["relative_humidity_2m"])
            snow = float(current["snowfall"])
            result = {
                "temp": round(temp, 1),
                "rain": round(rain, 1),
                "wind": round(wind, 1),
                "humidity": int(round(humidity)),
                "snow": round(snow, 1),
                "is_rain_or_snow": int(rain > 0 or snow > 0),
                "source": "realtime",
            }
            _CURRENT_WEATHER_CACHE["fetched_at"] = now_ts
            _CURRENT_WEATHER_CACHE["data"] = result
            return result.copy()
    except Exception:
        now = datetime.now()
        return _get_historical_avg_weather(now.month, now.hour, master_path)


def _refresh_forecast_cache() -> dict[str, dict]:
    """Open-Meteo 16일 시간대별 예보를 1회 호출해 전체 시간대 딕셔너리(384시간)로 캐싱합니다."""
    now_ts = time.time()
    hourly_map: dict[str, dict] = _FORECAST_CACHE["hourly_map"]  # type: ignore[assignment]
    if hourly_map and (now_ts - float(_FORECAST_CACHE["fetched_at"])) < _FORECAST_TTL_SEC:
        return hourly_map

    url = (
        "https://api.open-meteo.com/v1/forecast"
        "?latitude=37.5665&longitude=126.9780"
        "&hourly=temperature_2m,precipitation,wind_speed_10m,relative_humidity_2m,snowfall"
        "&wind_speed_unit=ms"
        "&forecast_days=16"
        "&timezone=Asia%2FSeoul"
    )
    with urllib.request.urlopen(url, timeout=4) as resp:
        hourly = json.loads(resp.read().decode("utf-8"))["hourly"]
        times = hourly["time"]
        new_map: dict[str, dict] = {}
        for idx, t_iso in enumerate(times):
            temp = float(hourly["temperature_2m"][idx] or 0.0)
            rain = float(hourly["precipitation"][idx] or 0.0)
            wind = float(hourly["wind_speed_10m"][idx] or 0.0)
            humidity = int(round(float(hourly["relative_humidity_2m"][idx] or 50)))
            snow = float(hourly["snowfall"][idx] or 0.0)
            new_map[t_iso] = {
                "temp": round(temp, 1),
                "rain": round(rain, 1),
                "wind": round(wind, 1),
                "humidity": humidity,
                "snow": round(snow, 1),
                "is_rain_or_snow": int(rain > 0 or snow > 0),
                "source": "open_meteo_forecast",
            }
        _FORECAST_CACHE["fetched_at"] = now_ts
        _FORECAST_CACHE["hourly_map"] = new_map
        return new_map


def get_forecast_weather(
    date: str,
    hour: int,
    master_path: str = DEFAULT_MASTER_PATH,
) -> dict:
    """
    특정 날짜('YYYY-MM-DD')와 시간(0~23)의 서울 예보 날씨를 조회합니다.
    - Open-Meteo 16일 예보는 30분 단위로 메모리에 캐싱되어 역·시간대 반복 호출 시 HTTP 요청 1회만 발생합니다.
    - 예보 기간(16일) 밖의 날짜는 API 요청 없이 즉시 CSV 동월·동시간대 평균으로 반환합니다.
    """
    clean_date = date.strip()
    target_iso = f"{clean_date}T{int(hour):02d}:00"

    try:
        target_day = datetime.strptime(clean_date, "%Y-%m-%d").date()
        today = datetime.now().date()
        in_forecast_window = (today - timedelta(days=1)) <= target_day <= (today + timedelta(days=16))
    except ValueError:
        in_forecast_window = False

    if in_forecast_window:
        try:
            hourly_map = _refresh_forecast_cache()
            if target_iso in hourly_map:
                return hourly_map[target_iso].copy()
        except Exception:
            pass

    target_month = int(clean_date.split("-")[1])
    return _get_historical_avg_weather(target_month, int(hour), master_path)


if __name__ == "__main__":
    df = load_and_merge_data()
    print(f"마스터 데이터 생성 완료: {df.shape} | 결측치: {df.isnull().sum().sum()}개")