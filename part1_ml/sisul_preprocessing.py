"""
Part 1: 서울시설공단 공연 및 행사 일정 전처리 모듈 (담당: A2)
"""

import re
from pathlib import Path
from datetime import date
import pandas as pd


# 1. 기본 설정
BASE_DIR = Path(__file__).resolve().parent.parent
YEAR = 2025

DATE = r'(?:(\d{4})\s*\.\s*)?(\d{1,2})\s*[.월]\s*(\d{1,2})\s*(?:[.일])?\s*(?:\([월화수목금토일]\))?'

END = r'(?:(\d{4})\s*\.\s*)?(?:(\d{1,2})\s*[.월]\s*)?(\d{1,2})\s*(?:[.일])?\s*(?:\([월화수목금토일]\))?'

RANGE = re.compile(
    DATE + r'(?:\s*[~～]\s*' + END + r')?'
)

TIME = re.compile(
    r'(?<!\d)([01]?\d|2[0-3])\s*:\s*([0-5]\d)(?!\d)'
    r'|(?<!\d)([01]?\d|2[0-3])\s*시(?:\s*([0-5]?\d)\s*분)?'
)

COLUMNS = [
    'event_name',
    'event_type',
    'start_date',
    'end_date',
    'start_time',
    'end_time',
    'venue_name',
    'source',
    'source_url',
    'time_source',
    'review_required',
    'raw_row',
    'schedule_title',
    'event_description'
]


# 2. 행사 날짜 추출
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


# 3. 행사 시간 추출
def times_in(text):

    return [
        f'{int(a or c):02d}:{int(b or d or 0):02d}:00'
        for a, b, c, d in TIME.findall(text)
    ]


# 4. 서울시설공단 데이터 전처리
def preprocess_sisul_data(
    raw_path=BASE_DIR / 'data/raw/sisul_events_raw.csv',
    save_path=BASE_DIR / 'data/sisul_events.csv'
):

    raw = pd.read_csv(
        raw_path,
        encoding='utf-8-sig'
    ).fillna('')

    rows = []
    review = []

    for idx, r in raw.iterrows():

        title = str(r.schedule_title)

        body = re.sub(
            r'[^\S\n]+',
            ' ',
            str(r.event_description)
        ).strip()

        lines = [
            s.strip()
            for s in body.splitlines()
            if s.strip()
        ]

        venue = r.venue_name

        # 대관 시작일과 종료일 추출
        bounds = re.match(
            r'\[(\d{4}\.\d{2}\.\d{2})\s*~\s*(\d{4}\.\d{2}\.\d{2})\]',
            title
        )

        # 제외 및 검토 기록 내부 관리
        def flag(reason):

            review.append({
                'raw_row': idx + 1,
                'venue_name': venue,
                'schedule_title': title,
                'reason': reason,
                'event_description': body,
                'source_url': r.source_url
            })

        if not bounds:

            flag('대관 날짜 형식 미확인')
            continue

        lo, hi = [
            date.fromisoformat(s.replace('.', '-'))
            for s in bounds.groups()
        ]

        label = (
            title[bounds.end():]
            .strip()
            .replace('[서울월드컵경기장]', '')
            .strip()
        )

        # 행사 데이터 생성
        def emit(
            name,
            kind,
            days,
            start=None,
            end=None,
            check=False,
            place=None
        ):

            for day in sorted(set(days)):

                if day.year != YEAR:
                    continue

                rows.append({
                    'event_name': name,
                    'event_type': kind,
                    'start_date': day.isoformat(),
                    'end_date': day.isoformat(),
                    'start_time': start,
                    'end_time': end,
                    'venue_name': place or venue,
                    'source': r.source,
                    'source_url': r.source_url,
                    'time_source': (
                        'actual' if start and end
                        else 'start_only' if start
                        else 'unknown'
                    ),
                    'review_required': check,
                    'raw_row': idx + 1,
                    'schedule_title': title,
                    'event_description': body
                })

        # 시설 정비, 훈련, 촬영 등 제외
        if (
            re.search(
                r'정비|보수공사|소방점검|홈구단 훈련|방송촬영|무관중',
                label
            )
            or re.match(r'방송촬영', body)
        ):

            flag('시설 작업·훈련·촬영 제외')
            continue

        # ==========================================
        # 5. 고척스카이돔
        # ==========================================
        if venue == '고척스카이돔':

            # 여러 공연이 포함된 복합 대관 일정
            if '문화행사 등 대관' in label:

                concerts = [
                    (
                        '임영웅 리사이틀',
                        '임영웅 리사이틀 RE:CITAL',
                        '2025.1.2~1.4'
                    ),
                    (
                        'SMTOWN LIVE',
                        'SMTOWN LIVE 2025 in SEOUL',
                        '2025.1.11~1.12'
                    ),
                    (
                        'NCT 127 4TH TOUR',
                        'NCT 127 THE MOMENTUM',
                        '2025.1.18~1.19'
                    )
                ]

                for keyword, name, ds in concerts:

                    if keyword in body and dates_in(ds, lo, hi):

                        emit(
                            name,
                            '콘서트',
                            dates_in(ds, lo, hi),
                            check=True
                        )

                flag(
                    '복합 공지: 2025년 공연 3종 수동 규칙 적용, '
                    '실제 개최 여부 확인'
                )

                continue

            # 행사명이 불명확한 일정 제외
            if label == '행사 예정':

                flag(
                    '행사명 또는 공개 관람 여부 미확인 '
                    '(다른 일정과 중복 가능)'
                )

                continue

            # 일반 콘서트
            if label == '문화행사':

                for line in lines[1:]:

                    if line.startswith('행사일'):

                        emit(
                            lines[0],
                            '콘서트',
                            dates_in(line, lo, hi),
                            check=True
                        )

                continue

            # 프로야구 및 서머리그
            if 'KBO 프로야구' in label or '서머리그' in label:

                match = re.search(
                    r'대\s*진\s*:\s*(.*?)\s*일\s*정\s*:',
                    body,
                    re.S
                )

                if not match:

                    match = re.search(
                        r'대\s*진\s*:\s*(.*)',
                        body,
                        re.S
                    )

                matchup = (
                    ' '.join(match.group(1).split())
                    if match else ''
                )

                for line in lines:

                    ds = dates_in(line, lo, hi)
                    ts = times_in(line)

                    if ds and ts:

                        emit(
                            f'{label} {matchup}'.strip(),
                            '스포츠',
                            ds,
                            ts[0],
                            check=True
                        )

                continue

            # 축제 및 영화상영회
            if '마을축제' in body or '영화상영회' in body:

                ts = times_in(body)

                emit(
                    re.split(r'\s+\d{1,2}:', lines[0])[0],
                    '축제' if '마을축제' in body else '기타',
                    [lo],
                    ts[0] if ts else None,
                    ts[1] if len(ts) > 1 else None,
                    check=True
                )

                continue

            # 아마추어 야구 경기
            if '아마추어 베이스볼 위크' in body:

                for line in lines[1:]:

                    ds = dates_in(line, lo, hi)

                    for t in times_in(line):

                        emit(
                            lines[0],
                            '스포츠',
                            ds,
                            t,
                            check=True
                        )

                continue

            # 기타 체육경기 및 자선야구대회
            if (
                label == '체육경기'
                or '희망더하기 자선야구대회' in body
            ):

                name = label

                for line in lines:

                    if line.startswith('['):

                        name = line.strip('[]')

                    elif re.match(r'일\s*정', line):

                        if line.endswith('18'):

                            line += ':30' if ':30' in lines else ''

                        ts = times_in(line)

                        emit(
                            name,
                            '스포츠',
                            dates_in(line, lo, hi),
                            ts[0] if ts else None,
                            check=True
                        )

                continue

            # 직관 경기, 퓨처스리그, 평가전
            if (
                '직관 경기' in body
                or '퓨처스리그 챔피언' in body
                or '평가전' in label
            ):

                for line in lines:

                    if re.match(r'(경기일|일\s*정)', line):

                        ts = times_in(line)

                        emit(
                            lines[0].strip('[]'),
                            '스포츠',
                            dates_in(line, lo, hi),
                            ts[0] if ts else None,
                            check=True
                        )

                continue

            flag('관람 행사 여부 또는 상세 일정 미확인')
            continue

        # ==========================================
        # 6. 장충체육관
        # ==========================================
        if venue == '장충체육관':

            if '플레이오프 기간' in label or '연습경기' in label:

                flag('실제 공개 경기 날짜 또는 관람 여부 미확인')
                continue

            for line in lines:

                # 설치 및 철거 등 제외
                if re.search(
                    r'설치|철거|보수|정비|연습',
                    line
                ):
                    continue

                ds = dates_in(line, lo, hi)

                if not ds:
                    continue

                if '홈경기' in label:

                    kind = '스포츠'
                    name = label

                elif label == '콘서트':

                    kind = '콘서트'
                    name = '콘서트(상세명 미확인)'

                elif (
                    '문화행사' in label
                    or '일반행사' in label
                ):

                    if not re.search(r'행사', line):
                        continue

                    kind = '기타'
                    name = label

                else:
                    continue

                ts = times_in(line)

                emit(
                    name,
                    kind,
                    ds,
                    ts[0] if ts else None,
                    check=True
                )

            continue

        # ==========================================
        # 7. 서울월드컵경기장
        # ==========================================
        if venue == '서울월드컵경기장':

            kind = (
                '축제'
                if '서울스프링페스타' in label
                else '스포츠'
            )

            name = label

            matchup = re.search(
                r'대\s*진\s*:\s*([^\n(]+)',
                body
            )

            game = re.search(
                r'경\s*기\s*명\s*:\s*([^\n]+)',
                body
            )

            if game:

                name = game.group(1).strip()

            elif matchup:

                name = f'{label} {matchup.group(1).strip()}'

            elif '아이콘 매치' in body:

                name = '2025 아이콘 매치'

            # 주경기장과 보조경기장 구분
            place = (
                '서울월드컵경기장 보조경기장'
                if '보조경기장' in body
                else venue
            )

            ts = times_in(body)

            days = list(
                pd.date_range(lo, hi).date
            )

            if 'EOU컵' in label:

                for t in ts:

                    emit(
                        name,
                        kind,
                        days,
                        t,
                        check=True,
                        place=place
                    )

            else:

                end = (
                    ts[1]
                    if 'WK리그' in label and len(ts) > 1
                    else None
                )

                emit(
                    name,
                    kind,
                    days,
                    ts[0] if ts else None,
                    end,
                    check=True,
                    place=place
                )

            continue

        flag('미지원 시설')

    # ==========================================
    # 8. DataFrame 생성 및 중복 제거
    # ==========================================
    out = pd.DataFrame(
        rows,
        columns=COLUMNS
    )

    out = out.drop_duplicates(
        subset=[
            'event_name',
            'venue_name',
            'start_date',
            'start_time'
        ]
    )

    out = out.sort_values([
        'start_date',
        'venue_name',
        'start_time'
    ]).reset_index(drop=True)

    # ==========================================
    # 9. 미추출 원본 내부 검토 기록
    # ==========================================
    handled = (
        set(out.raw_row)
        | {r['raw_row'] for r in review}
    )

    for idx, r in raw.iterrows():

        if idx + 1 not in handled:

            review.append({
                'raw_row': idx + 1,
                'venue_name': r.venue_name,
                'schedule_title': r.schedule_title,
                'reason': '2025년 행사일 미추출 또는 형식 확인 필요',
                'event_description': r.event_description,
                'source_url': r.source_url
            })

    # ==========================================
    # 10. 전처리 결과 CSV 저장
    # ==========================================
    save_path = Path(save_path)

    save_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    out.to_csv(
        save_path,
        index=False,
        encoding='utf-8-sig'
    )

    return out


# 11. 메인 실행
if __name__ == '__main__':

    df = preprocess_sisul_data()

    print('전처리 결과:', df.shape)

    print('\n[공연장 및 행사 유형별 데이터 수]')
    print(
        df.groupby([
            'venue_name',
            'event_type'
        ]).size()
    )

    print('\n[결측치]')
    print(df.isna().sum())

    print('\n[저장 완료]')
    print(BASE_DIR / 'data/sisul_events.csv')