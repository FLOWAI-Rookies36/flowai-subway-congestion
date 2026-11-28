"""
Part 1: 서울시설공단 공연 및 행사 일정 수집 모듈 (담당: A2)
"""

import re
import time
import requests
import pandas as pd

from bs4 import BeautifulSoup
from pathlib import Path
from urllib.robotparser import RobotFileParser
from urllib.parse import urljoin


# 1. 기본 설정
BASE_DIR = Path(__file__).resolve().parent.parent
BASE_URL = "https://www.sisul.or.kr"

LIST_URL = BASE_URL + "/open_content/main/schedule/list.do"
DETAIL_URL = BASE_URL + "/open_content/main/schedule/detail.do"

USER_AGENT = "FLOWAI-Educational-Research/1.0"

YEAR = 2025
REQUEST_DELAY = 2

VENUES = {
    "skydome": "고척스카이돔",
    "jangchung": "장충체육관",
    "worldcupst": "서울월드컵경기장",
}

MONTHS = range(1, 13)

session = requests.Session()
session.headers.update({
    "User-Agent": USER_AGENT
})


# 2. robots.txt 확인
robots_response = session.get(
    BASE_URL + "/robots.txt",
    timeout=15,
    allow_redirects=False,
)

if robots_response.status_code != 200:
    raise RuntimeError("robots.txt 확인 실패")

rp = RobotFileParser()
rp.parse(robots_response.text.splitlines())

print("[robots.txt 확인 완료]")

time.sleep(REQUEST_DELAY)


# 3. 안전한 페이지 요청 함수
def fetch_page(url, params):

    request_url = requests.Request(
        "GET",
        url,
        params=params,
    ).prepare().url

    if not rp.can_fetch(USER_AGENT, request_url):
        raise RuntimeError(
            "robots.txt 접근 제한: " + request_url
        )

    time.sleep(REQUEST_DELAY)

    response = session.get(
        url,
        params=params,
        timeout=20,
        allow_redirects=False,
    )

    if response.status_code in [403, 429]:
        raise RuntimeError(
            f"접근 제한 발생: {response.status_code}"
        )

    if response.status_code != 200:
        raise RuntimeError(
            f"페이지 요청 실패: {response.status_code}"
        )

    return response


# 4. 월별 달력에서 행사 표시 날짜 추출
def get_event_days(venue_code, month):

    params = {
        "year": YEAR,
        "month": month,
        "scd_div": venue_code,
        "site_div": "main",
    }

    response = fetch_page(LIST_URL, params)

    soup = BeautifulSoup(
        response.content,
        "html.parser",
    )

    days = []

    for tag in soup.select(".calendar a[onclick]"):

        # 행사 아이콘이 있는 날짜만 선택
        if not tag.find("img"):
            continue

        onclick = tag.get("onclick", "")

        match = re.search(
            r"thisSchedule\('(\d+)','(\d+)','(\d+)'",
            onclick,
        )

        if match:
            year, found_month, day = match.groups()

            if (
                int(year) == YEAR
                and int(found_month) == month
            ):
                days.append(int(day))

    return sorted(set(days))


# 5. 날짜별 행사 상세정보 수집
def get_event_details(venue_code, venue_name, month, day):

    params = {
        "year": YEAR,
        "month": month,
        "day": f"{day:02d}",
        "scd_div": venue_code,
        "site_div": "main",
    }

    response = fetch_page(DETAIL_URL, params)

    soup = BeautifulSoup(
        response.content,
        "html.parser",
    )

    event_sections = soup.select("#event_list .con")

    results = []

    for section in event_sections:

        title_tag = section.select_one("p.tit")

        title = (
            title_tag.get_text(" ", strip=True)
            if title_tag else ""
        )

        body_tag = section.find("div", recursive=False)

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
            "query_date": f"{YEAR}-{month:02d}-{day:02d}",
            "schedule_title": title,
            "event_description": body,
            "related_urls": " | ".join(
                dict.fromkeys(links)
            ),
            "source": "서울시설공단",
            "source_url": response.url,
        })

    return results


# 6. 전체 공연장 일정 수집
def collect_sisul_events():

    all_events = []
    seen = set()

    save_path = BASE_DIR / "data/raw/sisul_events_raw.csv"
    save_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    try:

        for venue_code, venue_name in VENUES.items():

            print(f"\n===== {venue_name} =====")

            for month in MONTHS:

                days = get_event_days(
                    venue_code,
                    month,
                )

                print(
                    f"{YEAR}년 {month}월 "
                    f"행사 표시 날짜: {len(days)}개"
                )

                for day in days:

                    events = get_event_details(
                        venue_code,
                        venue_name,
                        month,
                        day,
                    )

                    new_count = 0

                    for event in events:

                        # 동일 대관 일정 및 본문 중복 제거
                        key = (
                            event["venue_name"],
                            event["schedule_title"],
                            event["event_description"],
                        )

                        if key in seen:
                            continue

                        seen.add(key)
                        all_events.append(event)
                        new_count += 1

                    print(
                        f"{month:02d}/{day:02d} | "
                        f"조회: {len(events)}개 | "
                        f"신규: {new_count}개 | "
                        f"누적: {len(all_events)}개"
                    )

    finally:

        # 오류 또는 중단이 발생해도 수집된 결과 저장
        columns = [
            "venue_name",
            "venue_code",
            "query_date",
            "schedule_title",
            "event_description",
            "related_urls",
            "source",
            "source_url",
        ]

        df = pd.DataFrame(
            all_events,
            columns=columns,
        )

        df.to_csv(
            save_path,
            index=False,
            encoding="utf-8-sig",
        )

        print("\n[수집 데이터 저장]")
        print("수집 건수:", len(df))
        print("저장 경로:", save_path)

    return df


if __name__ == "__main__":

    df = collect_sisul_events()

    if not df.empty:

        print("\n[공연장별 수집 건수]")
        print(df["venue_name"].value_counts())

        print("\n[행사 일정 목록]")
        print(
            df[[
                "venue_name",
                "query_date",
                "schedule_title",
            ]].to_string(index=False)
        )