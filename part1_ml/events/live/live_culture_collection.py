"""
Part 1: 실서비스용 서울시 문화행사 데이터 수집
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

SERVICE_NAME = "culturalEventInfo"
PAGE_SIZE = 1000
REQUEST_DELAY = 1


def request_page(session, service_key, start, end):
    """서울시 문화행사 API 페이지 조회"""

    return request_seoul_page(session, service_key, SERVICE_NAME, start, end)


def collect_culture_events(start_date, end_date=None):
    """지정 기간의 서울시 문화행사 후보 데이터를 수집"""

    service_key = seoul_api_key()
    start_date, end_date = date_bounds(start_date, end_date)
    print("\n[1. 서울시 문화행사 API]")
    print(f"요청 날짜 범위: {start_date:%Y-%m-%d} ~ {end_date:%Y-%m-%d}")
    print("실제 수집 범위: API 전체 기간 (수집 후 요청 날짜로 필터링)")
    with requests.Session() as session:
        df = collect_seoul_rows(session, request_page, service_key, PAGE_SIZE, REQUEST_DELAY)

    print(f"전체 원본 수집 건수: {len(df)}건")
    if df.empty:
        print("날짜·행사 유형 필터링 및 중복 제거 후: 0건")
        return df

    # 날짜 비교용 컬럼
    event_start = pd.to_datetime(
        df["STRTDATE"],
        errors="coerce"
    ).dt.normalize()

    event_end = pd.to_datetime(
        df["END_DATE"],
        errors="coerce"
    ).dt.normalize()

    # 요청 기간과 개최 기간이 겹치는 행사 추출
    df = df[
        (event_start <= end_date)
        & (event_end >= start_date)
        & (event_start <= event_end)
    ].copy()

    # 기존 학습용 데이터와 동일한 유형 필터링
    df = df[
        df["CODENAME"].eq("콘서트")
        | df["CODENAME"].str.startswith(
            "축제-", na=False
        )
    ].copy()

    # 동일 행사 데이터 중복 제거
    df = df.drop_duplicates(
        subset=[
            "TITLE",
            "PLACE",
            "STRTDATE",
            "END_DATE",
            "PRO_TIME"
        ]
    )

    print(f"날짜·행사 유형 필터링 및 중복 제거 후: {len(df)}건")
    return df.reset_index(drop=True)


# 단독 실행 테스트
if __name__ == "__main__":

    target_date = input(
        "조회 날짜(YYYY-MM-DD): "
    )

    df = collect_culture_events(target_date)

    if not df.empty:

        columns = [
            "TITLE",
            "CODENAME",
            "PLACE",
            "STRTDATE",
            "END_DATE",
            "PRO_TIME"
        ]

        print(
            df[columns].to_string(index=False)
        )