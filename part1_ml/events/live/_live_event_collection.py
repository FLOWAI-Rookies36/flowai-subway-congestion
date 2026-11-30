"""조회 기간 및 Seoul Open API 관련 모듈(A2)."""

import logging
import os
import time
from copy import deepcopy
from functools import partial
from threading import Lock

import pandas as pd
import requests
from dotenv import load_dotenv


logger = logging.getLogger(__name__)
_CACHE_TTL = 30 * 60
_MAX_CACHE_AGE = 2 * 60 * 60
_STALE_RETRY_DELAY = 60
_cache_locks = {name: Lock() for name in ("culturalEventInfo", "stadiumScheduleInfo")}
_raw_cache = {}
_retry_after = {}


class LiveEventCollectionError(RuntimeError):
    """None of the live event sources could be collected and preprocessed."""

    def __init__(self, message, *, source_statuses=None):
        super().__init__(message)
        self.source_statuses = source_statuses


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
    if start == 1 and status.get("CODE") == "INFO-200":
        return {"list_total_count": 0, "row": []}
    if result is None or status.get("CODE") != "INFO-000":
        message = str(status.get("MESSAGE", "API 응답 오류")).replace(service_key, "***")
        raise RuntimeError(message)
    return result


def collect_seoul_rows(session, request_page, key, page_size, request_delay):
    first_page = request_page(session, key, 1, page_size)
    total_count = int(first_page["list_total_count"])
    rows = _page_rows(first_page, min(page_size, total_count))
    for start in range(page_size + 1, total_count + 1, page_size):
        time.sleep(request_delay)
        end = min(start + page_size - 1, total_count)
        page = request_page(session, key, start, end)
        rows.extend(_page_rows(page, end - start + 1))
    return pd.DataFrame(rows)


def _page_rows(page, expected_count):
    rows = page.get("row", [])
    if not isinstance(rows, list) or len(rows) != expected_count:
        raise RuntimeError("Incomplete Seoul API page")
    return rows.copy()


def cached_seoul_rows(service_name, request_page, page_size, request_delay):
    with _cache_locks[service_name]:
        now = time.monotonic()
        cached = _raw_cache.get(service_name)
        if cached is not None and now - cached[0] < _CACHE_TTL:
            return _copy_seoul_rows(cached[1])

        if (cached is None or now >= _retry_after.get(service_name, 0)
                or now - cached[0] >= _MAX_CACHE_AGE):
            try:
                key = seoul_api_key()
                with requests.Session() as session:
                    rows = collect_seoul_rows(session, request_page, key, page_size, request_delay)
            except (requests.RequestException, RuntimeError, KeyError, ValueError, TypeError) as error:
                now = time.monotonic()
                if cached is None or now - cached[0] >= _MAX_CACHE_AGE:
                    raise
                _retry_after[service_name] = now + _STALE_RETRY_DELAY
                logger.warning("%s refresh failed (%s)", service_name, type(error).__name__)
            else:
                _raw_cache[service_name] = (time.monotonic(), rows)
                _retry_after.pop(service_name, None)
                return _copy_seoul_rows(rows)

        logger.warning("%s using expired raw cache (age %.0fs)", service_name, now - cached[0])
        result = _copy_seoul_rows(cached[1])
        result.attrs["raw_cache_stale"] = True
        return result


def _copy_seoul_rows(rows):
    result = rows.copy(deep=True)
    # Pandas does not recursively copy mutable objects stored in cells.
    for column in result.select_dtypes(include="object"):
        if result[column].map(lambda value: isinstance(value, (dict, list))).any():
            result[column] = result[column].map(
                lambda value: deepcopy(value) if isinstance(value, (dict, list)) else value
            )
    return result


def collect_live_frames(start_date, end_date=None):
    """Return successfully processed frames and the status of all four sources."""
    if __package__:
        from . import live_event_preprocessing as prep
        from .live_culture_collection import collect_culture_events
        from .live_olympic_collection import collect_olympic_events
        from .live_sisul_collection import SisulCollectionError, collect_sisul_events
        from .live_stadium_collection import collect_stadium_events
    else:
        import live_event_preprocessing as prep
        from live_culture_collection import collect_culture_events
        from live_olympic_collection import collect_olympic_events
        from live_sisul_collection import SisulCollectionError, collect_sisul_events
        from live_stadium_collection import collect_stadium_events

    start, end = date_bounds(start_date, end_date)
    frames, statuses = [], {}
    for source, collect, preprocess in (
        ("culture", collect_culture_events, prep.preprocess_culture),
        ("stadium", collect_stadium_events, prep.preprocess_stadium),
        ("olympic", collect_olympic_events, prep.preprocess_olympic),
        ("sisul", partial(collect_sisul_events, allow_partial=True), prep.preprocess_sisul),
    ):
        try:
            raw = collect(start, end)
            frame = preprocess(raw, start, end)
        except Exception as error:
            # Exception messages and tracebacks can contain request URLs.
            logger.warning("%s live events failed (%s)", source, type(error).__name__)
            statuses[source] = {"status": "failed", "error": type(error).__name__}
            if isinstance(error, SisulCollectionError):
                statuses[source]["failed_requests"] = error.failed_requests
            continue
        frames.append(frame)
        statuses[source] = {
            "status": "empty" if frame.empty else "ok",
            "raw_cache_stale": raw.attrs.get("raw_cache_stale", False),
            "event_count": len(frame),
        }
        if failed_requests := raw.attrs.get("failed_requests"):
            # Keep the existing status values for callers that use them to render results.
            statuses[source].update(partial=True, failed_requests=failed_requests)

    if not frames:
        raise LiveEventCollectionError(
            "실시간 행사 데이터 조회 실패 (4개 출처)", source_statuses=statuses
        )
    return frames, statuses
