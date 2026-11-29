"""Part 1: 역·날짜·시간대별 행사 피처 생성 (담당: A2)."""
import json
import re
from collections import Counter
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parents[3]
YEAR = 2025
BEFORE_HOURS = 1
AFTER_HOURS = 1
# 실제 소요시간이 아니라 종료시간 결측 시 사용하는 초기 가정 (분)
DEFAULT_MINUTES = {'스포츠': 180, '콘서트': 150, '축제': 180, '기타': 120}
# 같은 시간대에 유형이 겹칠 때 사용하는 임시 우선순위
TYPE_PRIORITY = ['스포츠', '콘서트', '축제', '기타']
# 시설 객석 수 기준의 임시 규모 구간 (실제 관람객 수 아님)
SCALE_BINS = [0, 1000, 5000, 20000, float('inf')]
SCALE_LABELS = ['소형', '중형', '대형', '초대형']
WEEKDAYS = '월화수목금토일'
CLOCK = r'(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?'
TIME_RANGE = rf'(?P<start>{CLOCK})(?:\s*[~～–-]\s*(?P<next>익일\s*)?(?P<end>{CLOCK}))?'
DAY_SPEC = r'(?:주말|[월화수목금토일](?:요일)?(?:\s*[~～–,ㆍ·-]?\s*[월화수목금토일](?:요일)?)*)'


def text(value):
    return '' if pd.isna(value) else str(value).strip()


def clock(value):
    value = text(value)
    if not re.fullmatch(CLOCK, value):
        return None
    parts = list(map(int, value.split(':')))
    return pd.Timedelta(hours=parts[0], minutes=parts[1], seconds=parts[2] if len(parts) == 3 else 0)


def weekdays(spec):
    if spec == '주말':
        return {5, 6}
    spec = spec.replace('요일', '')
    days = set()
    for a, b in re.findall(r'([월화수목금토일])\s*[~～–-]\s*([월화수목금토일])', spec):
        i, j = WEEKDAYS.index(a), WEEKDAYS.index(b)
        days.update((i + k) % 7 for k in range((j - i) % 7 + 1))
    days.update(WEEKDAYS.index(c) for c in spec if c in WEEKDAYS)
    return days


def weekly_schedule(raw):
    """전체 문자열이 단순 요일+시간 규칙일 때만 해석. 예외·휴관 등은 보류."""
    raw = text(raw)
    if not raw:
        return None
    parts = re.split(r'\s*[/｜|]\s*|,\s*(?=(?:매주\s*)?\(?[월화수목금토일주])', raw)
    rules = []
    for part in parts:
        m = re.fullmatch(rf'\s*(?:매주\s*)?\(?(?P<days>{DAY_SPEC})\)?\s+{TIME_RANGE}\s*', part)
        if not m:
            return None
        rules.append((weekdays(m['days']), clock(m['start']), clock(m['end']), bool(m['next'])))
    # 같은 요일의 서로 다른 규칙은 자동 해석하지 않음
    seen = set()
    for days, *_ in rules:
        if seen & days:
            return None
        seen.update(days)
    return rules


def estimated_minutes(row):
    kind = row['event_type']
    name = text(row['event_name'])
    if kind == '스포츠' and re.search(r'축구|K리그|WK리그|코리아컵|FC서울|월드컵|배구|V리그|EOU컵|아이콘 매치|토트넘', name, re.I):
        return 120
    return DEFAULT_MINUTES[kind]


def sessions(row):
    """행사별 (날짜, 시작 timedelta, 종료 timedelta, 익일) 목록과 처리 근거 반환."""
    first = pd.to_datetime(row['start_date'], errors='coerce')
    last = pd.to_datetime(row['end_date'], errors='coerce')
    if pd.isna(first) or pd.isna(last) or first > last:
        return [], '날짜 오류'
    first, last = first.normalize(), last.normalize()
    start, end = clock(row['start_time']), clock(row['end_time'])
    overnight = text(row['ends_next_day']).lower() in {'1', '1.0', 'true'}
    method = text(row['schedule_method'])
    # 올림픽공원에서 실제 회차일 미확정으로 표시된 행은 보류
    if method == 'unresolved' or (row['source_file'] == 'olympic_events.csv' and text(row.get('session_date_known')).lower() in {'false', '0', '0.0'}):
        return [], '실제 개최일 불명확'
    if first == last:
        if start is None:
            return [], '시작 시간 없음'
        return [(first, start, end, overnight)], '단일 날짜'
    # 자정을 넘기는 단일 행사: 종료일이 바로 다음 날이고 시간이 명시됨
    if overnight and last - first == pd.Timedelta(days=1) and start is not None and end is not None:
        return [(first, start, end, True)], '익일 종료 단일 행사'
    # 2025년과 겹치는 날짜만 확장 (전후 영향 시간용 경계 하루 포함)
    lo = max(first, pd.Timestamp(f'{YEAR-1}-12-31'))
    hi = min(last, pd.Timestamp(f'{YEAR+1}-01-01'))
    dates = pd.date_range(lo, hi, freq='D')
    if method == 'daily_explicit' and start is not None:
        return [(d, start, end, overnight) for d in dates], '매일 개최 명시'
    if row['source_file'] == 'culture_events.csv':
        rules = weekly_schedule(row.get('event_time_raw'))
        if rules:
            result = [(d, s, e, n) for d in dates for days, s, e, n in rules if d.weekday() in days]
            return result, '요일별 개최 명시'
    return [], '실제 개최일 불명확'


def overlaps(hour, start, end):
    """시간대 [hour, hour+1h)와 행사 단계 구간의 겹침 여부."""
    return int(max(hour, start) < min(hour + pd.Timedelta(hours=1), end))


def _session_bounds(row, date, start, end, overnight):
    """명시된 종료 시각과 익일 표기를 적용하고 결측이면 소요시간을 추정한다."""
    begin = date + start
    estimated = end is None
    if estimated:
        finish = begin + pd.Timedelta(minutes=estimated_minutes(row))
    else:
        finish = date + end
        if overnight or finish < begin:
            finish += pd.Timedelta(days=1)
    return begin, finish, estimated


def generate_features(
    input_path=BASE_DIR / 'data/events/final/integrated_events.csv',
    output_path=BASE_DIR / 'data/events/final/event_features_2025.csv',
):
    """확정 회차를 영향 시간대로 펼쳐 역·날짜·시간별 피처로 집계한다."""
    df = pd.read_csv(input_path, encoding='utf-8-sig')
    required = {'venue_name','event_id','event_name','event_type','start_date','end_date','start_time','end_time','ends_next_day','station','mapping_status','source_file','schedule_method','event_time_raw','venue_capacity','expected_visitors_daily','visitor_method'}
    if missing := required - set(df.columns):
        raise ValueError(f'통합 마스터 필수 컬럼 누락: {sorted(missing)}. event_integration.py를 먼저 실행하세요.')
    if not df.event_id.is_unique or df.event_id.isna().any():
        raise ValueError('event_id 중복 또는 결측 확인 필요')
    used_ids = set()
    year_start = pd.Timestamp(f'{YEAR}-01-01')
    year_end = pd.Timestamp(f'{YEAR+1}-01-01')
    records = []
    status = Counter()
    used_by_source = Counter()
    estimated_ids = set()
    estimated_sessions = 0
    total_sessions = 0

    for _, row in df.iterrows():
        if row['mapping_status'] != '완료' or not text(row['station']):
            status['역 매핑 제외'] += 1
            continue
        if text(row['event_name']) in {'일반행사', '문화행사'}:
            status['상세명 없는 일반·문화행사'] += 1
            continue
        if row['event_type'] not in TYPE_PRIORITY:
            status['행사 유형 오류'] += 1
            continue
        schedule, reason = sessions(row)
        if not schedule:
            status[reason] += 1
            continue
        used = False
        for date, start, end, overnight in schedule:
            begin, finish, estimated = _session_bounds(row, date, start, end, overnight)
            if finish <= begin or finish - begin > pd.Timedelta(days=1):
                continue
            # 시간 구간 [시작, 종료): 종료가 정각이면 해당 정각부터는 제외
            left = max(begin - pd.Timedelta(hours=BEFORE_HOURS), year_start)
            right = min(finish + pd.Timedelta(hours=AFTER_HOURS), year_end)
            if right <= left:
                continue
            hours = pd.date_range(left.floor('h'), right.ceil('h'), freq='h', inclusive='left')
            for hour in hours:
                records.append({'date': hour.strftime('%Y-%m-%d'), 'station': text(row['station']),
                                'hour': hour.hour, 'event_type': row['event_type'], 'event_id': row['event_id'],
                                'venue_capacity': row['venue_capacity'],
                                'expected_visitors_daily': row['expected_visitors_daily'],
                                'visitor_method': row['visitor_method'],
                                'event_name': text(row['event_name']),
                                'venue_name': text(row['venue_name']),
                                'session_start': begin.strftime('%Y-%m-%d %H:%M:%S'),
                                'session_end': finish.strftime('%Y-%m-%d %H:%M:%S'),
                                'event_duration_minutes': (finish - begin).total_seconds() / 60,
                                'is_before_event': overlaps(hour, begin - pd.Timedelta(hours=BEFORE_HOURS), begin),
                                'is_during_event': overlaps(hour, begin, finish),
                                'is_after_event': overlaps(hour, finish, finish + pd.Timedelta(hours=AFTER_HOURS)),
                                'end_time_estimated': int(estimated)})
            used = True
            total_sessions += 1
            if estimated:
                estimated_ids.add(row['event_id'])
                estimated_sessions += 1
        if used:
            used_ids.add(row['event_id'])
            status['사용: ' + reason] += 1
            used_by_source[row['source_file']] += 1
        else:
            status['유효 시간 구간 없음'] += 1

    keys = ['date', 'station', 'hour']
    cols = keys + ['has_event', 'event_type', 'event_capacity', 'event_scale', 'scale_known', 'event_count', 'capacity_known', 'expected_visitors_daily', 'visitors_known', 'scale_method', 'scale_unknown_event_count']
    phase_cols = ['event_duration_minutes', 'is_before_event', 'is_during_event',
                  'is_after_event', 'end_time_estimated']
    trace_map = {'event_ids': 'event_id', 'event_names': 'event_name',
                 'venue_names': 'venue_name', 'event_start_times': 'session_start',
                 'event_end_times': 'session_end'}
    cols += list(trace_map) + phase_cols
    expanded = pd.DataFrame(records, columns=keys + [
        'event_type', 'event_id', 'venue_capacity', 'expected_visitors_daily',
        'visitor_method', 'event_name', 'venue_name', 'session_start', 'session_end'
    ] + phase_cols)
    if expanded.empty:
        result = pd.DataFrame(columns=cols)
        conflicts = 0
    else:
        # 여러 행사/회차가 겹쳐도 동일 역·날짜·시간은 한 행만 생성
        conflicts = int((expanded.groupby(keys)['event_type'].nunique() > 1).sum())
        expanded['priority'] = expanded['event_type'].map({v: i for i, v in enumerate(TYPE_PRIORITY)})
        result = expanded.sort_values(keys + ['priority']).drop_duplicates(keys).copy()
        result['has_event'] = 1
        # 같은 행사 ID는 시간대별로 한 번만 집계
        unique_events = expanded.drop_duplicates(keys + ['event_id'])
        # 수용 인원 합산은 동일 시설의 겹치는 회차를 과대 계산할 수 있어
        # 해당 시간대에 확인된 시설 객석 수 중 최대값을 사용
        unique_events = unique_events.copy()
        unique_events['unknown'] = (unique_events['venue_capacity'].isna() & unique_events['expected_visitors_daily'].isna()).astype(int)
        sizes = unique_events.groupby(keys).agg(
            event_capacity=('venue_capacity', 'max'),
            expected_visitors_daily=('expected_visitors_daily', 'max'),
            event_count=('event_id', 'nunique'),
            scale_unknown_event_count=('unknown', 'sum'),
            visitor_methods=('visitor_method', lambda v: '|'.join(sorted(set(v.dropna())))),
        ).reset_index()
        result = result.drop(columns=['expected_visitors_daily']).merge(sizes, on=keys, how='left', validate='one_to_one')
        result['capacity_known'] = result['event_capacity'].notna().astype(int)
        result['visitors_known'] = result['expected_visitors_daily'].notna().astype(int)
        result['scale_known'] = (result['capacity_known'].eq(1) | result['visitors_known'].eq(1)).astype(int)
        result['scale_method'] = result.apply(lambda r: '|'.join((["venue_capacity"] if r.capacity_known else []) + ([r.visitor_methods] if r.visitors_known else [])) or 'unknown', axis=1)
        # 객석 수와 일평균 방문객은 다른 지표: 규모 구간은 객석 수에만 적용
        result['event_scale'] = pd.cut(result['event_capacity'], bins=SCALE_BINS,
                                       labels=SCALE_LABELS, right=False).astype('string').fillna('미확인')
        # 미확인 수치는 빈 값 유지. 학습 데이터에서의 대체는 A3가 결정
        result['event_capacity'] = result['event_capacity'].astype('Int64')
        result['expected_visitors_daily'] = result['expected_visitors_daily'].round(2)
        # 추적 정보는 행사 ID가 같아도 회차가 다르면 모두 보존.
        # JSON 배열을 사용하여 이름에 구분자가 있어도 대응 순서가 유지됨.
        trace = expanded.sort_values(keys + ['event_id', 'session_start', 'session_end'])
        trace = trace.drop_duplicates(keys + ['event_id', 'session_start', 'session_end'])
        grouped = trace.groupby(keys)
        details = grouped.agg(**{
            target: (source, lambda v: json.dumps(v.tolist(), ensure_ascii=False))
            for target, source in trace_map.items()
        }).reset_index()
        # 단계별 여부는 모든 회차를 대상으로 하나라도 해당하면 1.
        phases = expanded.groupby(keys)[phase_cols].max().reset_index()
        result = result.drop(columns=phase_cols).merge(
            details, on=keys, how='left', validate='one_to_one'
        ).merge(phases, on=keys, how='left', validate='one_to_one')
        result = result[cols].reset_index(drop=True)
    assert not result.duplicated(keys).any()
    assert result['hour'].between(0, 23).all()
    assert sum(status.values()) == len(df)
    assert result[['is_before_event', 'is_during_event', 'is_after_event']].sum(axis=1).ge(1).all()
    output_path = Path(output_path)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output_path, index=False, encoding='utf-8-sig')
    print('[행사 원본 행별 처리 결과]')
    print('전체 행사:', len(df))
    for reason, count in status.items():
        print(f'{reason}: {count}행')
    print('피처 생성에 사용된 행사:', sum(used_by_source.values()))
    print('\n[출처별 사용 행사 수]')
    for source, count in sorted(used_by_source.items()):
        print(f'{source}: {count}행')
    print('\n[시간 추정 및 확장]')
    print('종료 시간 추정 행사:', len(estimated_ids), '행')
    print('종료 시간 추정 회차:', estimated_sessions)
    print('총 행사 회차:', total_sessions)
    print('시간 확장 후 중복 병합 전:', len(expanded), '행')
    print('복수 행사 유형이 겹친 역·날짜·시간:', conflicts, '개')
    print('최종 피처:', result.shape)
    print('피처 대상 역:', result['station'].nunique())
    print('\n[행사 유형별 피처 수]')
    print(result['event_type'].value_counts())
    print('\n[행사 규모 정보 확보 현황]')
    used = df[df['event_id'].isin(used_ids)]
    print('전체 행사 중 규모 확인:', int((df['venue_capacity'].notna() | df['expected_visitors_daily'].notna()).sum()), '/', len(df))
    print('활용 행사 중 규모 확인:', int((used['venue_capacity'].notna() | used['expected_visitors_daily'].notna()).sum()), '/', len(used))
    print('규모 확인 피처:', int(result['scale_known'].sum()), '/', len(result))
    print('시설 객석 수 기준 규모 분포 (방문객 추정치와 별개)')
    print(result['event_scale'].value_counts())
    # 조사 우선순위: 아직 규모 근거가 없는 실제 활용 행사별 시간대 수
    unknown = expanded[expanded['venue_capacity'].isna() & expanded['expected_visitors_daily'].isna()].drop_duplicates(keys + ['event_id'])
    counts = unknown.groupby('event_id').size().rename('affected_hours')
    research = df[['event_id','event_name','event_type','venue_name','start_date','end_date','source_url']].merge(counts, on='event_id', how='inner')
    research = research.sort_values(['affected_hours','event_id'], ascending=[False,True])
    print('\n[추가 조사 우선순위 상위 10개]')
    print(research[['event_id','event_name','affected_hours']].head(10).to_string(index=False))
    print('추가 조사 대상 행사:', len(research))
    print('\n[행사 단계별 피처 수 (중복 가능)]')
    print(result[['is_before_event', 'is_during_event', 'is_after_event', 'end_time_estimated']].sum())
    print('저장:', output_path)
    return result


if __name__ == '__main__':
    generate_features()
