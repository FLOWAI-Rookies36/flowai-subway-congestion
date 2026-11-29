# station_utils.py
import pandas as pd
from pathlib import Path

# 프로젝트 루트 경로
BASE_DIR = Path(__file__).resolve().parent.parent

# CSV 파일 경로
CSV_PATH = BASE_DIR / 'data/training/master_subway_weather_event.csv'

# 지원 가능한 지하철역 목록 추출
df = pd.read_csv(CSV_PATH, usecols=['station'])
supported_stations = set(df['station'].dropna().unique())


# 역명 정규화 함수
def normalize_station(station):
    station = station.strip()

    if station in supported_stations:
        return station

    if station + '역' in supported_stations:
        return station + '역'

    if station.endswith('역'):
        return station[:-1]

    return station


# 지원 역 검증 함수
def validate_station(station):
    station = normalize_station(station)
    return station in supported_stations