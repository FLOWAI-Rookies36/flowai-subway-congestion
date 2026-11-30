"""조회 기간 및 Seoul Open API 관련 모듈(A2)."""

import os
import time

import pandas as pd
import requests
from dotenv import load_dotenv


def date_bounds(start_date, end_date=None):
    start = pd.Timestamp(start_date).normalize()
    end = start if end_date is None else pd.Timestamp(end_date).normalize()
    if pd.isna(start) or pd.isna(end) or start > end or start.tzinfo or end.tzinfo:
        raise ValueError("유효한 조회 기간을 입력하세요.")
    return start, end


def seoul_api_key():
    if not (key := os.getenv("SEOUL_API_KEY")):
        load_dotenv()
        key = os.getenv("SEOUL_API_KEY")
    if not key:
        raise RuntimeError("SEOUL_API_KEY가 없습니다.")
    return key


def request_seoul_page(session, service_key, service_name, start, end):
    url = f"http://openapi.seoul.go.kr:8088/{service_key}/json/{service_name}/{start}/{end}/"
    try:
        response = session.get(url, timeout=30)
        response.raise_for_status()
        data = response.json()
    except requests.HTTPError as error:
        status = error.response.status_code if error.response is not None else "unknown"
        raise requests.HTTPError(f"{service_name} HTTP status: {status}") from None
    except requests.exceptions.JSONDecodeError:
        raise RuntimeError(f"{service_name} invalid JSON response") from None
    except requests.RequestException as error:
        raise type(error)(f"{service_name} request failed") from None

    result = data.get(service_name)
    status = (result if result is not None else data).get("RESULT", {})
    if result is None or status.get("CODE") != "INFO-000":
        message = str(status.get("MESSAGE", "API 응답 오류")).replace(service_key, "***")
        raise RuntimeError(message)
    return result


def collect_seoul_rows(session, request_page, key, page_size, request_delay):
    first_page = request_page(session, key, 1, page_size)
    total_count = int(first_page["list_total_count"])
    rows = list(first_page.get("row", []))
    for start in range(page_size + 1, total_count + 1, page_size):
        time.sleep(request_delay)
        end = min(start + page_size - 1, total_count)
        rows.extend(request_page(session, key, start, end).get("row", []))
    return pd.DataFrame(rows)
