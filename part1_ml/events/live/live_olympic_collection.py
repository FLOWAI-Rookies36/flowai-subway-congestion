"""
Part 1: 실서비스용 올림픽공원 공연 데이터 수집
담당: A2
"""

import time
import requests
import pandas as pd


if __package__:
    from ._live_event_collection import date_bounds
else:
    from _live_event_collection import date_bounds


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


def check_response(response):
    """서버 응답 및 접근 제한 확인"""

    if response.status_code in [403, 429]:
        raise RuntimeError(
            "서버 접근 제한: 수집 중단"
        )

    if response.status_code != 200:
        raise RuntimeError(
            f"HTTP 요청 실패: {response.status_code}"
        )


def get_monthly_events(session, year, month):
    """지정 연도 및 월의 공연 목록 조회"""

    now_ym = f"{year}{month:02d}"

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

    # 응답 구조 확인
    if (
        not isinstance(result, list)
        or not result
        or not isinstance(result[0], list)
    ):
        raise RuntimeError(
            f"{now_ym}: 예상하지 못한 응답 구조"
        )

    events = result[0]

    print(f"  {year:04d}-{month:02d} 조회 원본: {len(events)}건")

    return events


def extract_event(event):
    """기존 학습용 원본 데이터와 동일한 형식으로 추출"""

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


def collect_olympic_events(start_date, end_date=None):
    """지정 기간의 올림픽공원 공연 후보 수집"""

    start_date, end_date = date_bounds(start_date, end_date)

    all_events = []

    # 조회 기간에 포함되는 월 목록
    months = pd.period_range(
        start=start_date,
        end=end_date,
        freq="M"
    )

    print("\n[3. 올림픽공원 공연 일정 크롤링]")
    print(f"요청 날짜 범위: {start_date:%Y-%m-%d} ~ {end_date:%Y-%m-%d}")
    print(f"실제 수집 범위: {months[0]} ~ {months[-1]} (월 단위 조회)")
    raw_count = 0
    with requests.Session() as session:

        session.headers.update({
            "User-Agent": USER_AGENT
        })

        # 공연 목록 페이지 접속
        response = session.get(
            LIST_URL,
            timeout=30,
            allow_redirects=False
        )

        check_response(response)

        # 필요한 월만 수집
        for month in months:

            events = get_monthly_events(
                session,
                month.year,
                month.month
            )

            raw_count += len(events)
            for event in events:

                if not isinstance(event, dict):
                    continue

                row = extract_event(event)

                if row is not None:
                    all_events.append(row)

    df = pd.DataFrame(all_events)

    print(f"전체 원본 수집 건수: {raw_count}건")
    if df.empty:
        print("날짜·삭제 여부 필터링 및 중복 제거 후: 0건")
        return df

    # 삭제된 행사 제외
    df = df[
        ~df["deleted"].astype(str).str.strip().str.upper().eq("Y")
    ].copy()

    # 같은 행사 ID라도 날짜나 시간이 다르면 별도 회차로 보존.
    df = df.drop_duplicates(
        subset=[
            "event_id", "event_name", "venue_name", "start_date", "end_date",
            "event_time_raw", "duration_raw",
        ]
    ).copy()

    # 날짜 형식 변환
    df["start_date"] = pd.to_datetime(
        df["start_date"],
        errors="coerce"
    ).dt.normalize()

    df["end_date"] = pd.to_datetime(
        df["end_date"],
        errors="coerce"
    ).dt.normalize()

    # 요청 기간과 겹치는 공연만 추출
    df = df[
        (df["start_date"] <= end_date)
        & (df["end_date"] >= start_date)
        & (df["start_date"] <= df["end_date"])
    ].copy()

    print(f"날짜·삭제 여부 필터링 및 중복 제거 후: {len(df)}건")
    return df.reset_index(drop=True)


# 단독 실행 테스트
if __name__ == "__main__":

    target_date = input(
        "조회 날짜(YYYY-MM-DD): "
    )

    df = collect_olympic_events(target_date)

    if not df.empty:

        columns = [
            "event_id",
            "event_name",
            "venue_name",
            "start_date",
            "end_date",
            "event_time_raw",
            "duration_raw"
        ]

        print(
            df[columns].to_string(index=False)
        )