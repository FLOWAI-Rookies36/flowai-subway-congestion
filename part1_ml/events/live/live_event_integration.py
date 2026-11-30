"""Part 1: 실서비스 행사 통합, 중복 제거, 역 및 시설 규모 매핑 (A2).
"""
import hashlib
import json
import math
import re
import unicodedata
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path
import pandas as pd

MAX_DISTANCE_M = 1000
GROUP_DISTANCE_M = 600

VENUE_ALIASES = {
    '고척 스카이돔': '고척스카이돔', '잠실 야구장': '잠실야구장',
    '서울 월드컵경기장': '서울월드컵경기장', '서울 월드컵 경기장': '서울월드컵경기장',
    '올림픽공원 KSPO DOME': 'KSPO DOME', '올림픽공원 체조경기장': 'KSPO DOME',
    '올림픽공원 올림픽홀': '올림픽홀', '올림픽공원 SK핸드볼경기장': '올림픽핸드볼경기장',
    'SK올림픽핸드볼경기장': '올림픽핸드볼경기장', '티켓링크 라이브 아레나': '올림픽핸드볼경기장',
}
CORE = ['event_name','event_type','start_date','end_date','start_time','end_time','ends_next_day','venue_name','latitude','longitude','source','source_url','schedule_method','review_required']

def normalize_name(value):
    if pd.isna(value):
        return ''
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', str(value)).casefold())

def normalize_time(value):
    if pd.isna(value):
        return pd.NA
    match = re.fullmatch(r'(\d{1,2}):([0-5]\d)(?::([0-5]\d))?', str(value).strip())
    if not match or int(match[1]) > 23:
        return pd.NA
    return f'{int(match[1]):02d}:{match[2]}:{match[3] or "00"}'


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


def text(value):
    return '' if pd.isna(value) else str(value).strip()


# 장소 자체를 특정할 수 없는 표현만 제외한다. "일대" 단독은 제외하지 않는다.
UNKNOWN_VENUE = re.compile(
    r'(?:공연|행사|회차|일정|프로그램|장소|일자|날짜)\s*(?:별|마다)\s*(?:상이|다름|다르)|'
    r'(?:장소|공연장|행사장)\s*(?:미정|미확정|추후\s*공지|별도\s*공지)|'
    r'^(?:미정|미확정|추후\s*공지|별도\s*공지|상이|미상|없음|[-–—]+|'
    r'서울(?:시|특별시)?\s*(?:전역|일대|곳곳|일원)|서울시내|온라인)$', re.I)


def venue_parts(venue):
    """괄호 속 주소/층수의 쉼표를 장소 구분자로 오인하지 않는다."""
    value = unicodedata.normalize('NFKC', text(venue))
    depth = 0
    outside = []
    for char in value:
        if char == '(':
            depth += 1
        elif char == ')':
            depth = max(0, depth - 1)
        elif depth == 0:
            outside.append(char)
    return [part.strip() for part in re.split(r'[,/|;]|\s+및\s+|\s+그리고\s+', ''.join(outside)) if part.strip()]


def guarded_mapping(row, venues, stations):
    """기존 매핑 기준을 유지하고 명백히 모호한 장소만 보류한다."""
    venue = text(row.venue_name)
    normalized = unicodedata.normalize('NFKC', venue)
    if not normalized or UNKNOWN_VENUE.search(normalized):
        return empty_result('장소 검증', '제외', '행사 장소 미확정 또는 불명확')
    # 시설 표에 정확히 등록된 전체 장소명은 복수 장소로 오인하지 않는다.
    exact = venues.get(venue_key(venue))
    parts = venue_parts(venue)
    if len(parts) > 1 and exact is None:
        # 기존 학습용 규칙과 동일: 모든 시설이 같은 지정역일 때만 허용.
        canonical = [VENUE_ALIASES.get(part, part) for part in parts]
        result = map_facility('|'.join(canonical), venues)
        if result is None:
            return empty_result('장소 검증', '제외', '복수 장소: 동일 역 여부 또는 개별 장소 좌표 확인 필요')
        return result
    # 문화행사는 기존대로 좌표 우선, 나머지는 시설 표 우선.
    result = None
    if row.source_file != 'culture_events.csv':
        result = map_facility(venue, venues)
    if result is None:
        result = map_coordinates(row.latitude, row.longitude, stations)
    # 좌표와 검증된 시설 표가 명백히 충돌하는 문화행사만 보류.
    # 가까운 다른 역이 최근접이라는 이유만으로는 기존 매핑을 바꾸지 않는다.
    if row.source_file == 'culture_events.csv' and exact is not None and valid_coords(row.latitude, row.longitude):
        target = text(exact['station'])
        aliases = {'뚝섬유원지': '자양'}
        target = aliases.get(target, target)
        distances = [hav((row.latitude, row.longitude), (st['lat'], st['lon']))
                     for st in stations if aliases.get(st['name'], st['name']) == target]
        if distances and min(distances) >= MAX_DISTANCE_M:
            return empty_result('장소 검증', '제외', '원본 좌표와 검증 시설 지정역 거리 1km 이상: 확인 필요')
    return result


def _read_capacity_csv(path):
    # 엑셀에서 저장한 CP949 파일도 읽는다.
    try:
        return pd.read_csv(path, encoding='utf-8-sig')
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding='cp949')


def _load_capacity_table(path):
    cap = _read_capacity_csv(path)
    required = {'venue_name', 'capacity'}
    if missing := required - set(cap.columns):
        raise ValueError(f'시설 규모 필수 컬럼 누락: {sorted(missing)}')
    cap['venue_name'] = cap['venue_name'].map(text)
    if cap['venue_name'].eq('').any() or cap['venue_name'].duplicated().any():
        raise ValueError('시설 수용 인원 표의 빈 시설명 또는 중복 시설명 확인 필요')
    cap['capacity'] = pd.to_numeric(cap['capacity'], errors='coerce')
    cap['capacity'] = cap['capacity'].where(cap['capacity'].gt(0) & cap['capacity'].lt(float('inf')))
    return cap.set_index('venue_name')


def load_capacity(path):
    return _load_capacity_table(path)['capacity']



MAPPING_COLUMNS = list(empty_result('', '', '').keys())
SOURCE_PRIORITY = {'olympic_events.csv': 0, 'stadium_events.csv': 1,
                   'culture_events.csv': 2, 'sisul_events.csv': 3}


def reference_directory(data_dir=None):
    """data_dir은 저장소의 data 폴더. 기본값은 상위 폴더에서 탐색."""
    if data_dir is not None:
        ref = Path(data_dir) / 'events' / 'reference'
    else:
        candidates = [parent / 'data/events/reference' for parent in Path(__file__).resolve().parents]
        ref = next((x for x in candidates if x.is_dir()), candidates[0])
    for name in ('venue_station_map.csv', 'stations.json', 'venue_capacity.csv'):
        if not (ref / name).is_file():
            raise FileNotFoundError(f'참조 파일 없음: {ref / name}')
    return ref


def _flag(value):
    return text(value).lower() in {'true', '1', '1.0'}


def _join(values):
    return ' | '.join(dict.fromkeys(text(v) for v in values if text(v)))


def _event_id(row):
    # 회차가 다르면 다른 ID. 2025년 학습용 EVT 번호와 충돌하지 않음.
    parts = [row.get(c) for c in ('source_file', 'original_event_id', 'event_name',
                                  'venue_name', 'start_date', 'end_date', 'start_time',
                                  'end_time', 'ends_next_day')]
    return 'LIVE_' + hashlib.sha256(json.dumps([text(v) for v in parts], ensure_ascii=False).encode()).hexdigest()[:24]


def integrate_live_events(*frames, data_dir=None):
    """전처리된 DataFrame들을 받아 통합된 행사 DataFrame 반환.
    원본에 없는 행사 시간·관객 수를 생성하지 않는다.
    """
    if not frames:
        raise ValueError('전처리 DataFrame을 전달하세요.')
    df = pd.concat(frames, ignore_index=True).copy()
    for col in CORE + ['source_file', 'original_event_id', 'event_time_raw',
                       'session_date_known', 'end_time_source']:
        if col not in df:
            df[col] = pd.NA
    for col in ('event_name', 'venue_name', 'event_type', 'source_file'):
        df[col] = df[col].map(text)
    df['venue_name_original'] = df['venue_name']
    df['venue_name'] = df['venue_name'].replace(VENUE_ALIASES)
    for col in ('start_date', 'end_date'):
        df[col] = pd.to_datetime(df[col], errors='coerce').dt.strftime('%Y-%m-%d')
    for col in ('start_time', 'end_time'):
        df[col] = df[col].map(normalize_time)
    for col in ('latitude', 'longitude'):
        df[col] = pd.to_numeric(df[col], errors='coerce')
    df['ends_next_day'] = df['ends_next_day'].map(_flag).astype(int)
    df['review_required'] = df['review_required'].map(lambda v: True if pd.isna(v) else _flag(v))
    df['duplicate_review'] = False
    df['merged_sources'] = df['source'].map(text)
    df['merged_source_urls'] = df['source_url'].map(text)
    df['merged_source_records'] = df.apply(lambda r: text(r.source_file)+':'+text(r.original_event_id), axis=1) if len(df) else pd.Series(dtype=object)
    df['integration_note'] = ''
    df['_name'] = df.event_name.map(normalize_name)
    df['_venue'] = df.venue_name.map(normalize_name)
    # 동일 원본/회차의 반복 수집만 제거. 서로 다른 원본 ID는 보존.
    exact = ['source_file', 'original_event_id', '_name', '_venue', 'event_type',
             'start_date', 'end_date', 'start_time', 'end_time', 'ends_next_day', 'event_time_raw']
    df = df.drop_duplicates(exact).copy()
    # 출처 간 이름·장소·날짜·시작시간이 일치하고 종료시간 충돌이 없을 때만 병합.
    keys = ['_name', '_venue', 'event_type', 'start_date', 'end_date', 'start_time']
    eligible = df[df.start_time.notna() & df.start_date.notna() & df.end_date.notna()
                  & df['_name'].ne('') & df['_venue'].ne('') & df.schedule_method.ne('unresolved').fillna(False)]
    removed = set()
    for _, g in eligible.groupby(keys, dropna=False):
        if len(g) < 2:
            continue
        if (g.source_file.nunique() != len(g) or g.end_time.nunique() > 1
                or g.loc[g.end_time.notna(), 'ends_next_day'].nunique() > 1):
            df.loc[g.index, 'duplicate_review'] = True
            continue
        keep = min(g.index, key=lambda k: (pd.isna(df.at[k, 'end_time']),
                    bool(df.at[k, 'review_required']), SOURCE_PRIORITY.get(df.at[k, 'source_file'], 99)))
        for other in g.index:
            if other == keep:
                continue
            # 좌표는 한 쌍으로 보완. 혼합 좌표를 만들지 않음.
            if not valid_coords(df.at[keep, 'latitude'], df.at[keep, 'longitude']) and valid_coords(df.at[other, 'latitude'], df.at[other, 'longitude']):
                df.loc[keep, ['latitude', 'longitude']] = df.loc[other, ['latitude', 'longitude']].values
            for col in ('merged_sources', 'merged_source_urls', 'merged_source_records'):
                df.at[keep, col] = _join([df.at[keep, col], df.at[other, col]])
            df.at[keep, 'review_required'] |= df.at[other, 'review_required']
            df.at[keep, 'integration_note'] = '출처 간 정확 일치 회차 병합'
            removed.add(other)
    df = df.drop(index=list(removed)).copy()
    # 유사명 또는 동일 장소/일정 중 불확실한 중복은 제거하지 않고 표시.
    for _, g in df[df['_venue'].ne('') & df.start_date.notna() & df.end_date.notna()].groupby('_venue'):
        for a, b in combinations(g.index, 2):
            x, y = df.loc[a], df.loc[b]
            if x.end_date < y.start_date or y.end_date < x.start_date:
                continue
            if pd.notna(x.start_time) and pd.notna(y.start_time) and x.start_time != y.start_time:
                continue  # 다른 시작 시간의 회차 보존
            if x['_name'] and y['_name'] and SequenceMatcher(None, x['_name'], y['_name'], autojunk=False).ratio() >= 0.8:
                df.loc[[a,b], 'duplicate_review'] = True
    df['review_required'] |= df['duplicate_review']
    df = df.drop(columns=['_name', '_venue']).reset_index(drop=True)
    df['event_id'] = df.apply(_event_id, axis=1) if len(df) else pd.Series(dtype=object)
    # 동일 ID에 서로 다른 원문이 있는 경우도 잃지 않도록 구분.
    if df.event_id.duplicated().any():
        seq = df.groupby('event_id').cumcount()
        mask = df.event_id.duplicated(keep=False)
        df.loc[mask, 'event_id'] += '_' + seq[mask].astype(str)
    print('\n[행사 통합 및 역 매핑 결과]')
    print(f'통합 전: {sum(len(x) for x in frames)}행 / 통합 후: {len(df)}행')
    if df.empty:
        print('역 매핑 대상: 0행')
        for col in MAPPING_COLUMNS + ['venue_capacity', 'expected_visitors_daily', 'visitor_method',
                                       'capacity_known', 'visitors_known', 'scale_known',
                                       'capacity_capacity_type', 'capacity_source_url', 'capacity_note']:
            df[col] = pd.Series(dtype=object)
        return df
    ref = reference_directory(data_dir)
    venues = load_venues(ref / 'venue_station_map.csv')
    stations = load_stations(ref / 'stations.json')
    mapping = [guarded_mapping(row, venues, stations) for row in df.itertuples(index=False)]
    df = pd.concat([df, pd.DataFrame(mapping, index=df.index)], axis=1)
    df['station'] = df['station'].replace({'뚝섬유원지': '자양'})
    cap = _load_capacity_table(ref / 'venue_capacity.csv')
    venue_names = df['venue_name'].map(text)
    df['venue_capacity'] = venue_names.map(cap['capacity'])
    for col in ('capacity_type', 'source_url', 'note'):
        df['capacity_' + col] = venue_names.map(cap[col]) if col in cap else pd.NA
    # 과거 특정 행사 방문객 추정치는 미래 행사에 자동 재사용하지 않는다.
    if 'expected_visitors_daily' not in df:
        df['expected_visitors_daily'] = float('nan')
    df['expected_visitors_daily'] = pd.to_numeric(df['expected_visitors_daily'], errors='coerce')
    df['expected_visitors_daily'] = df['expected_visitors_daily'].where(df['expected_visitors_daily'].gt(0) & df['expected_visitors_daily'].lt(float('inf')))
    if 'visitor_method' not in df:
        df['visitor_method'] = pd.NA
    # 근거가 있는 일평균 방문객만 허용 (추가 입력은 에이전트 담당자가 결정).
    df.loc[df['visitor_method'].map(text).eq(''), 'expected_visitors_daily'] = float('nan')
    df['capacity_known'] = df.venue_capacity.notna().astype(int)
    df['visitors_known'] = df.expected_visitors_daily.notna().astype(int)
    df['scale_known'] = (df.capacity_known.eq(1) | df.visitors_known.eq(1)).astype(int)
    df['review_required'] |= df.mapping_status.ne('완료')
    print('[역 매핑 상태별 건수]')
    print(df.mapping_status.value_counts().to_string())
    excluded = df.loc[df.mapping_status.ne('완료'), 'mapping_note']
    if not excluded.empty:
        print('[역 매핑 제외 사유]')
        print(excluded.value_counts().to_string())
    return df


if __name__ == '__main__':
    if __package__:
        from .live_culture_collection import collect_culture_events
        from .live_stadium_collection import collect_stadium_events
        from .live_olympic_collection import collect_olympic_events
        from .live_sisul_collection import collect_sisul_events
        from .live_event_preprocessing import preprocess_culture, preprocess_stadium, preprocess_olympic, preprocess_sisul
    else:
        from live_culture_collection import collect_culture_events
        from live_stadium_collection import collect_stadium_events
        from live_olympic_collection import collect_olympic_events
        from live_sisul_collection import collect_sisul_events
        from live_event_preprocessing import preprocess_culture, preprocess_stadium, preprocess_olympic, preprocess_sisul
    # 단독 테스트에서만 수집 호출. import 시 네트워크 요청 없음.
    target = input('조회 날짜(YYYY-MM-DD): ').strip()
    frames = [prep(collect(target), target) for collect, prep in [
        (collect_culture_events, preprocess_culture), (collect_stadium_events, preprocess_stadium),
        (collect_olympic_events, preprocess_olympic), (collect_sisul_events, preprocess_sisul)]]
    result = integrate_live_events(*frames)
    print(result[['event_name','start_date','start_time','station','mapping_status','venue_capacity','duplicate_review','review_required','mapping_note']].to_string(index=False))
