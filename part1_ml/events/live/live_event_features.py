"""Part 1: 실서비스 역·날짜·시간대별 행사 피처 생성 (A2)."""
import json
import re
from collections import Counter

import pandas as pd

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
    """전처리에서 분리된 회차만 사용. 개최 기간 전체를 임의 확장하지 않음."""
    first = pd.to_datetime(row['start_date'], errors='coerce')
    last = pd.to_datetime(row['end_date'], errors='coerce')
    if pd.isna(first) or pd.isna(last) or first > last:
        return [], '날짜 오류'
    first, last = first.normalize(), last.normalize()
    start, end = clock(row['start_time']), clock(row['end_time'])
    overnight = text(row['ends_next_day']).lower() in {'1', '1.0', 'true'}
    if text(row['schedule_method']) == 'unresolved' or text(row.get('session_date_known')).lower() in {'false','0','0.0'}:
        return [], '실제 개최일 불명확'
    if start is None:
        return [], '시작 시간 없음'
    if first == last or (overnight and last-first == pd.Timedelta(days=1)):
        return [(first, start, end, overnight)], '확정 회차'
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


def generate_live_features(events, start_date, end_date=None):
    """통합 행사 DataFrame -> 요청 기간의 행사 영향 시간대 피처 DataFrame.
    학습용과 같은 24개 컬럼. 행사가 확인된 역·시간만 반환.
    """
    df = events.copy()
    required = {'venue_name','event_id','event_name','event_type','start_date','end_date','start_time','end_time','ends_next_day','station','mapping_status','source_file','schedule_method','event_time_raw','venue_capacity','expected_visitors_daily','visitor_method'}
    if missing := required - set(df.columns):
        raise ValueError(f'통합 마스터 필수 컬럼 누락: {sorted(missing)}. integrate_live_events()의 반환값을 전달하세요.')
    if not df.event_id.is_unique or df.event_id.isna().any():
        raise ValueError('event_id 중복 또는 결측 확인 필요')
    window_start = pd.Timestamp(start_date).normalize()
    window_end = pd.Timestamp(end_date if end_date is not None else start_date).normalize() + pd.Timedelta(days=1)
    if pd.isna(window_start) or pd.isna(window_end) or window_start >= window_end or window_start.tzinfo or window_end.tzinfo:
        raise ValueError('유효한 조회 기간을 입력하세요.')
    for col in ['venue_capacity', 'expected_visitors_daily']:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    records = []
    status = Counter()
    estimated_sessions = 0

    for _, row in df.iterrows():
        if text(row['mapping_status']) != '완료' or not text(row['station']):
            status['역 매핑 제외'] += 1
            continue
        if text(row['event_name']) in {'일반행사', '문화행사'}:
            status['상세명 없는 일반·문화행사'] += 1
            continue
        if text(row['event_type']) not in TYPE_PRIORITY:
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
            left = max(begin - pd.Timedelta(hours=BEFORE_HOURS), window_start)
            right = min(finish + pd.Timedelta(hours=AFTER_HOURS), window_end)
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
            if estimated:
                estimated_sessions += 1
        if used:
            status['사용: ' + reason] += 1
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
    else:
        # 여러 행사/회차가 겹쳐도 동일 역·날짜·시간은 한 행만 생성
        expanded['priority'] = expanded['event_type'].map({v: i for i, v in enumerate(TYPE_PRIORITY)})
        result = expanded.sort_values(keys + ['priority']).drop_duplicates(keys).copy()
        result['has_event'] = 1
        # 같은 행사 ID는 시간대별로 한 번만 집계
        unique_events = expanded.drop_duplicates(keys + ['event_id']).copy()
        # 수용 인원 합산은 동일 시설의 겹치는 회차를 과대 계산할 수 있어
        # 해당 시간대에 확인된 시설 객석 수 중 최대값을 사용
        unique_events['unknown'] = (unique_events['venue_capacity'].isna() & unique_events['expected_visitors_daily'].isna()).astype(int)
        sizes = unique_events.groupby(keys).agg(
            event_capacity=('venue_capacity', 'max'),
            expected_visitors_daily=('expected_visitors_daily', 'max'),
            event_count=('event_id', 'nunique'),
            scale_unknown_event_count=('unknown', 'sum'),
            visitor_methods=('visitor_method', lambda v: '|'.join(sorted(set(str(x) for x in v.dropna())))),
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
    print('\n[최종 행사 피처 생성 결과]')
    last_date = window_end - pd.Timedelta(days=1)
    print(f'피처 생성 대상 날짜: {window_start:%Y-%m-%d} ~ {last_date:%Y-%m-%d}')
    for reason, count in status.items():
        print(f'{reason}: {count}행')
    print('종료 시간 추정 회차:', estimated_sessions)
    print('최종 DataFrame shape (행, 열):', result.shape)
    return result


if __name__ == '__main__':
    if __package__:
        from .live_culture_collection import collect_culture_events
        from .live_stadium_collection import collect_stadium_events
        from .live_olympic_collection import collect_olympic_events
        from .live_sisul_collection import collect_sisul_events
        from .live_event_preprocessing import preprocess_culture, preprocess_stadium, preprocess_olympic, preprocess_sisul
        from .live_event_integration import integrate_live_events
    else:
        from live_culture_collection import collect_culture_events
        from live_stadium_collection import collect_stadium_events
        from live_olympic_collection import collect_olympic_events
        from live_sisul_collection import collect_sisul_events
        from live_event_preprocessing import preprocess_culture, preprocess_stadium, preprocess_olympic, preprocess_sisul
        from live_event_integration import integrate_live_events
    target = input('조회 날짜(YYYY-MM-DD): ').strip()
    # 전날 익일 종료 및 다음날 0시 행사 전 영향까지 고려.
    lo = (pd.Timestamp(target)-pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    hi = (pd.Timestamp(target)+pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    print('\n[행사 피처 조회]')
    print(f'사용자 요청 날짜: {target}')
    print(f'수집에 전달하는 날짜 범위: {lo} ~ {hi}')
    frames = [prep(collect(lo, hi), lo, hi) for collect, prep in [
        (collect_culture_events, preprocess_culture), (collect_stadium_events, preprocess_stadium),
        (collect_olympic_events, preprocess_olympic), (collect_sisul_events, preprocess_sisul)]]
    print('\n[출처별 전처리 결과]')
    labels = ('서울시 문화행사', '서울시 체육시설', '올림픽공원', '서울시설공단')
    for label, frame in zip(labels, frames):
        print(f'{label} | 날짜·행사 조건 적용 후: {len(frame)}행')
    events = integrate_live_events(*frames)
    features = generate_live_features(events, target)
    print(features.to_string(index=False))
