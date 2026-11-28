"""
Part 1: 올림픽공원 공연 공지 데이터 수집 모듈 (담당: A2)
"""

import time
import requests
import pandas as pd

from pathlib import Path
from urllib.robotparser import RobotFileParser


# 1. 기본 설정
BASE_DIR = Path(__file__).resolve().parent.parent
SAVE_DIR = BASE_DIR / "data/raw"
SAVE_DIR.mkdir(parents=True, exist_ok=True)

BASE_URL = "https://www.ksponco.or.kr"

LIST_URL = (
    BASE_URL
    + "/olympicpark/eventInfo/eventInfoListText"
    + "?mid=a20301010200"
)

AJAX_URL = (
    BASE_URL
    + "/olympicpark/eventInfo/eventInfoListTextAjax.es"
)

DETAIL_URL = (
    BASE_URL
    + "/olympicpark/eventInfo/eventInfoView.es"
    + "?mid=a20301010200&evtSeq="
)

USER_AGENT = "FLOWAI-Educational-Research/1.0"
REQUEST_DELAY = 3

YEAR = 2025

session = requests.Session()

session.headers.update({
    "User-Agent": USER_AGENT
})


# 2. robots.txt 확인
def check_robots():

    response = session.get(
        BASE_URL + "/robots.txt",
        timeout=20,
        allow_redirects=False
    )

    print("[robots.txt 상태]", response.status_code)

    if response.status_code == 404:
        print("robots.txt 제한 규칙 확인 불가")
        return

    if response.status_code != 200:
        raise RuntimeError("robots.txt 확인 실패")

    rp = RobotFileParser()
    rp.parse(response.text.splitlines())

    for url in [LIST_URL, AJAX_URL]:

        if not rp.can_fetch(USER_AGENT, url):
            raise RuntimeError(
                f"robots.txt 접근 제한: {url}"
            )

    print("robots.txt 검사 통과")


# 3. HTTP 응답 검사
def check_response(response):

    if response.status_code in [403, 429]:
        raise RuntimeError("서버 접근 제한: 수집 중단")

    if response.status_code != 200:
        raise RuntimeError(
            f"HTTP 요청 실패: {response.status_code}"
        )


# 4. 공연 목록 페이지 접속
def open_list_page():

    time.sleep(REQUEST_DELAY)

    response = session.get(
        LIST_URL,
        timeout=30,
        allow_redirects=False
    )

    check_response(response)

    print("[공연 목록 페이지 접속 성공]")


# 5. 월별 공연 목록 수집
def get_monthly_events(month):

    now_ym = f"{YEAR}{month:02d}"

    payload = {
        "nowYM": now_ym,
        "plcCd": ""
    }

    headers = {
        "Content-Type": "application/json;charset=UTF-8",
        "Accept": "application/json",
        "Referer": LIST_URL,
        "Origin": BASE_URL,
        "X-Requested-With": "XMLHttpRequest"
    }

    time.sleep(REQUEST_DELAY)

    response = session.post(
        AJAX_URL,
        json=payload,
        headers=headers,
        timeout=30,
        allow_redirects=False
    )

    check_response(response)

    result = response.json()

    # JSON 응답 구조 확인
    if (
        not isinstance(result, list)
        or not result
        or not isinstance(result[0], list)
    ):
        raise RuntimeError(
            f"{now_ym}: 예상하지 못한 응답 구조"
        )

    events = result[0]

    print(f"{now_ym} | 조회된 공연: {len(events)}건")

    return events


# 6. 필요한 데이터 추출
def extract_event(event):

    event_id = event.get("evtSeq")

    if event_id is None:
        return None

    return {
        "event_id": event_id,
        "event_name": event.get("title"),
        "start_date": event.get("beginDt"),
        "end_date": event.get("endDt"),
        "event_time_raw": event.get("tm"),
        "duration_raw": event.get("ndTm"),
        "venue_name": str(event.get("plc") or "").strip(),
        "venue_code": str(event.get("plcCd") or "").strip(),
        "ticket_price": event.get("tktPrc"),
        "organizer": event.get("spns"),
        "goods_code": event.get("goodsCd"),
        "ticket_url": event.get("rsvLink"),
        "deleted": event.get("delYn"),
        "source": "올림픽공원",
        "source_url": DETAIL_URL + str(event_id)
    }


# 7. 2025년 전체 공연 수집
def collect_olympic_events():

    all_events = []
    completed_months = []

    try:

        check_robots()
        open_list_page()

        for month in range(1, 13):

            events = get_monthly_events(month)

            for event in events:

                if not isinstance(event, dict):
                    continue

                row = extract_event(event)

                if row is not None:
                    all_events.append(row)

            completed_months.append(month)

    except (requests.RequestException, RuntimeError, ValueError) as e:

        print("\n[수집 중단]")
        print(e)

    finally:

        if not all_events:
            print("수집된 데이터 없음")
            return

        df = pd.DataFrame(all_events)

        print("\n[중복 제거 전]", df.shape)

        # 공연 고유 번호 기준 중복 제거
        df = df.drop_duplicates(
            subset=["event_id"]
        ).copy()

        print("[중복 제거 후]", df.shape)

        # 날짜 형식 변환
        df["start_date"] = pd.to_datetime(
            df["start_date"],
            errors="coerce"
        )

        df["end_date"] = pd.to_datetime(
            df["end_date"],
            errors="coerce"
        )

        # 2025년과 개최 기간이 겹치는 행사만 선택
        df = df[
            (df["start_date"] <= "2025-12-31")
            & (df["end_date"] >= "2025-01-01")
        ].copy()

        # 삭제된 행사 제외
        df = df[df["deleted"] != "Y"].copy()

        # 날짜순 정렬
        df = df.sort_values(
            ["start_date", "venue_name"]
        ).reset_index(drop=True)

        # 연간 수집 완료 여부에 따라 파일명 구분
        if len(completed_months) == 12:
            filename = "olympic_events_raw.csv"
        else:
            filename = "olympic_events_partial.csv"

        save_path = SAVE_DIR / filename

        df.to_csv(
            save_path,
            index=False,
            encoding="utf-8-sig"
        )

        print("\n[최종 수집 결과]")
        print("수집 완료 월:", completed_months)
        print("데이터 크기:", df.shape)

        print("\n[공연장별 공연 수]")
        print(df["venue_name"].value_counts())

        print("\n[결측치]")
        print(df.isnull().sum())

        print("\n[공연 시간 데이터 예시]")
        print(
            df[
                [
                    "event_name",
                    "event_time_raw",
                    "duration_raw"
                ]
            ].head(10).to_string(index=False)
        )

        print("\n[저장 완료]")
        print(save_path)


if __name__ == "__main__":

    collect_olympic_events()