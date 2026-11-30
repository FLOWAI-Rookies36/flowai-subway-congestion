"""A2 실서비스용 행사 전처리. DataFrame 입력/반환, 파일 저장 없음. (A2)"""
import re
import unicodedata
from datetime import date
from types import SimpleNamespace
import pandas as pd

TIME_PATTERN = r"(?:오전|오후|저녁)?\s*(?:[01]?\d|2[0-3])(?:\s*:\s*[0-5]\d|\s*시(?:\s*[0-5]?\d\s*분)?)"
WEEKDAY = r"(?:\([월화수목금토일]\)|[월화수목금토일](?:요일)?)"


def normalize_time(value, inherited=None):
    """시간 하나를 24시간제 문자열로 변환합니다."""
    match = re.fullmatch(
        r"(오전|오후|저녁)?\s*(\d{1,2})(?:\s*:\s*(\d{2})|\s*시(?:\s*(\d{1,2})\s*분)?)",
        value.strip(),
    )
    if not match:
        return None
    mer, hour, minute1, minute2 = match.groups()
    hour, minute = int(hour), int(minute1 or minute2 or 0)
    mer = mer or inherited
    if mer:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if mer in ("오후", "저녁") else 0)
    if hour >= 24 or minute >= 60:
        return None
    return f"{hour:02d}:{minute:02d}:00"


def parse_event_time(value):
    """단일 시간 또는 시간 범위를 읽고 모호한 종료 시각은 보류한다."""
    """단일 시간 또는 명확한 시간 범위만 추출합니다."""
    if pd.isna(value):
        return None, None, None
    text = str(value).strip()

    # 입장 안내, 소요시간 등 행사 시간과 구분되는 부가 설명만 제거
    text = re.sub(
        r"\s*\(\s*(?:약\s*)?\d+\s*(?:분|시간)\s*\)$|\s*\(인터미션 포함\)$",
        "", text,
    )
    text = re.sub(
        r"\s*\((?:※\s*)?(?:(?:오전|오후)\s*)?\d{1,2}(?::\d{2}|시(?:\s*\d+분)?)\s*(?:부터\s*)?(?:관객\s*)?입장(?:\s*(?:시작|마감))?\)$", "", text,
    )
    # 단순 요일 표기만 제거 (원문은 별도 컬럼에 보존)
    text = re.sub(rf"^{WEEKDAY}\s*", "", text)
    text = re.sub(rf"\s+{WEEKDAY}$", "", text)
    text = re.sub(r"^매일\s+", "", text)

    match = re.fullmatch(
        rf"({TIME_PATTERN})(?:\s*[~～\-–]\s*(익일\s*)?({TIME_PATTERN})?)?",
        text.strip(),
    )
    if not match:
        return None, None, None
    raw_start, next_day, raw_end = match.groups()
    start = normalize_time(raw_start)
    if not start:
        return None, None, None
    if not raw_end:
        return start, None, None
    # 오후 2시~5시처럼 생략된 오전/오후를 이어받음.
    # 12시간제 표기가 불명확하면 종료 시각은 보류.
    mer = re.match(r"(오전|오후|저녁)", raw_start)
    inherited = mer.group(1) if mer and not next_day else None
    if inherited and not re.match(r"(오전|오후|저녁)", raw_end.strip()):
        if int(re.search(r"\d+", raw_end).group()) > 12:
            inherited = None
    end = normalize_time(raw_end, inherited)
    if not end:
        return start, None, None
    if inherited and not re.match(r"(오전|오후|저녁)", raw_end.strip()) and end < start and not next_day:
        return start, None, None
    return start, end, int(bool(next_day) or end < start)


def classify_schedule(row):
    """날짜 확장 가능 여부를 보수적으로 구분합니다."""
    text = str(row.event_time_raw).strip() if pd.notna(row.event_time_raw) else ""
    if row.duration_days == 1:
        # 요일이 명시되어 있다면 실제 날짜와 대조
        match = re.match(rf"^{WEEKDAY}", text)
        if match:
            day = re.search(r"[월화수목금토일]", match.group()).group()
            if day != "월화수목금토일"[row.start_date.weekday()]:
                return "review", True
        return "single_date", pd.isna(row.start_time)
    if re.match(r"^매일\s+", text) and pd.notna(row.start_time):
        return "daily_explicit", False
    # 짧은 기간이라도 실제로 매일 열렸는지 원문만으로 확정하지 않음
    return "review", True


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
        if re.search(r'[~～–]', segment):
            return []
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
    # 장기 반복 공연은 공휴일/예외/변경 공지가 있어 자동 일괄 확장하지 않는다.
    if (end - begin).days > 14:
        return [], 'unresolved', '장기 반복 공연: 실제 회차 및 휴일 확인 필요'
    if not text:
        return ([(begin, None, None)], 'single_date', '') if begin == end else ([], 'unresolved', '회차별 날짜/시간 미기재')
    # 복수 장소별 운영시간이 명시된 원본 (두 날짜에 동일 적용 여부 검토)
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
    return [], 'unresolved', '회차별 일정 자동 파싱 불가'


DATE = r'(?:(\d{4})\s*\.\s*)?(\d{1,2})\s*[.월]\s*(\d{1,2})\s*(?:[.일])?\s*(?:\([월화수목금토일]\))?'

END = r'(?:(\d{4})\s*\.\s*)?(?:(\d{1,2})\s*[.월]\s*)?(\d{1,2})\s*(?:[.일])?\s*(?:\([월화수목금토일]\))?'

RANGE = re.compile(
    DATE + r'(?:\s*[~～]\s*' + END + r')?'
)

TIME = re.compile(
    r'(?<!\d)([01]?\d|2[0-3])\s*:\s*([0-5]\d)(?!\d)'
    r'|(?<!\d)([01]?\d|2[0-3])\s*시(?:\s*([0-5]?\d)\s*분)?'
)

def dates_in(text, lo, hi):

    result = []

    for m in RANGE.finditer(text):

        y, mo, d, ey, em, ed = m.groups()

        for year in (
            [int(y)] if y
            else range(lo.year, hi.year + 1)
        ):

            try:

                start = date(year, int(mo), int(d))

                if not lo <= start <= hi:
                    continue

                if ed:

                    month = int(em or mo)

                    endyear = (
                        int(ey) if ey
                        else year + (month < int(mo))
                    )

                    end = date(
                        endyear,
                        month,
                        int(ed)
                    )

                else:
                    end = start

                if start <= end <= hi:

                    result.extend(
                        pd.date_range(start, end).date
                    )

                    break

            except ValueError:
                continue

    return list(dict.fromkeys(result))


def times_in(text):

    return [
        f'{int(a or c):02d}:{int(b or d or 0):02d}:00'
        for a, b, c, d in TIME.findall(text)
    ]


def dt(value):
    return pd.to_datetime(str(value),errors='coerce')

def overlap_rows(rows,lo,hi,start,end):
    return [r for r in rows if pd.notna(a:=dt(r.get(start))) and pd.notna(b:=dt(r.get(end))) and a.normalize()<=hi and b.normalize()>=lo and a<=b]

def kind(name,category=''):
    if category=='스포츠경기' or re.search(r'야구|프로약|축구|배구|농구|경기|리그|플레이어즈 게임|매치',name,re.I): return '스포츠'
    if re.search(r'축제|페스티벌|festival',name,re.I): return '축제'
    if re.search(r'콘서트|concert|공연|투어',name,re.I): return '콘서트'
    return '기타'

def make_row(name,typ,venue,a,b,start,end,source,url,raw,oid=None,method='single_date',review=False):
    start = start + ':00' if start and len(start)==5 else start
    end = end + ':00' if end and len(end)==5 else end
    return dict(event_name=name,event_type=typ,venue_name=venue,start_date=str(pd.Timestamp(a).date()),end_date=str(pd.Timestamp(b).date()),start_time=start,end_time=end,ends_next_day=int(bool(start and end and end<start)),source=source,source_url=url,event_time_raw=raw,original_event_id=oid,schedule_method=method,review_required=review or not start or not end)

def stadium_rows(raw,lo,hi):
    result=[]
    for r in overlap_rows(raw,lo,hi,'SDATE','EDATE'):
        name=str(r.get('TITLE') or '').strip(); venue=str(r.get('CODE_TITLE_B') or '').strip(); rawtime=str(r.get('USE_TIME') or '').strip()
        if not name or not venue or re.search(r'사회인 야구|시설 정비|훈련|촬영|공사',name): continue
        a,b=dt(r['SDATE']).normalize(),dt(r['EDATE']).normalize()
        typ=kind(name,r.get('CODE_TITLE_A'))
        start,end,_=parse_event_time(rawtime.rstrip('`').strip())
        common=dict(name=name,typ=typ,venue=venue,source='서울시 체육시설 공연행사 정보',url=r.get('LINK_URL'),raw=rawtime,oid=r.get('SCH_SEQ'))
        if a==b:
            result.append(make_row(**common,a=a,b=b,start=start,end=end))
            continue
        repeated=recurring_schedule(rawtime,a,b,lo,hi,allow_multiple=True)
        if repeated is not None:
            for d,st,en,n,review in repeated:
                row=make_row(**common,a=d,b=d,start=st,end=en,method='single_date',review=review)
                row['ends_next_day']=n or 0
                result.append(row)
            continue
        # 정규/프로야구 시리즈의 공통 시작시간만 날짜별 적용. 다른 대관 기간은 추정하지 않는다.
        # 19일(토) 17:00 / 20일(일) 14:00, 5일~6일 17:00 등
        emitted=[]; valid=True
        for part in re.split(r'\s*/\s*',rawtime):
            m=re.fullmatch(r'\s*(?:(\d{1,2})\s*[.월]\s*)?(\d{1,2})\s*(?:일|\.)?\s*(?:\(([월화수목금토일])\))?\s*(?:[~～-]\s*(?:(\d{1,2})\s*[.월]\s*)?(\d{1,2})\s*(?:일|\.)?\s*(?:\(([월화수목금토일])\))?\s*)?(.+?)\s*',part)
            if not m: valid=False; break
            mo,day,wd,mo2,day2,wd2,t=m.groups(); s,e,_=parse_event_time(t)
            if not s: valid=False; break
            candidates=[d for d in pd.date_range(a,b) if d.day==int(day) and (not mo or d.month==int(mo)) and (not wd or '월화수목금토일'[d.weekday()]==wd)]
            if len(candidates)!=1: valid=False; break
            first=candidates[0]; last=first
            if day2:
                candidates2=[d for d in pd.date_range(first,b) if d.day==int(day2) and (not mo2 or d.month==int(mo2)) and (not wd2 or '월화수목금토일'[d.weekday()]==wd2)]
                if len(candidates2)!=1: valid=False; break
                last=candidates2[0]
            for d in pd.date_range(first,last): emitted.append(make_row(**common,a=d,b=d,start=s,end=e))
        if valid and emitted: result.extend(x for x in emitted if lo <= pd.Timestamp(x['start_date']) <= hi)
        else: result.append(make_row(**common,a=a,b=b,start=start,end=end,method='unresolved',review=True))
    return pd.DataFrame(result).assign(source_file='stadium_events.csv')

def sisul_rows(raw,lo,hi):
    # 기존 dates_in/times_in 재사용. 2025 특정 공연의 하드코딩 규칙은 제외.
    result=[]
    for r in raw:
        title = str(r.get('schedule_title') or '')
        body = str(r.get('event_description') or '')
        venue = r.get('venue_name')
        if not title:
            continue
        m=re.match(r'\[(\d{4}\.\d{2}\.\d{2})\s*~\s*(\d{4}\.\d{2}\.\d{2})\]\s*(.*)',title)
        if not m:
            d=dt(r.get('query_date'))
            if pd.notna(d) and lo <= d <= hi:
                result.append(make_row(title,kind(title),venue,d,d,None,None,'서울시설공단',r.get('source_url'),body,method='unresolved',review=True))
            continue
        a,b=[date.fromisoformat(v.replace('.','-')) for v in m.groups()[:2]]; label=m[3].strip()
        if re.search(r'정비|보수|훈련|방송촬영|무관중|행사 예정|야구교실',label): continue
        name=label; found=False
        lines=[x.strip() for x in body.splitlines() if x.strip()]
        # HTML의 줄바꿈 보존, <행사명> 또는 [행사명] 단위 분리
        body='\n'.join(lines)
        body=re.sub(r'(?<!\n)(?=[<＜][^>＞\n]+[>＞])','\n',body)
        body=re.sub(r'(?<!\n)(?=(?:전야제|본경기|행사일|경기일|일정|세부정보)\s*:)','\n',body)
        for line in body.splitlines():
            line=line.strip()
            heading=re.fullmatch(r'[<＜\[]([^>＞\]]+)[>＞\]]',line)
            if heading: name=heading[1].strip(); continue
            heading=re.match(r'[<＜]([^>＞]+)[>＞]\s*(.*)',line)
            if heading: name=heading[1].strip(); line=heading[2]
            if not line or re.search(r'연습|설치|철거|정비|세부정보|https?://|준비|대관기간',line): continue
            days=dates_in(line,a,b)
            # '12월 5일 홈경기' 등도 날짜로 인식. 시작 시간이 없으면 검토 행으로 남긴다.
            if not days: continue
            ts=times_in(line)
            event_name=name if name not in ('일반행사','문화행사') else label
            if line.startswith('전야제'): event_name += ' 전야제'
            if not event_name: continue
            for d in days:
                if pd.Timestamp(d)<lo or pd.Timestamp(d)>hi: continue
                end=ts[1] if len(ts)==2 and re.search(r'\d{1,2}:\d{2}\s*[~～-]\s*\d{1,2}:\d{2}',line) else None
                start=ts[0] if len(ts)==1 or end else None
                result.append(make_row(event_name,kind(event_name),venue,d,d,start,end,'서울시설공단',r.get('source_url'),line,review=not start)); found=True
        if not found:
            result.append(make_row(name,kind(name),venue,a,b,None,None,'서울시설공단',r.get('source_url'),body,method='unresolved',review=True))
    return pd.DataFrame(result).assign(source_file='sisul_events.csv')


CORE = ['event_name','event_type','start_date','end_date','start_time','end_time',
        'ends_next_day','venue_name','latitude','longitude','source','source_url',
        'schedule_method','review_required','event_time_raw','source_file',
        'original_event_id','session_date_known','end_time_source']

def bounds(start_date, end_date=None):
    lo = pd.Timestamp(start_date).normalize()
    hi = pd.Timestamp(end_date if end_date is not None else start_date).normalize()
    if pd.isna(lo) or pd.isna(hi) or hi < lo or lo.tzinfo or hi.tzinfo:
        raise ValueError('유효한 조회 날짜를 입력하세요.')
    return lo, hi

def records(df):
    return df.astype(object).where(pd.notna(df), None).to_dict('records')

def finish(rows, source_file):
    df = rows.copy() if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows)
    df['source_file'] = source_file
    for col in CORE:
        if col not in df:
            df[col] = pd.NA
    for col in ['start_time','end_time']:
        df[col] = df[col].map(lambda x: str(x)+':00' if pd.notna(x) and re.fullmatch(r'\d{2}:\d{2}', str(x)) else x)
    df['session_date_known'] = df['session_date_known'].fillna(df['schedule_method'].eq('single_date')).astype(bool)
    df['end_time_source'] = df['end_time_source'].fillna(pd.Series(['announced' if pd.notna(x) else 'unknown' for x in df.end_time],index=df.index,dtype=object))
    df['review_required'] = df['review_required'].fillna(True).astype(bool)
    return df[CORE + [x for x in df.columns if x not in CORE]].reset_index(drop=True)


# 공통 반복 일정 파서: 행사명/특정 날짜에 의존하지 않는다.
DAY_TOKEN = r'(?:주말|평일|[월화수목금토일](?:요일)?(?:\s*[,·ㆍ~～–-]?\s*[월화수목금토일](?:요일)?)*)'

def day_set(spec):
    if spec == '주말': return {5, 6}
    if spec == '평일': return set(range(5))
    spec = spec.replace('요일', '')
    result = {WEEK.index(c) for c in spec if c in WEEK}
    for a, b in re.findall(r'([월화수목금토일])\s*[~～–-]\s*([월화수목금토일])', spec):
        i, j = WEEK.index(a), WEEK.index(b)
        result.update((i+k)%7 for k in range((j-i)%7+1))
    return result


def parse_slot(raw):
    # 24:30, 25:00 같은 익일 종료 표기만 허용 (시작 시각은 0~23시).
    m = re.fullmatch(r'(.+?)\s*[~～–-]\s*(?:익일\s*)?(2[4-9]):([0-5]\d)', raw.strip())
    if m:
        st, _, _ = parse_event_time(m[1])
        if st: return st, f'{int(m[2])-24:02d}:{m[3]}:00', 1
    return parse_event_time(raw)


def recurring_schedule(raw, a, b, lo, hi, allow_multiple=False):
    """None=해석 불가, 빈 목록=해당일 기본 회차 없음.
    명시된 반복 일정만 적용하며 변동 안내는 검토 플래그로 보존한다.
    """
    text = clean(raw)
    notes = []
    def strip_note(m):
        notes.append(m[0]); return ''
    text = re.sub(r'\([^()]*(?:변동|변경|상세\s*페이지|상세\s*일정|상세\s*참고)[^()]*\)', strip_note, text)
    # 휴관, 공휴일, 취소 등 실제 일정 변경 규칙은 무시하지 않는다.
    if re.search(r'휴관|휴무|공휴일|휴일|취소|제외|미운영|특별\s*일정', text):
        return None
    review = bool(notes)
    dates = list(pd.date_range(max(a,lo), min(b,hi)))
    # 기본 시간에 특정 요일의 종료시간만 덧붙인 경우.
    override = re.fullmatch(rf'(.+?)\s*\(\s*(?P<days>{DAY_TOKEN})\s*[~～–]\s*(?P<end>.+?)\s*\)', text)
    if override:
        st,en,n = parse_slot(override[1])
        if st and en:
            ost,oend,on = parse_slot(st[:5]+'~'+override['end'])
            if ost and oend:
                days = day_set(override['days'])
                return [(d,st,oend,on,review) if d.weekday() in days else (d,st,en,n,review) for d in dates]
    rules = []
    for part in re.split(r'\s*[/|\n]\s*', text):
        part = part.strip()
        if not part: continue
        # '경관조성: 매일 ...' 등은 명시된 반복 구간만 읽는다.
        m = re.fullmatch(r'(?:[^:]+:\s*)?매일\s+(.+)', part)
        if m:
            days, slots = set(range(7)), m[1]
        else:
            m = re.fullmatch(rf'(?:매주\s*)?\(?(?P<days>{DAY_TOKEN})\)?\s*[:：]?\s+(?P<slots>.+)', part)
            if not m:
                return None
            days, slots = day_set(m['days']), m['slots']
        parsed = [parse_slot(x.strip()) for x in re.split(r'[,，·]\s*', slots)]
        if not all(x[0] for x in parsed) or (len(parsed)>1 and not allow_multiple): return None
        rules.append((days,parsed))
    if not rules: return None
    # 같은 요일에 서로 다른 규칙이 겹치면 확정하지 않는다.
    seen=set()
    for days,_ in rules:
        if days & seen: return None
        seen.update(days)
    return [(d,st,en,n,review) for d in dates for days,slots in rules if d.weekday() in days for st,en,n in slots]


def labeled_daily(raw, a, b, lo, hi):
    """일회성 일정과 명시적인 매일 운영 시간이 분리된 경우만 처리."""
    parts = re.split(r'\s*[/|\n]\s*', clean(raw))
    if len(parts)<2: return None
    daily=[]; dated=[]
    for part in parts:
        m=re.fullmatch(r'[^:]+:\s*매일\s+(.+)',part.strip())
        if m:
            slot=parse_slot(m[1]);
            if not slot[0]: return None
            daily.append(slot); continue
        m=re.fullmatch(r'[^:]+:\s*(20\d{2})\s*[.년-]\s*(\d{1,2})\s*[.월-]\s*(\d{1,2})\s*[.일]?\s+(.+)',part.strip())
        if not m: return None
        try: d=pd.Timestamp(year=int(m[1]),month=int(m[2]),day=int(m[3]))
        except ValueError: return None
        slot=parse_slot(m[4])
        if not slot[0] or not a<=d<=b: return None
        dated.append((d,*slot,True))
    if len(daily)!=1: return None
    # 별도 일회성 행사는 같은 행사 ID로 중복 카운트될 수 있어 검토 표시.
    return [(d,*daily[0],True) for d in pd.date_range(max(a,lo),min(b,hi))]+[x for x in dated if lo<=x[0]<=hi]


def announced_duration(raw):
    text=clean(raw)
    # 부가 문구가 있는 분/시간 표기 지원. 서로 다른 복수 소요시간은 보류.
    hits=list(re.finditer(r'(?:(\d+)\s*시간(?:\s*(\d+)\s*분)?|(\d+)\s*분)',text))
    if len(hits)!=1: return None
    m=hits[0]
    if re.search(r'인터미션\s*$',text[:m.start()]): return None
    n=int(m[1] or 0)*60+int(m[2] or m[3] or 0)
    return n if 0<n<1440 else None


def preprocess_culture(df, start_date, end_date=None):
    """서울시 문화행사 수집 결과에서 조회 기간의 통합용 행사 행을 생성한다."""
    lo, hi = bounds(start_date, end_date)
    rows = []
    for r in overlap_rows(records(df),lo,hi,'STRTDATE','END_DATE'):
        category = str(r.get('CODENAME') or '')
        if category != '콘서트' and not category.startswith('축제-'):
            continue
        a,b = dt(r['STRTDATE']).normalize(),dt(r['END_DATE']).normalize()
        raw = str(r.get('PRO_TIME') or '').strip()
        common = dict(name=r.get('TITLE'),typ='콘서트' if category=='콘서트' else '축제',venue=r.get('PLACE'),source='서울시 문화행사 정보',url=r.get('HMPG_ADDR'),raw=raw,oid=r.get('CODENAME') and r.get('ID'))
        lat,lon = pd.to_numeric(r.get('LAT'),errors='coerce'),pd.to_numeric(r.get('LOT'),errors='coerce')
        if not (pd.notna(lat) and pd.notna(lon) and 37.4<=lat<=37.8 and 126.7<=lon<=127.3):
            lat=lon=None
        def emit(d,e,st,en,method='single_date',overnight=None):
            row=make_row(**common,a=d,b=e,start=st,end=en,method=method)
            row.update(latitude=lat,longitude=lon,ends_next_day=overnight if overnight is not None else row['ends_next_day'],district=r.get('GUNAME'),category=category,session_date_known=method=='single_date')
            rows.append(row)
        repeated=recurring_schedule(raw,a,b,lo,hi,allow_multiple=True)
        if repeated is None:
            repeated=labeled_daily(raw,a,b,lo,hi)
        if repeated is not None:
            for d,st,en,n,review in repeated:
                emit(d,d,st,en,overnight=n)
                rows[-1]['review_required'] |= review
                rows[-1]['schedule_method']='recurring_explicit'
            continue
        st,en,n=parse_slot(raw)
        if a==b:
            daymatch=re.match(r'^\(?([월화수목금토일])(?:요일)?\)?\s+',raw)
            if daymatch and daymatch[1]!='월화수목금토일'[a.weekday()]:
                emit(a,b,None,None,'unresolved'); continue
            emit(a,b,st,en,overnight=n)
        elif raw.startswith('매일 ') and st:
            for d in pd.date_range(max(a,lo),min(b,hi)): emit(d,d,st,en,overnight=n)
        else:
            # 기간만으로 매일 개최된다고 가정하지 않음.
            emit(a,b,st,en,'unresolved',n)
    return finish(rows,'culture_events.csv')

def preprocess_olympic(df, start_date, end_date=None):
    """올림픽공원 수집 결과에서 조회 기간의 통합용 행사 행을 생성한다."""
    lo,hi=bounds(start_date,end_date)
    rows=[]
    for r in overlap_rows(records(df),lo,hi,'start_date','end_date'):
        if str(r.get('deleted')).upper()=='Y': continue
        a,b=dt(r['start_date']).normalize(),dt(r['end_date']).normalize()
        name=clean(r.get('event_name')); raw=clean(r.get('event_time_raw'))
        venue,vtype,vnote=venue_info(clean(r.get('venue_name')),clean(r.get('venue_code')).zfill(2))
        repeated=recurring_schedule(raw,a,b,lo,hi,allow_multiple=True)
        if repeated is not None:
            sessions=[(d,st,en) for d,st,en,n,review in repeated]
            method='weekday_schedule'
            note='공지된 기본 일정: 날짜별 변동 확인 필요' if any(x[4] for x in repeated) else ''
            if not sessions:
                if re.search(r'변동|변경|상세',raw):
                    sessions=[(None,None,None)]; method='unresolved'; note='기본 일정에 해당 요일 없음: 예외 일정 확인 필요'
                else: continue
        elif re.search(r'휴관|휴무|공휴일|휴일|취소|제외|미운영|특별\s*일정',raw):
            sessions,method,note=[], 'unresolved', '휴관·예외 일정 확인 필요'
        else:
            sessions,method,note=parse_sessions(SimpleNamespace(event_time_raw=raw,event_id=r.get('event_id')),a,b)
        duration=announced_duration(r.get('duration_raw'))
        if not sessions or method=='shared_time':
            sessions=[(None,None,None)]; method='unresolved'
        for d,st,en in sessions:
            if d is not None and not lo<=d<=hi: continue
            n=bool(st and en and en<st)
            calculated=False
            if d is not None and st and duration and not en:
                end=pd.Timestamp(f'{d.date()} {st}')+pd.Timedelta(minutes=duration)
                en=end.strftime('%H:%M:%S'); n=end.date()!=d.date(); calculated=True
            row=make_row(name,event_type(name),venue,d if d is not None else a,d if d is not None else b,st,en,'올림픽공원',r.get('source_url'),raw,r.get('event_id'),method,review=bool(note or vnote))
            row.update(ends_next_day=int(n),session_date_known=d is not None,end_time_source='calculated_from_announced_duration' if calculated else 'announced' if en else 'unknown',duration_minutes=duration,duration_raw=r.get('duration_raw'),review_reason='; '.join(x for x in [note,vnote] if x))
            rows.append(row)
    return finish(rows,'olympic_events.csv')

def preprocess_stadium(df, start_date, end_date=None):
    """서울시 체육시설 수집 결과에서 조회 기간의 통합용 행사 행을 생성한다."""
    lo,hi=bounds(start_date,end_date)
    return finish(stadium_rows(records(df),lo,hi),'stadium_events.csv')

def preprocess_sisul(df, start_date, end_date=None):
    """서울시설공단 수집 결과에서 조회 기간의 통합용 행사 행을 생성한다."""
    lo,hi=bounds(start_date,end_date)
    return finish(sisul_rows(records(df),lo,hi),'sisul_events.csv')

if __name__ == '__main__':
    # 단독 실행 테스트: 수집 함수 호출, 출처별 전처리 결과 출력 (CSV 저장 없음)
    if __package__:
        from .live_culture_collection import collect_culture_events
        from .live_stadium_collection import collect_stadium_events
        from .live_olympic_collection import collect_olympic_events
        from .live_sisul_collection import collect_sisul_events
    else:
        from live_culture_collection import collect_culture_events
        from live_stadium_collection import collect_stadium_events
        from live_olympic_collection import collect_olympic_events
        from live_sisul_collection import collect_sisul_events
    target=input('조회 날짜(YYYY-MM-DD): ').strip()
    for label,collect,preprocess in [
        ('문화행사',collect_culture_events,preprocess_culture),
        ('체육시설',collect_stadium_events,preprocess_stadium),
        ('올림픽공원',collect_olympic_events,preprocess_olympic),
        ('서울시설공단',collect_sisul_events,preprocess_sisul),
    ]:
        print(f'\n[{label}]')
        try:
            raw=collect(target)
            df=preprocess(raw,target)
            print(f'수집 {len(raw)}건 → 전처리 {len(df)}건')
            print(df[['event_name','event_type','venue_name','start_date','end_date','start_time','end_time','schedule_method','review_required']].to_string(index=False))
        except Exception as e:
            # API 인증키가 포함된 URL을 출력하지 않는다.
            print(f'수집 또는 전처리 실패: {type(e).__name__}')
