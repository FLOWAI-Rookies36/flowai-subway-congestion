# station_utils.py
# 혼잡도 예측 지원 역 목록 (B1·B2 공통)
#
# 역 목록은 GitHub에 함께 올라가는 작은 파일(data/supported_stations.csv, 241개 역)에서 읽는다.
# 이 파일이 없을 때만 큰 학습 데이터에서 역 이름을 뽑아 쓴다.
#   - data/training/master_subway_weather_event.csv : 용량이 커서 GitHub에 없음 (각자 생성)
#   - data/subway_weather/master_subway_weather.csv : GitHub에 있음
# 역 목록 다시 만들기: python -m part2_agent.station_utils

import pandas as pd
from pathlib import Path

# 프로젝트 루트 경로
BASE_DIR = Path(__file__).resolve().parent.parent

STATION_LIST_PATH = BASE_DIR / 'data/supported_stations.csv'
FALLBACK_PATHS = [
    BASE_DIR / 'data/training/master_subway_weather_event.csv',
    BASE_DIR / 'data/subway_weather/master_subway_weather.csv',
]


def load_supported_stations():
    """지원 역 목록을 읽는다. 작은 역 목록 파일을 먼저 쓰고, 없으면 큰 데이터에서 뽑는다."""
    if STATION_LIST_PATH.exists():
        df = pd.read_csv(STATION_LIST_PATH)
        return set(df['station'].dropna().astype(str).str.strip().unique())

    for path in FALLBACK_PATHS:
        if path.exists():
            df = pd.read_csv(path, usecols=['station'])
            return set(df['station'].dropna().astype(str).str.strip().unique())

    raise FileNotFoundError(
        '지원 역 목록을 찾을 수 없어요. data/supported_stations.csv 가 있는지 확인하세요.'
    )


# 지원 가능한 지하철역 목록
supported_stations = load_supported_stations()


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


# 역 목록 파일 다시 만들기 (데이터가 바뀌었을 때만)
if __name__ == '__main__':
    stations = set()
    for path in FALLBACK_PATHS:
        if path.exists():
            df = pd.read_csv(path, usecols=['station'])
            stations = set(df['station'].dropna().astype(str).str.strip().unique())
            break
    pd.DataFrame({'station': sorted(stations)}).to_csv(
        STATION_LIST_PATH, index=False, encoding='utf-8-sig'
    )
    print('저장:', STATION_LIST_PATH, '/ 역 개수:', len(stations))
