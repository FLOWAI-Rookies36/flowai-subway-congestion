"""
Part 1: 실서비스용 서울시설공단 행사 데이터 수집
담당: A2
"""

import time
import requests
import pandas as pd

from bs4 import BeautifulSoup
from urllib.parse import urljoin


if __package__:
    from ._live_event_collection import date_bounds
else:
    from _live_event_collection import date_bounds


BASE_URL = "https://www.sisul.or.kr"

DETAIL_URL = (
    BASE_URL + "/open_content/main/schedule/detail.do"
)

USER_AGENT = "FLOWAI-Educational-Research/1.0"
REQUEST_DELAY = 2

VENUES = {
    "skydome": "고척스카이돔",
    "jangchung": "장충체육관",
    "worldcupst": "서울월드컵경기장"
}

COLUMNS = [
    "venue_name",
    "venue_code",
    "query_date",
    "schedule_title",
    "event_description",
    "related_urls",
    "source",
    "source_url"
]


def fetch_page(session, params):
    """행사 상세 페이지 요청"""

    time.sleep(REQUEST_DELAY)

    response = session.get(
        DETAIL_URL,
        params=params,
        timeout=20,
        allow_redirects=False
    )

    if response.status_code in [403, 429]:
        raise RuntimeError(
            f"서버 접근 제한: {response.status_code}"
        )

    if response.status_code != 200:
        raise RuntimeError(
            f"페이지 요청 실패: {response.status_code}"
        )

    return response


def get_event_details(
    session,
    venue_code,
    venue_name,
    date
):
    """특정 날짜 및 시설의 행사 정보 조회"""

    params = {
        "year": date.year,
        "month": date.month,
        "day": f"{date.day:02d}",
        "scd_div": venue_code,
        "site_div": "main"
    }

    response = fetch_page(session, params)

    soup = BeautifulSoup(
        response.content,
        "html.parser"
    )

    sections = soup.select("#event_list .con")

    results = []

    for section in sections:

        title_tag = section.select_one("p.tit")

        title = (
            title_tag.get_text(" ", strip=True)
            if title_tag else ""
        )

        # 행사 없음 안내 문구 제외
        if not title or "일정이 없습니다" in title:
            continue

        body_tag = section.find(
            "div",
            recursive=False
        )

        body = (
            body_tag.get_text("\n", strip=True)
            if body_tag else ""
        )

        # 행사 관련 링크 보존
        links = []

        for tag in section.select("a[href]"):

            href = tag.get("href")

            if href:
                links.append(
                    urljoin(response.url, href)
                )

        results.append({
            "venue_name": venue_name,
            "venue_code": venue_code,
            "query_date": date.strftime("%Y-%m-%d"),
            "schedule_title": title,
            "event_description": body,
            "related_urls": " | ".join(
                dict.fromkeys(links)
            ),
            "source": "서울시설공단",
            "source_url": response.url
        })

    return results


def collect_sisul_events(start_date, end_date=None):
    """지정 기간의 서울시설공단 행사 후보 수집"""

    start_date, end_date = date_bounds(start_date, end_date)

    print("\n[4. 서울시설공단 행사 일정 크롤링]")
    print(f"요청 날짜 범위: {start_date:%Y-%m-%d} ~ {end_date:%Y-%m-%d}")
    print(f"실제 수집 범위: {start_date:%Y-%m-%d} ~ {end_date:%Y-%m-%d} (일별·시설별 조회)")
    all_events = []

    dates = pd.date_range(
        start_date,
        end_date,
        freq="D"
    )

    with requests.Session() as session:

        session.headers.update({
            "User-Agent": USER_AGENT
        })

        for date in dates:
            print(f"  [조회일 {date:%Y-%m-%d}]")

            for venue_code, venue_name in VENUES.items():

                events = get_event_details(
                    session,
                    venue_code,
                    venue_name,
                    date
                )

                print(f"    {venue_name}: {len(events)}건")

                all_events.extend(events)

    df = pd.DataFrame(
        all_events,
        columns=COLUMNS
    )

    print(f"전체 원본 수집 건수(페이지에서 추출한 행사 일정): {len(df)}건")

    # 동일 대관 일정 및 상세 내용 중복 제거
    df = df.drop_duplicates(
        subset=[
            "venue_name",
            "schedule_title",
            "event_description"
        ]
    )

    print(f"중복 제거 후: {len(df)}건")
    return df.reset_index(drop=True)


# 단독 실행 테스트
if __name__ == "__main__":

    target_date = input(
        "조회 날짜(YYYY-MM-DD): "
    )

    df = collect_sisul_events(target_date)

    if not df.empty:

        columns = [
            "query_date",
            "venue_name",
            "schedule_title",
            "event_description"
        ]

        print(
            df[columns].to_string(index=False)
        )