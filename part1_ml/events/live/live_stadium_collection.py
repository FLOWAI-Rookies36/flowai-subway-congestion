"""
Part 1: 실서비스용 서울시 체육시설 공연행사 수집
담당: A2
"""

import requests
import pandas as pd

if __package__:
    from ._live_event_collection import (
        collect_seoul_rows,
        date_bounds,
        request_seoul_page,
        seoul_api_key,
    )
else:
    from _live_event_collection import (
        collect_seoul_rows,
        date_bounds,
        request_seoul_page,
        seoul_api_key,
    )

SERVICE_NAME = "stadiumScheduleInfo"
PAGE_SIZE = 1000
REQUEST_DELAY = 1


def request_page(session, service_key, start, end):
    """서울시 체육시설 공연행사 API 페이지 조회"""

    return request_seoul_page(session, service_key, SERVICE_NAME, start, end)


def collect_stadium_events(start_date, end_date=None):
    """지정 기간의 체육시설 공연행사 후보 수집"""

    service_key = seoul_api_key()
    start_date, end_date = date_bounds(start_date, end_date)
    print("\n[2. 서울시 체육시설 일정 API]")
    print(f"요청 날짜 범위: {start_date:%Y-%m-%d} ~ {end_date:%Y-%m-%d}")
    print("실제 수집 범위: API 전체 기간 (수집 후 요청 날짜로 필터링)")
    with requests.Session() as session:
        df = collect_seoul_rows(session, request_page, service_key, PAGE_SIZE, REQUEST_DELAY)

    print(f"전체 원본 수집 건수: {len(df)}건")
    if df.empty:
        print("날짜 필터링 및 중복 제거 후: 0건")
        return df

    # 날짜 형식 변환
    event_start = pd.to_datetime(
        df["SDATE"],
        format="%Y%m%d",
        errors="coerce"
    )

    event_end = pd.to_datetime(
        df["EDATE"],
        format="%Y%m%d",
        errors="coerce"
    )

    # 요청 기간과 겹치는 행사 추출
    df = df[
        (event_start <= end_date)
        & (event_end >= start_date)
        & (event_start <= event_end)
    ].copy()

    # 같은 행사 번호라도 날짜나 시간이 다르면 별도 회차로 보존.
    df = df.drop_duplicates(
        subset=[
            column for column in ("SCH_SEQ", "TITLE", "CODE_TITLE_B", "SDATE", "EDATE", "USE_TIME")
            if column in df
        ]
    )

    print(f"날짜 필터링 및 중복 제거 후: {len(df)}건")
    return df.reset_index(drop=True)


# 단독 실행 테스트
if __name__ == "__main__":

    target_date = input(
        "조회 날짜(YYYY-MM-DD): "
    )

    df = collect_stadium_events(target_date)

    if not df.empty:

        columns = [
            "SCH_SEQ",
            "TITLE",
            "CODE_TITLE_A",
            "CODE_TITLE_B",
            "SDATE",
            "EDATE",
            "USE_TIME"
        ]

        print(
            df[columns].to_string(index=False)
        )