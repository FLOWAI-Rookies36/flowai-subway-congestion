"""Part 1: 통합 행사 데이터 지하철역 매핑 (담당: A2, 도와주신 분 : 이시현님)
"""
import json
import math
import re
import unicodedata
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parents[3]
MAX_DISTANCE_M = 1000
GROUP_DISTANCE_M = 600


def venue_key(value):
    if pd.isna(value):
        return ''
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(value)).casefold())


def hav(a, b):
    # 시현님의 하버사인 공식을 미터 단위로 변환
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 12742000 * math.asin(math.sqrt(min(1, max(0, h))))


def valid_coords(lat, lon):
    return (pd.notna(lat) and pd.notna(lon)
            and -90 <= lat <= 90 and -180 <= lon <= 180
            and (lat, lon) != (0, 0))


def join_values(values):
    return '|'.join(dict.fromkeys(str(v).strip() for v in values
                                  if pd.notna(v) and str(v).strip())) or pd.NA


def load_stations(path):
    # 원본 역사 좌표 사용: 환승역 평균 좌표로 바꾸지 않음
    st = pd.DataFrame(json.loads(path.read_text(encoding='utf-8-sig')))
    required = {'name', 'line', 'lat', 'lon'}
    if not required.issubset(st.columns):
        raise ValueError(f'역 정보 필수 컬럼 누락: {required - set(st.columns)}')
    for col in ['lat', 'lon']:
        st[col] = pd.to_numeric(st[col], errors='coerce')
    st['name'] = st['name'].astype('string').str.strip()
    st = st[st.name.notna() & st.name.ne('') & st.lat.between(33, 39)
            & st.lon.between(124, 132)].copy()
    if st.empty:
        raise ValueError('유효한 역사 좌표가 없습니다.')
    # ID의 실제 필드가 확인된 경우만 사용 (임의 생성하지 않음)
    if 'station_id' not in st:
        st['station_id'] = pd.NA
        print('안내: stations.json에 station_id가 없어 좌표 매핑 ID는 비워 둡니다.')
    return st.sort_values(['name', 'line', 'lat', 'lon']).to_dict('records')


def load_venues(path):
    table = pd.read_csv(path, encoding='utf-8-sig', dtype={'station_id': 'string'})
    required = {'venue_name', 'station', 'line', 'station_id', 'distance_m', 'source', 'note'}
    if not required.issubset(table.columns):
        raise ValueError(f'시설 표 필수 컬럼 누락: {required - set(table.columns)}')
    table['_key'] = table.venue_name.map(venue_key)
    if table['_key'].duplicated().any() or table.station.isna().any():
        raise ValueError('시설 표에 중복 시설명 또는 역명 결측치가 있습니다.')
    return table.set_index('_key').to_dict('index')


def empty_result(method, status, note):
    return dict(station=pd.NA, line=pd.NA, station_id=pd.NA, distance_m=pd.NA,
                mapping_method=method, mapping_status=status, candidates=pd.NA,
                mapping_note=note, mapping_source=pd.NA)


def map_facility(venue, table):
    # 복수 시설은 모든 시설이 같은 역에 연결될 때만 매핑
    parts = str(venue).split('|')
    matches = [table.get(venue_key(part)) for part in parts]
    if any(m is None for m in matches):
        return None
    if len({m['station'] for m in matches}) != 1:
        return None
    m = matches[0]
    note = '여러 시설 표기, 모두 같은 역' if len(matches) > 1 else ''
    notes = join_values([note] + [r['note'] for r in matches])
    return dict(station=m['station'], line=m['line'], station_id=m['station_id'],
                distance_m=m['distance_m'] if len(matches) == 1 else pd.NA,
                mapping_method='시설 표', mapping_status='완료', candidates=pd.NA,
                mapping_note=notes, mapping_source=join_values(r['source'] for r in matches))


def map_coordinates(lat, lon, stations):
    if not valid_coords(lat, lon):
        return empty_result('좌표 최근접', '제외', '유효한 행사장 좌표 없음')
    # 같은 역명은 가장 가까운 실제 역사 좌표로 대표
    ranked = sorted(((hav((lat, lon), (s['lat'], s['lon'])), s) for s in stations),
                    key=lambda x: x[0])
    by_name = {}
    for distance, station in ranked:
        by_name.setdefault(station['name'], (distance, station))
    top = list(by_name.values())[:3]
    distance, nearest = top[0]
    # 인접한 같은 이름의 역사만 호선 정보에 포함
    local = [s for s in stations if s['name'] == nearest['name']
             and hav((s['lat'], s['lon']), (nearest['lat'], nearest['lon'])) <= GROUP_DISTANCE_M]
    result = dict(station=nearest['name'], line=join_values(s['line'] for s in local),
                  station_id=join_values(s['station_id'] for s in local),
                  distance_m=round(distance, 1), mapping_method='좌표 최근접',
                  mapping_status='완료',
                  candidates=' / '.join(f"{s['name']}({s['line']}) {d:.0f}m" for d, s in top),
                  mapping_note='대표 좌표 기준 직선거리', mapping_source='stations.json')
    # 반올림 전 거리로 1km 기준 판정. 제외 행에는 학습용 역명을 부여하지 않음
    if distance >= MAX_DISTANCE_M:
        result.update(station=pd.NA, line=pd.NA, station_id=pd.NA,
                      mapping_status='제외', mapping_note='최근접 역 직선거리 1km 이상')
    return result


def map_events(data_dir=BASE_DIR / 'data', events=None):
    """행사 출처에 따라 검증된 시설 표 또는 역사 좌표로 역을 매핑한다."""
    reference_dir = Path(data_dir) / 'events' / 'reference'
    if events is None:
        raise ValueError('event_integration.py를 먼저 실행하세요.')
    events = events.copy()
    required = {'event_id', 'venue_name', 'latitude', 'longitude', 'source_file'}
    if not required.issubset(events.columns):
        raise ValueError(f'통합 데이터 필수 컬럼 누락: {required - set(events.columns)}')
    if not events.event_id.is_unique or events.event_id.isna().any():
        raise ValueError('통합 행사 ID가 비어 있거나 중복됩니다.')
    for col in ['latitude', 'longitude']:
        events[col] = pd.to_numeric(events[col], errors='coerce')
    venues = load_venues(reference_dir / 'venue_station_map.csv')
    stations = load_stations(reference_dir / 'stations.json')
    results = []
    # 1. 문화행사는 기존 기준대로 대표 좌표 매핑
    # 2. 나머지는 검증된 시설 표 우선, 표에 없으면 좌표로 매핑
    for row in events.itertuples(index=False):
        result = None
        if row.source_file != 'culture_events.csv':
            result = map_facility(row.venue_name, venues)
        if result is None:
            result = map_coordinates(row.latitude, row.longitude, stations)
        results.append(result)
    mapping = pd.DataFrame(results, index=events.index)
    out = pd.concat([events, mapping], axis=1)
    assert len(out) == len(events) and out.event_id.is_unique
    assert out.loc[out.mapping_status.eq('완료'), 'station'].notna().all()
    assert out.loc[out.mapping_status.eq('제외'), 'station'].isna().all()

    print('\n[매핑 결과]')
    print('전체 행사:', len(out))
    print(out.mapping_status.value_counts().to_string())
    print('\n[출처별 매핑 현황]')
    print(pd.crosstab(out.source_file, out.mapping_status).to_string())
    print('\n[매핑 방식별 건수]')
    print(out.mapping_method.value_counts().to_string())
    print('\n[매핑 제외 사유]')
    print(out.loc[out.mapping_status.eq('제외'), 'mapping_note'].value_counts().to_string())
    print('\n[역별 행사 건수 상위 10개]')
    print(out.station.value_counts().head(10).to_string())
    # 지정역이 역사 마스터에 없는 경우 확인용 경고 (기존 지정역을 임의 수정하지 않음)
    unknown = set(out.station.dropna()) - {s['name'] for s in stations}
    if unknown:
        print('\n[역명 확인 필요]', sorted(unknown))
    return out


def text(value):
    return '' if pd.isna(value) else str(value).strip()


def _read_capacity_csv(path):
    # 엑셀에서 저장한 CP949 파일도 읽는다.
    try:
        return pd.read_csv(path, encoding='utf-8-sig')
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding='cp949')


def load_capacity(path):
    cap = _read_capacity_csv(path)
    required = {'venue_name', 'capacity'}
    if missing := required - set(cap.columns):
        raise ValueError(f'시설 규모 필수 컬럼 누락: {sorted(missing)}')
    cap['venue_name'] = cap['venue_name'].map(text)
    if cap['venue_name'].eq('').any() or cap['venue_name'].duplicated().any():
        raise ValueError('시설 수용 인원 표의 빈 시설명 또는 중복 시설명 확인 필요')
    cap['capacity'] = pd.to_numeric(cap['capacity'], errors='coerce')
    cap['capacity'] = cap['capacity'].where(cap['capacity'].gt(0) & cap['capacity'].lt(float('inf')))
    return cap.set_index('venue_name')['capacity']


# 기존 조사 결과: 원본 출처/행/행사명/기간/장소가 일치할 때만 적용.
# 이전 회차 자료 기반 추정치이며 실제 관람객 수가 아님.
VISITOR_REFERENCES = [{'event_id': 'EVT00558',
  'visitors': 3103.45,
  'visitor_unit': 'per_day',
  'operating_days': '',
  'scale_method': 'historical_estimate',
  'source_date': '2025-06-19',
  'source_url': 'https://www.yna.co.kr/view/AKR20250618139100004',
  'note': '이전 운영 145회 45만명 / 145; 회당 평균을 운영일 평균으로 근사. 재개일 원본과 보도 차이 확인 필요.',
  'source_file': 'culture_events.csv',
  'source_row': 210,
  'event_name': '2025 K-FOOD 페스티벌 [넉넉]',
  'start_date': '2025-06-20',
  'end_date': '2026-01-04',
  'venue_name': '광화문광장 옆 세종로공원(광화문역, 경복궁역 인근)'},
 {'event_id': 'EVT00008',
  'visitors': 124705.88,
  'visitor_unit': 'per_day',
  'operating_days': '',
  'scale_method': 'historical_estimate',
  'source_date': '2024-01-02',
  'source_url': 'https://www.sto.or.kr/press/관광자원개발팀-서울빛초롱축제와-광화문광장-마켓--풍성하고-다양한-즐길거리로-새해맞이-재단장_/14262',
  'note': '2023.12.15~31 17일 212만명. 이전 회차 일부 기간 평균이며 장소 변경 및 연말 편향 주의.',
  'source_file': 'culture_events.csv',
  'source_row': 7,
  'event_name': '[서울관광재단] 2024 서울빛초롱축제',
  'start_date': '2024-12-13',
  'end_date': '2025-01-31',
  'venue_name': '청계천(청계광장~삼일교)'},
 {'event_id': 'EVT01251',
  'visitors': 66938.78,
  'visitor_unit': 'per_day',
  'operating_days': '',
  'scale_method': 'historical_estimate',
  'source_date': '2025-02-05',
  'source_url': 'https://www.yna.co.kr/view/AKR20250205059000004',
  'note': '2024 회차 49일 328만명. 2025 청계천·우이천 합산 예상 규모의 대리지표이며 역별 배분 아님.',
  'source_file': 'culture_events.csv',
  'source_row': 520,
  'event_name': '2025 서울빛초롱축제',
  'start_date': '2025-12-12',
  'end_date': '2026-01-18',
  'venue_name': '청계천 일대(청계광장 ~ 삼일교) / 우이천 일대(우이교 ~ 수유교)'},
 {'event_id': 'EVT00358',
  'visitors': 100000.0,
  'visitor_unit': 'per_day',
  'operating_days': '',
  'scale_method': 'historical_estimate',
  'source_date': '2025-05-01',
  'source_url': 'https://global.seoul.go.kr/web/news/pres/bordContDetail.do?brd_no=6&lang=ko&mode=W&post_no=33F99BBDAD30008AE063C0A8A023B844',
  'note': '서울시 개막 전 보도자료: 2024 상하반기 회당 약 10만명. 2025 장소 확대 및 회차별 변동 주의.',
  'source_file': 'culture_events.csv',
  'source_row': 136,
  'event_name': '[미래한강본부] 2025 차없는 잠수교 뚜벅뚜벅 축제(상반기)',
  'start_date': '2025-05-04',
  'end_date': '2025-06-22',
  'venue_name': '잠수교 및 반포한강공원 일대'},
 {'event_id': 'EVT00010',
  'visitors': 51264.0,
  'visitor_unit': 'per_day',
  'operating_days': '',
  'scale_method': 'historical_estimate',
  'source_date': '2024-01-31',
  'source_url': 'https://www.yna.co.kr/amp/view/AKR20240131068000004',
  'note': '2023 서울라이트 광화문 서울시 발표 일평균 51264명 사용(기사 총계와 일평균 산술 차이 있음).',
  'source_file': 'culture_events.csv',
  'source_row': 9,
  'event_name': '2024 서울라이트 광화문',
  'start_date': '2024-12-13',
  'end_date': '2025-01-05',
  'venue_name': '서울 광화문 일대'},
 {'event_id': 'EVT00007',
  'visitors': 57647.06,
  'visitor_unit': 'per_day',
  'operating_days': '',
  'scale_method': 'historical_estimate',
  'source_date': '2024-01-02',
  'source_url': 'https://www.sto.or.kr/press/관광자원개발팀-서울빛초롱축제와-광화문광장-마켓--풍성하고-다양한-즐길거리로-새해맞이-재단장_/14262',
  'note': '2023 광화문 마켓 12.15~31 17일 98만명. 연말 일부 기간 평균.',
  'source_file': 'culture_events.csv',
  'source_row': 6,
  'event_name': '[서울관광재단] 2024 광화문 마켓',
  'start_date': '2024-12-13',
  'end_date': '2025-01-05',
  'venue_name': '광화문광장, 세종로공원'}]


def enrich_scale(df, capacity_path):
    df = df.copy()
    capacity = load_capacity(capacity_path)
    df['venue_capacity'] = df['venue_name'].map(text).map(capacity)
    cap = _read_capacity_csv(capacity_path)
    cap['venue_name'] = cap['venue_name'].map(text)
    cap = cap.set_index('venue_name')
    for col in ['capacity_type', 'source_url', 'note']:
        df['capacity_' + col] = df['venue_name'].map(text).map(cap[col]) if col in cap else pd.NA
    df['expected_visitors_daily'] = float('nan')
    for col in ['visitor_method', 'visitor_source_date', 'visitor_source_url', 'visitor_note']:
        df[col] = pd.Series(pd.NA, index=df.index, dtype='string')
    for ref in VISITOR_REFERENCES:
        mask = pd.Series(True, index=df.index)
        for col in ['source_file', 'event_name', 'start_date', 'end_date', 'venue_name']:
            mask &= df[col].map(text).eq(str(ref[col]))
        mask &= pd.to_numeric(df['source_row'], errors='coerce').eq(ref['source_row'])
        if mask.sum() != 1:
            raise ValueError(f"규모 근거 연결 실패: {ref['event_name']} (원본 변경 확인)")
        if pd.Timestamp(ref['source_date']) >= pd.Timestamp(ref['start_date']):
            raise ValueError('행사 시작 전 공개된 자료만 사용합니다.')
        if ref['visitor_unit'] != 'per_day' or not 0 < float(ref['visitors']) < float('inf'):
            raise ValueError('일평균 방문객 근거 확인 필요')
        df.loc[mask, 'expected_visitors_daily'] = float(ref['visitors'])
        for dest, src in [('visitor_method','scale_method'), ('visitor_source_date','source_date'), ('visitor_source_url','source_url'), ('visitor_note','note')]:
            df.loc[mask, dest] = ref[src]
    df['capacity_known'] = df['venue_capacity'].notna().astype(int)
    df['visitors_known'] = df['expected_visitors_daily'].notna().astype(int)
    df['scale_known'] = (df['capacity_known'].eq(1) | df['visitors_known'].eq(1)).astype(int)
    return df


if __name__ == '__main__':
    print('event_integration.py를 실행하면 역 매핑과 규모 정보 병합이 함께 수행됩니다.')
