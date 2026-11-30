"""
Part 1: 실서비스용 서울시설공단 행사 데이터 수집
담당: A2
"""

import time
from collections import OrderedDict
from concurrent.futures import Future
from copy import deepcopy
from threading import Lock
import requests
import pandas as pd

from bs4 import BeautifulSoup
from urllib.parse import urljoin


if __package__:
    from ._live_event_collection import _CACHE_TTL, date_bounds
else:
    from _live_event_collection import _CACHE_TTL, date_bounds


BASE_URL = "https://www.sisul.or.kr"

DETAIL_URL = (
    BASE_URL + "/open_content/main/schedule/detail.do"
)

USER_AGENT = "FLOWAI-Educational-Research/1.0"
REQUEST_DELAY = 2
_MAX_CACHE_ENTRIES = 512
_raw_cache = OrderedDict()
_in_flight = {}
_cache_lock = Lock()
_request_lock = Lock()
_last_request_end = None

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


class SisulCollectionError(RuntimeError):
    def __init__(self, failed_requests):
        super().__init__(f"서울시설공단 수집 실패: {len(failed_requests)}개 날짜·시설")
        self.failed_requests = failed_requests


def fetch_page(session, params):
    """행사 상세 페이지 요청"""

    global _last_request_end
    with _request_lock:
        if _last_request_end is not None:
            delay = REQUEST_DELAY - (time.monotonic() - _last_request_end)
            if delay > 0:
                time.sleep(delay)
        try:
            response = session.get(
                DETAIL_URL,
                params=params,
                timeout=20,
                allow_redirects=False
            )
        finally:
            _last_request_end = time.monotonic()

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

    event_list = soup.select_one("#event_list")
    if event_list is None:
        raise ValueError("서울시설공단 응답에 일정 목록이 없습니다.")

    sections = event_list.select(".con")
    if not sections:
        message = event_list.get_text(" ", strip=True)
        if "일정이 없습니다" in message or (not message and event_list.find() is None):
            return []
        raise ValueError("서울시설공단 일정 목록 형식이 올바르지 않습니다.")

    results = []

    for section in sections:

        title_tag = section.select_one("p.tit")

        title = (
            title_tag.get_text(" ", strip=True)
            if title_tag else ""
        )

        if not title:
            raise ValueError("서울시설공단 일정 제목이 없습니다.")
        if "일정이 없습니다" in title:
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


def _cached_event_details(session, venue_code, venue_name, date):
    key = (date.date(), venue_code)
    with _cache_lock:
        now = time.monotonic()
        while _raw_cache and now - next(iter(_raw_cache.values()))[0] >= _CACHE_TTL:
            _raw_cache.popitem(last=False)
        if key in _raw_cache:
            return deepcopy(_raw_cache[key][1])
        pending = _in_flight.get(key)
        if pending is None:
            pending = _in_flight[key] = Future()
            collect = True
        else:
            collect = False

    if not collect:
        return deepcopy(pending.result())

    try:
        events = get_event_details(session, venue_code, venue_name, date)
        with _cache_lock:
            _raw_cache[key] = (time.monotonic(), events)
            if len(_raw_cache) > _MAX_CACHE_ENTRIES:
                _raw_cache.popitem(last=False)
        pending.set_result(events)
    except BaseException as error:
        pending.set_exception(error)
        raise
    finally:
        with _cache_lock:
            del _in_flight[key]
    return deepcopy(events)


def collect_sisul_events(start_date, end_date=None, *, allow_partial=False):
    """수집 실패 시 예외를 발생시킨다. 부분 허용 시 누락 키는 attrs에 담는다."""

    start_date, end_date = date_bounds(start_date, end_date)

    print("\n[4. 서울시설공단 행사 일정 크롤링]")
    print(f"요청 날짜 범위: {start_date:%Y-%m-%d} ~ {end_date:%Y-%m-%d}")
    print(f"실제 수집 범위: {start_date:%Y-%m-%d} ~ {end_date:%Y-%m-%d} (일별·시설별 조회)")
    all_events = []
    failed_requests = []
    first_error = None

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

                try:
                    events = _cached_event_details(session, venue_code, venue_name, date)
                except Exception as error:
                    if not allow_partial:
                        raise
                    failed_requests.append({
                        "query_date": date.strftime("%Y-%m-%d"),
                        "venue_code": venue_code,
                        "error": type(error).__name__,
                    })
                    if first_error is None:
                        first_error = error
                    continue

                print(f"    {venue_name}: {len(events)}건")

                all_events.extend(events)

    if failed_requests and len(failed_requests) == len(dates) * len(VENUES):
        raise SisulCollectionError(failed_requests) from first_error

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
    result = df.reset_index(drop=True)
    if failed_requests:
        result.attrs["failed_requests"] = failed_requests
    return result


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
