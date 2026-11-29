"""
Part 1: 올림픽공원 공연 공지 데이터 전처리 모듈 (담당: A2)
"""
import re
import unicodedata
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parents[3]
INPUT = BASE_DIR / 'data/events/raw/olympic_events_raw.csv'
OUTPUT = BASE_DIR / 'data/events/processed/olympic_events.csv'
YEAR = 2025
YEAR_START = pd.Timestamp(f'{YEAR}-01-01')
YEAR_END = pd.Timestamp(f'{YEAR}-12-31')
VENUES = {'01':'올림픽홀', '02':'KSPO DOME', '03':'올림픽핸드볼경기장',
          '04':'우리금융아트홀', '05':'K-아트홀', '07':'뮤즈라이브'}
WEEK = '월화수목금토일'
# 날짜 표현: 2025년 1월 4일, 5.17, 11/15, 17일 등
DATE_RE = re.compile(r'(?:(?P<year>20\d{2})\s*(?:년|[./-])\s*)?(?P<month>\d{1,2})\s*(?:월|[./])\s*(?P<day>\d{1,2})(?:\s*일)?(?:\s*\([월화수목금토일]\)|\s*[월화수목금토일](?:요일)?)?|(?P<short>\d{1,2})\s*일(?:\s*\([월화수목금토일]\)|\s*[월화수목금토일](?:요일)?)?')
TIME_RE = re.compile(r'(?<!\d)(?P<mer>오전|오후|저녁)?\s*(?P<h>\d{1,2})\s*(?:(?::\s*(?P<m1>\d{2})\s*(?P<ap1>AM|PM)?)|(?:시\s*(?:(?P<m2>\d{1,2})\s*분)?)|(?P<ap2>AM|PM))(?!\d)', re.I)
DAY_RE = re.compile(r'(?<![가-힣])(?:\(?([월화수목금토일])\)?(?:요일)?)(?:\s*[,·]\s*\(?[월화수목금토일]\)?(?:요일)?)*(?=\s*(?:오전|오후|저녁|\d))')


def clean(value):
    if pd.isna(value):
        return ''
    s = unicodedata.normalize('NFKC', str(value)).replace('\u200b', '').strip()
    return '' if s in ('-', '--') else s


def times(text):
    """같은 날짜/요일 문구 안에서만 오전·오후 표기를 이어받는다."""
    found = []
    mer = None
    for m in TIME_RE.finditer(text):
        h = int(m['h'])
        minute = int(m['m1'] or m['m2'] or 0)
        explicit = m['mer'] or m['ap1'] or m['ap2']
        if explicit:
            mer = explicit.upper()
        # 24시간제 콜론이나 13시 이상은 그대로 처리
        mode = explicit.upper() if explicit else (mer if m['m1'] is None and h <= 12 else None)
        if mode in ('오후', '저녁', 'PM') and 1 <= h <= 12:
            h = h % 12 + 12
        elif mode in ('오전', 'AM') and 1 <= h <= 12:
            h %= 12
        if 0 <= h < 24 and 0 <= minute < 60:
            found.append(f'{h:02d}:{minute:02d}')
    return list(dict.fromkeys(found))


def venue_info(raw, code):
    compact = re.sub(r'\s+', '', raw).upper()
    hits = []
    if 'KSPODOME' in compact or '체조경기장' in compact:
        hits.append('KSPO DOME')
    if '88잔디마당' in compact:
        hits.append('올림픽공원 88잔디마당')
    if '올림픽홀' in compact:
        hits.append('올림픽홀')
    if '핸드볼경기장' in compact or '티켓링크라이브아레나' in compact:
        hits.append('올림픽핸드볼경기장')
    if '우리금융아트홀' in compact or '역도경기장' in compact:
        hits.append('우리금융아트홀')
    if '뮤즈라이브' in compact:
        hits.append('뮤즈라이브')
    if 'K-아트홀' in compact:
        hits.append('K-아트홀')
    if len(hits) > 1:
        return ' | '.join(hits), 'multiple', '복수 장소: 장소별 일정 확인 필요'
    if hits:
        note = '장소명과 공연장 코드 불일치' if code in VENUES and VENUES[code] != hits[0] else ''
        return hits[0], 'single', note
    if code in VENUES:
        return VENUES[code], 'single', '원본 장소 불명확: 공연장 코드로 추정'
    return raw, 'unknown', '구체적인 행사 장소 확인 필요'


def event_type(name):
    s = name.lower()
    if re.search(r'페스티벌|festival', s):
        return '축제'
    if '뮤지컬' in s and '콘서트' not in s:
        return '기타'
    if re.search(r'fan.?meeting|팬미팅|fan meet|쇼케이스|비보쇼', s):
        return '기타'
    # 이 자료는 공연 목록이며 나머지는 음악 공연 후보로 분류
    return '콘서트'


def date_markers(text, begin, end):
    out = []
    current_month = begin.month
    current_year = begin.year
    for m in DATE_RE.finditer(text):
        month = int(m['month']) if m['month'] else current_month
        day = int(m['day'] or m['short'])
        # 연도 생략 시 공지 기간에 맞는 연도 우선
        years = [int(m['year'])] if m['year'] else list(dict.fromkeys([current_year, begin.year, end.year]))
        candidates = []
        for year in years:
            try:
                candidates.append(pd.Timestamp(year=year, month=month, day=day))
            except ValueError:
                pass
        if not candidates:
            continue
        date = next((d for d in candidates if begin <= d <= end), candidates[0])
        current_month, current_year = date.month, date.year
        out.append((m, date))
    return out


def weekday_sessions(text, begin, end):
    matches = list(DAY_RE.finditer(text))
    result = []
    for i, m in enumerate(matches):
        segment = text[m.end():matches[i + 1].start() if i + 1 < len(matches) else len(text)]
        ts = times(segment)
        days = set(re.findall(r'[월화수목금토일]', m.group().replace('요일', '')))
        for d in pd.date_range(begin, end):
            if WEEK[d.weekday()] in days:
                result.extend((d, t, None) for t in ts)
    return result


def parse_sessions(r, begin, end):
    text = clean(r.event_time_raw)
    # '11월 15일(토)-16(일)'처럼 일자가 생략된 범위 표기 보정
    text = re.sub(r'(\d{1,2})(?=\([월화수목금토일]\))', r'\1일', text)
    eid = r.event_id
    # 장기 반복 공연은 공휴일/예외/변경 공지가 있어 자동 일괄 확장하지 않는다.
    if (end - begin).days > 14:
        return [], 'unresolved', '장기 반복 공연: 실제 회차 및 휴일 확인 필요'
    if not text:
        return ([(begin, None, None)], 'single_date', '') if begin == end else ([], 'unresolved', '회차별 날짜/시간 미기재')
    # 복수 장소별 운영시간이 명시된 원본 (두 날짜에 동일 적용 여부 검토)
    if eid == '4970':
        return [], 'unresolved', '장소별 운영시간 명시됨: 날짜별 적용 확인 필요'
    # 날짜 범위 + 요일 또는 공통 시간: 범위 표시는 개별 회차 날짜가 아니다.
    markers = date_markers(text, begin, end)
    is_range = False
    if len(markers) >= 2:
        m1, d1 = markers[0]
        m2, d2 = markers[1]
        between = text[m1.end():m2.start()]
        is_range = bool(re.fullmatch(r'\s*[~–—-]\s*', between))
        if is_range:
            tail = text[m2.end():]
            # 목록과 시간 공지가 충돌하는 경우 원문 보존 후 보류
            if d1 != begin or d2 != end:
                return [], 'unresolved', '목록 기간과 시간 공지 기간 불일치'
            sessions = weekday_sessions(tail, begin, end)
            if sessions:
                return sessions, 'weekday_schedule', ''
            ts = times(tail)
            if len(ts) == 1:
                return [(d, ts[0], None) for d in pd.date_range(begin, end)], 'shared_time', '기간 내 공통 시간 적용: 실제 회차 확인'
    # 날짜가 직접 나열된 경우: 날짜 사이를 잘라 각 회차 추출
    if markers and not is_range:
        sessions = []
        outside = False
        missing = False
        for i, (m, d) in enumerate(markers):
            segment = text[m.end():markers[i + 1][0].start() if i + 1 < len(markers) else len(text)]
            ts = times(segment)
            if not begin <= d <= end:
                outside = True
                continue
            if not ts:
                missing = True
            sessions.extend((d, t, None) for t in (ts or [None]))
        if outside:
            return [], 'unresolved', '목록 기간 밖 날짜가 시간 공지에 존재'
        if sessions:
            return sessions, 'explicit_date', '일부 시간 미확인' if missing else ''
    sessions = weekday_sessions(text, begin, end)
    if sessions:
        return sessions, 'weekday_schedule', ''
    ts = times(text)
    if begin == end:
        return [(begin, t, None) for t in (ts or [None])], 'single_date', '' if ts else '시간 파싱 불가'
    if len(ts) == 1 and (end - begin).days <= 3:
        return [(d, ts[0], None) for d in pd.date_range(begin, end)], 'shared_time', '기간 내 공통 시간 적용: 실제 회차 확인'
    return [], 'unresolved', '회차별 일정 자동 파싱 불가'


def preprocess(input_path=INPUT, output_path=OUTPUT):
    df = pd.read_csv(input_path, dtype=str, keep_default_na=False)
    rows = []
    for r in df.itertuples(index=False):
        begin = pd.to_datetime(r.start_date, errors='coerce')
        end = pd.to_datetime(r.end_date, errors='coerce')
        if pd.isna(begin) or pd.isna(end) or begin > end:
            raise ValueError(f'잘못된 기간: {r.event_id}')
        if begin > YEAR_END or end < YEAR_START or clean(r.deleted) == 'Y':
            continue
        raw = str(r.venue_name).strip()
        code = clean(r.venue_code).zfill(2)
        venue, vtype, vnote = venue_info(raw, code)
        duration_text = clean(r.duration_raw)
        dm = re.search(r'(\d+)\s*분', duration_text)
        duration = int(dm.group(1)) if dm else None
        if duration is not None and not 0 < duration <= 1440:
            duration = None
        sessions, method, note = parse_sessions(r, begin, end)
        # 원본 기간만 남긴 검토 행은 실제 회차로 취급하지 않는다.
        if not sessions:
            sessions = [(None, None, None)]
        for d, t, explicit_end in sessions:
            if d is not None and not YEAR_START <= d <= YEAR_END:
                continue
            finish = explicit_end
            next_day = False
            if t and duration and not finish:
                dt = pd.Timestamp(f'{d.date()} {t}') + pd.Timedelta(minutes=duration)
                finish = dt.strftime('%H:%M')
                next_day = dt.date() != d.date()
            notes = '; '.join(x for x in [vnote, note] if x)
            rows.append(dict(
                event_id=r.event_id,
                event_name=clean(r.event_name),
                event_type=event_type(clean(r.event_name)),
                start_date=d.strftime('%Y-%m-%d') if d is not None else max(begin, YEAR_START).strftime('%Y-%m-%d'),
                end_date=d.strftime('%Y-%m-%d') if d is not None else min(end, YEAR_END).strftime('%Y-%m-%d'),
                start_time=t,
                end_time=finish,
                ends_next_day=next_day,
                venue_name=venue,
                venue_name_raw=raw,
                venue_code=code,
                venue_type=vtype,
                duration_minutes=duration,
                time_source=(
                    ('shared_time_candidate' if method == 'shared_time' else 'announced')
                    if t else 'unknown'
                ),
                end_time_source='calculated_from_announced_duration' if finish and duration else 'unknown',
                schedule_method=method,
                session_date_known=d is not None and method != 'shared_time',
                venue_review_required=bool(vnote),
                review_required=bool(notes) or d is None or not t,
                mapping_ready=d is not None and method != 'shared_time' and vtype == 'single' and not vnote,
                review_reason=notes or ('시작 시간 미확인' if not t else ''),
                event_time_raw=clean(r.event_time_raw),
                duration_raw=duration_text,
                original_start_date=r.start_date,
                original_end_date=r.end_date,
                source=r.source,
                source_url=r.source_url,
            ))
    result = (
        pd.DataFrame(rows)
        .drop_duplicates(subset=['event_id', 'start_date', 'start_time', 'venue_name'])
        .sort_values(['start_date', 'event_id', 'start_time'], na_position='last')
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output_path, index=False, encoding='utf-8-sig')
    print('원본 공연:', len(df))
    print('전처리 결과:', result.shape)
    print('\n[회차 처리 방식]\n', result.schedule_method.value_counts())
    print('\n[공연장별]\n', result.venue_name.value_counts())
    print('\n[매핑 가능 후보]', int(result.mapping_ready.sum()))
    print('[검토 대상]', int(result.review_required.sum()))
    print('[시작 시간 결측]', result.start_time.isna().sum())
    print('[종료 시간 결측]', result.end_time.isna().sum())
    print('[저장]', output_path)
    return result


if __name__ == '__main__':
    preprocess()
