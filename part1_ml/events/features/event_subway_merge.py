"""Part 1: 행사 피처와 시간대별 승하차·기상 데이터 병합 (담당: A2)."""

from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parents[3]
DATA_DIR = BASE_DIR / 'data'
KEYS = ['date', 'station', 'hour']
STATION_ALIASES = {'뚝섬유원지': '자양'}
ZERO_COLS = ['has_event', 'event_count', 'scale_known', 'capacity_known',
             'visitors_known', 'scale_unknown_event_count', 'is_before_event',
             'is_during_event', 'is_after_event', 'end_time_estimated']
TRACE_COLS = ['event_ids', 'event_names', 'venue_names', 'event_start_times', 'event_end_times']


def normalize_keys(df):
    df['date'] = pd.to_datetime(df['date'], format='%Y-%m-%d', errors='raise').dt.strftime('%Y-%m-%d')
    df['station'] = df['station'].astype('string').str.strip()
    hour = pd.to_numeric(df['hour'], errors='raise')
    if (
        df[KEYS].isna().any().any()
        or df['station'].eq('').any()
        or hour.isna().any()
        or not hour.between(0, 23).all()
        or not hour.mod(1).eq(0).all()
    ):
        raise ValueError('병합 키 결측 또는 형식 오류')
    df['hour'] = hour.astype(int)
    return df


def _fill_non_event_rows(df, no_event):
    """행사와 연결되지 않은 행에만 피처 기본값을 채운다."""
    for col in ZERO_COLS:
        df.loc[no_event, col] = 0
        df[col] = df[col].astype(int)
    for col in ['event_capacity', 'expected_visitors_daily', 'event_duration_minutes']:
        df.loc[no_event, col] = 0
    for col in ['event_type', 'event_scale', 'scale_method']:
        df.loc[no_event, col] = '없음'
    for col in TRACE_COLS:
        df.loc[no_event, col] = '[]'


def main(data_dir=DATA_DIR, save=True):
    data_dir = Path(data_dir)
    master_path = data_dir / 'subway_weather' / 'master_subway_weather.csv'
    event_path = data_dir / 'events/final/event_features_2025.csv'
    output_path = data_dir / 'training/master_subway_weather_event.csv'
    master_keys = normalize_keys(pd.read_csv(master_path, usecols=KEYS))
    events = normalize_keys(pd.read_csv(event_path))
    if master_keys.duplicated(KEYS).any() or events.duplicated(KEYS).any():
        raise ValueError('병합 키 중복 발견')
    stations = set(master_keys['station'])
    print('[표준화 전 불일치 역명]')
    print(events.loc[~events.station.isin(stations), 'station'].value_counts())
    before = events[KEYS].merge(master_keys, on=KEYS, how='inner', validate='one_to_one')
    print('표준화 전 병합 가능:', len(before))
    for old, new in STATION_ALIASES.items():
        if new in stations:
            events['station'] = events['station'].replace(old, new)
    if events.duplicated(KEYS).any():
        raise ValueError('역명 표준화 이후 중복 발생: 별도 검토 필요')
    audit = events.merge(master_keys, on=KEYS, how='left', indicator=True, validate='one_to_one')
    matched = audit['_merge'].eq('both')
    missing_station = ~audit['station'].isin(stations)
    missing_time = ~matched & ~missing_station
    print('\n[최종 병합 검증]')
    print('전체 행사 피처:', len(events))
    print('병합 가능:', int(matched.sum()))
    print('병합 불가:', int((~matched).sum()))
    print(f'병합 성공률: {matched.mean():.2%}')
    print('A1에 없는 역명 수:', audit.loc[missing_station, 'station'].nunique())
    print('역명 불일치 피처:', int(missing_station.sum()))
    print('날짜·시간 불일치 피처:', int(missing_time.sum()))
    print(audit.loc[missing_station, 'station'].value_counts())
    print(audit.loc[missing_time, KEYS].to_string(index=False))
    print('\n[행사 유형별 병합 결과]')
    print(pd.crosstab(audit['event_type'], matched))
    print('\n[병합 성공 피처 규모 확인 여부]')
    print(audit.loc[matched, 'scale_known'].value_counts())
    if not save:
        return
    expected_rows = len(master_keys)
    expected_matches = int(matched.sum())
    del master_keys, audit, before
    # 모든 청크를 검증한 뒤 임시 파일을 최종 경로로 교체한다.
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = output_path.with_suffix('.tmp')
    total_rows = total_matches = 0
    first = True
    try:
        for chunk in pd.read_csv(master_path, chunksize=100_000):
            chunk = normalize_keys(chunk)
            df = chunk.merge(events, on=KEYS, how='left', validate='one_to_one', indicator=True)
            no_event = df['_merge'].eq('left_only')
            total_matches += int((~no_event).sum())
            _fill_non_event_rows(df, no_event)
            df = df.drop(columns='_merge')
            total_rows += len(df)
            df.to_csv(
                temp_path,
                mode='w' if first else 'a',
                header=first,
                index=False,
                encoding='utf-8-sig' if first else 'utf-8',
            )
            first = False
        if total_rows != expected_rows or total_matches != expected_matches:
            raise ValueError('최종 병합 건수 불일치')
        temp_path.replace(output_path)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    print('\n[최종 저장 결과]')
    print('데이터 크기:', (total_rows, len(df.columns)))
    print('행사 피처 연결:', total_matches)
    print('행사 피처 미연결:', total_rows - total_matches)
    print('저장:', output_path)


if __name__ == '__main__':
    main()
