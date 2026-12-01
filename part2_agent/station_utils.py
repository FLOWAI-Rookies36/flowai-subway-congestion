# station_utils.py
from part1_ml.data_loader import get_supported_stations

# 지원 가능한 지하철역 목록 추출
supported_stations = set(get_supported_stations())


# 역명 정규화 함수
def normalize_station(station):
    station = station.strip().replace(" ", "")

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