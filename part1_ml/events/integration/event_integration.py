"""Part 1: 행사 데이터 통합 및 중복 제거 (담당: A2)."""
import re
import unicodedata
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path

import pandas as pd

if __package__:
    from .event_station_mapping import map_events, enrich_scale
else:
    from event_station_mapping import map_events, enrich_scale

BASE_DIR = Path(__file__).resolve().parents[3]
FILES = ['baseball_events.csv', 'culture_events.csv', 'sisul_events.csv', 'olympic_events.csv']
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

def load_events(data_dir):
    frames = []
    for filename in FILES:
        df = pd.read_csv(data_dir / filename, encoding='utf-8-sig')
        # 원본 행사 ID와 행 번호 보존 (최종 매핑용 ID와 분리)
        df = df.rename(columns={'event_id': 'original_event_id'})
        df['source_file'] = filename
        df['source_row'] = df.index
        for col in CORE:
            if col not in df:
                df[col] = pd.NA
        for col in ['event_name','venue_name','event_type']:
            df[col] = df[col].astype('string').str.strip()
        df['venue_name_original'] = df['venue_name']
        df['venue_name'] = df['venue_name'].replace(VENUE_ALIASES)
        for col in ['start_date','end_date']:
            df[col] = pd.to_datetime(df[col], errors='coerce').dt.strftime('%Y-%m-%d')
        for col in ['start_time','end_time']:
            df[col] = df[col].map(normalize_time)
        df['ends_next_day'] = df['ends_next_day'].astype('string').str.lower().map({'true':1,'false':0,'1':1,'0':0,'1.0':1,'0.0':0}).astype('Int64')
        df['review_required'] = df['review_required'].astype('string').str.lower().map({'true':True,'false':False,'1':True,'0':False}).astype('boolean')
        if filename == 'baseball_events.csv':
            df['schedule_method'] = 'single_date'
        print(f'{filename}: {len(df)}행')
        frames.append(df)
    return pd.concat(frames, ignore_index=True)

def team_key(a, b):
    return '|'.join(sorted([str(a).strip().upper(), str(b).strip().upper()]))

def find_duplicate_candidates(df):
    """날짜가 겹치는 행사 중 중복 의심 쌍을 추출합니다."""
    candidates = []
    valid = df[df.start_date.notna() & df.end_date.notna()
               & df._name_key.ne('')]
    cols = ['start_date','end_date','_name_key','_venue_key','start_time','source_file']
    records = list(valid[cols].itertuples(index=True, name=None))
    for a, b in combinations(records, 2):
        i, start_a, end_a, name_a, venue_a, time_a, file_a = a
        j, start_b, end_b, name_b, venue_b, time_b, file_b = b
        if end_a < start_b or end_b < start_a:
            continue
        same_venue = bool(venue_a) and venue_a == venue_b
        same_date = start_a == start_b
        similarity = SequenceMatcher(None, name_a, name_b, autojunk=False).ratio()
        contains = min(len(name_a), len(name_b)) >= 5 and (name_a in name_b or name_b in name_a)
        # 기존 날짜·시설 일치 검사도 유지
        same_slot = same_venue and same_date and file_a != file_b
        if not ((same_venue and (similarity >= 0.8 or contains))
                or similarity >= 0.95 or same_slot):
            continue
        if not same_venue:
            reason = '유사 행사명, 장소 확인 필요'
        elif same_date and pd.notna(time_a) and pd.notna(time_b) and time_a != time_b:
            reason = '별개 회차 또는 시간 불일치'
        elif contains:
            reason = '행사명 포함 관계 및 개최 기간 중복'
        elif similarity >= 0.8:
            reason = '행사명 유사 및 개최 기간 중복'
        else:
            reason = '다른 출처의 동일 시작일·시설'
        candidates.append((i, j, round(similarity, 4), reason))
    return candidates

def read_manual_decisions(path):
    """기존 검토 기록을 먼저 읽어 재실행 시 판단을 보존합니다."""
    if not path.exists():
        return {}
    try:
        log = pd.read_csv(path, encoding='utf-8-sig', dtype=str, keep_default_na=False)
    except UnicodeDecodeError:
        log = pd.read_csv(path, encoding='cp949', dtype=str, keep_default_na=False)
    decisions = {}
    for _, row in log[log['method'].eq('manual')].iterrows():
        key = pair_key(row)
        if key in decisions:
            raise ValueError(f'중복 검토 기록이 두 번 존재합니다: {key}')
        if row['decision'] not in {'pending','keep_both','removed_a','removed_b','uncertain'}:
            raise ValueError(f'잘못된 decision: {row["decision"]}')
        decisions[key] = row.to_dict()
    return decisions


def pair_key(record):
    # 통합 ID 대신 원본 파일, 행 번호, 행사명, 날짜, 시간, 장소를 확인
    return tuple(str(record[f'{col}_{side}']) if pd.notna(record[f'{col}_{side}']) else ''
                 for side in ['a','b'] for col in ['source_file','source_row','event_name',
                 'start_date','end_date','start_time','end_time','venue_name'])


def integrate_events(data_dir=BASE_DIR / 'data'):
    """출처별 행사를 통합하고 수작업 중복 판단을 적용한 뒤 역과 규모를 연결한다."""
    data_dir = Path(data_dir)
    events_dir = data_dir / 'events'
    reference_dir = events_dir / 'reference'
    log_path = reference_dir / 'duplicate_log.csv'
    manual_decisions = read_manual_decisions(log_path)
    df = load_events(events_dir / 'processed')
    initial = len(df)
    df['merged_source_records'] = df['source_file'] + ':' + df['source_row'].astype(str)
    df['merged_sources'] = df['source']
    df['merged_source_urls'] = df['source_url'].fillna('')
    df['integration_note'] = ''
    df['duplicate_review'] = False
    removed = set()
    duplicate_log = []
    log_fields = ['event_name','event_type','start_date','end_date','start_time',
                  'end_time','venue_name','source_file','source_row','source_url',
                  'event_time_raw','event_description','original_event_id']

    def record_duplicate(a, b, method, decision, reason, similarity=None):
        record = {'method': method, 'decision': decision,
                  'reason': reason, 'similarity': similarity, 'manual_note': ''}
        for label, idx in [('a', a), ('b', b)]:
            for col in log_fields:
                record[f'{col}_{label}'] = df.at[idx,col] if col in df else pd.NA
        duplicate_log.append(record)
        return record


    def merge_rows(keep, other, note, manual=False):
        # 우선 출처의 정보를 유지하고 빈 항목만 보완
        conflicts = []
        for col in ['start_time','end_time']:
            a,b = df.at[keep,col],df.at[other,col]
            if pd.notna(a) and pd.notna(b) and a != b:
                conflicts.append(f'{col}: {a} / {b}')
        reason = note
        if conflicts:
            reason += ' (시간 불일치: ' + ', '.join(conflicts) + ')'
        # 병합 전 원본 값을 기록
        if not manual:
            record_duplicate(keep, other, 'auto', 'removed_b', reason)
        # 시작 시간이 충돌하면 다른 출처 종료시간을 섞지 않음
        for col in ['latitude','longitude','source_url','start_time','end_time','ends_next_day','home_team','away_team','attendance']:
            if manual and col not in ['source_url']:
                continue
            if col in ['end_time','ends_next_day'] and conflicts:
                continue
            if pd.isna(df.at[keep,col]) and pd.notna(df.at[other,col]):
                df.at[keep,col] = df.at[other,col]
        for col in ['merged_source_records','merged_sources','merged_source_urls']:
            values = [str(v) for v in [df.at[keep,col],df.at[other,col]] if pd.notna(v) and str(v)]
            df.at[keep,col] = ' | '.join(dict.fromkeys(values))
        df.at[keep,'integration_note'] += ('; ' if df.at[keep,'integration_note'] else '') + note
        if conflicts:
            df.at[keep,'integration_note'] += ' (시간 불일치: ' + ', '.join(conflicts) + ')'
            df.at[keep,'duplicate_review'] = True
        removed.add(other)

    # 1. 정규리그 야구 중복: 시범경기, 서머리그 등은 별도 유지
    lookup = {}
    for i,r in df[df.source_file.eq('baseball_events.csv')].iterrows():
        if pd.notna(r.home_team) and pd.notna(r.away_team):
            key = (r.start_date,r.venue_name,team_key(r.home_team,r.away_team))
            lookup.setdefault(key,[]).append(i)
    for i,r in df[df.source_file.eq('sisul_events.csv')].iterrows():
        match = re.fullmatch(r'2025 KBO 프로야구 (\S+) vs (\S+)', str(r.event_name))
        if match:
            key = (r.start_date,r.venue_name,team_key(*match.groups()))
            candidates = lookup.get(key,[])
            if len(candidates) == 1:
                merge_rows(candidates[0],i,'정규리그 야구 중복')
    baseball_removed = len(removed)

    # 2. 일반 행사: 정확한 일정과 이름이 일치하는 출처 간 중복만 병합
    df['_name_key'] = df.event_name.map(normalize_name)
    df['_venue_key'] = df.venue_name.map(normalize_name)
    keys = ['_name_key','_venue_key','event_type','start_date','end_date','start_time']
    active = df.drop(index=list(removed))
    eligible = active[active.start_time.notna() & active.start_date.notna() & active.end_date.notna() & active._name_key.ne('') & active._venue_key.ne('')]
    for _,g in eligible.groupby(keys,dropna=False):
        if len(g) < 2 or g.source_file.nunique() != len(g):
            continue
        # 종료시간 충돌 시 자동 병합하지 않음
        if g.end_time.nunique() > 1:
            df.loc[g.index,'duplicate_review'] = True
            continue
        # 시작/종료 정보와 일정 근거가 상세한 행 우선
        priority = {'olympic_events.csv':0,'baseball_events.csv':1,'culture_events.csv':2,'sisul_events.csv':3}
        keep = min(g.index,key=lambda i:(pd.isna(df.at[i,'end_time']),priority[df.at[i,'source_file']]))
        for i in g.index:
            if i != keep:
                merge_rows(keep,i,'일반 행사 정확 일치')
    exact_removed = len(removed)-baseball_removed
    df = df.drop(index=list(removed)).copy()

    # 3. 중복 후보를 재생성하고 기존 수작업 판단과 연결
    candidates = find_duplicate_candidates(df)
    matched = set()
    manual_merges = []
    protected = set()
    for i, j, similarity, reason in candidates:
        record = record_duplicate(i, j, 'manual', 'pending', reason, similarity)
        key = pair_key(record)
        previous = manual_decisions.get(key)
        if previous is not None:
            matched.add(key)
            record['decision'] = previous['decision']
            record['manual_note'] = previous.get('manual_note', '')
        decision = record['decision']
        if decision == 'removed_a':
            manual_merges.append((j, i, record['manual_note']))
        elif decision == 'removed_b':
            manual_merges.append((i, j, record['manual_note']))
        else:
            protected.update([i, j])
            if decision in {'pending', 'uncertain'}:
                df.loc[[i,j], 'duplicate_review'] = True

    # 원본 변경으로 기록 연결에 실패하면 기존 CSV를 덮어쓰지 않음
    unmatched = set(manual_decisions) - matched
    if unmatched:
        raise ValueError(f'기존 검토 기록 {len(unmatched)}쌍을 연결하지 못했습니다. 원본 CSV 변경 여부를 확인하세요.')
    targets = [other for _, other, _ in manual_merges]
    keepers = {keep for keep, _, _ in manual_merges}
    if len(set(targets)) != len(targets) or set(targets) & (keepers | protected):
        raise ValueError('수작업 판단 간 충돌이 있습니다. duplicate_log.csv를 확인하세요.')
    for keep, other, note in manual_merges:
        merge_rows(keep, other, '수작업 중복 제거: ' + note, manual=True)
    df = df.drop(index=targets).copy()
    manual_removed = len(targets)
    manual_records = [r for r in duplicate_log if r['method'] == 'manual']
    verified = sum(r['decision'] != 'pending' for r in manual_records)
    uncertain = sum(r['decision'] == 'uncertain' for r in manual_records)
    kept = sum(r['decision'] == 'keep_both' for r in manual_records)

    df = df.drop(columns=['_name_key','_venue_key'])
    df = df.sort_values(['start_date','start_time','venue_name','event_name','source_file','source_row'],na_position='last').reset_index(drop=True)
    df.insert(0,'event_id',[f'EVT{i:05d}' for i in range(1,len(df)+1)])
    first = ['event_id'] + CORE
    df = df[first + [c for c in df.columns if c not in first]]
    assert len(df) == initial - len(removed)
    assert df.event_id.is_unique
    output = events_dir / 'final' / 'integrated_events.csv'
    # 중복 검토 결과를 보존한 상태에서 역 및 규모 매핑까지 완료
    df = enrich_scale(map_events(data_dir, events=df), reference_dir / 'venue_capacity.csv')
    output.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output, index=False, encoding='utf-8-sig')
    log_cols = ['method','decision','reason','similarity'] + [
        f'{col}_{label}' for label in ['a','b'] for col in log_fields] + ['manual_note']
    log_df = pd.DataFrame(duplicate_log, columns=log_cols)
    log_df.to_csv(log_path, index=False, encoding='utf-8-sig')
    print('\n[통합 결과]')
    print('통합 전:',initial)
    print('야구 중복 제거:',baseball_removed)
    print('일반 행사 중복 제거:',exact_removed)
    print('통합 후:',df.shape)
    print('중복 검토 표시:',int(df.duplicate_review.sum()))
    print('\n[행사 유형별 건수]')
    print(df.event_type.value_counts(dropna=False))
    print('\n[시간 불일치 및 병합 내역]')
    print(df.loc[df.integration_note.str.contains('시간 불일치',regex=False),['event_name','start_date','integration_note']].to_string(index=False))
    print('\n[주요 컬럼 결측치]')
    print(df[CORE].isna().sum())
    print('\n[중복 제거 및 검토 통계]')
    print('자동 중복 제거:', baseball_removed + exact_removed, '행')
    print('수작업 검토 후보:', len(candidates), '쌍')
    print('수작업 검증 완료:', verified, '쌍')
    print('별개 행사 유지:', kept, '쌍')
    print('판단 보류:', uncertain, '쌍')
    print('미검토:', len(candidates)-verified, '쌍')
    print('수작업 중복 제거:', manual_removed, '행')
    print('전체 제거:', len(removed), '행')
    print('최종 행사 데이터:', len(df), '행')
    print('중복 이력 저장:', log_path)
    print('저장:',output)
    return df

if __name__ == '__main__':
    integrate_events()
