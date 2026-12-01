
"""
[Part 1] 데이터 & ML 연결 파일  —  A1 / A2 / A3 가 채우는 곳

▶ 이 파일에서 할 일
  화면(C1)은 아래 함수만 부른다. 함수 이름 · 인자 · 반환 형식만 지키면 안쪽은 자유롭게 바꿔도 된다.
  실제 코드는 팀 폴더(part1_ml/)에 두고, 여기 함수 안쪽에서 불러오기만 하면 화면에 바로 반영된다.
      예) from part1_ml.predictor import predict_congestion
          (노션 약속: predict_congestion(station, date, hour, has_event, event_type)
                      → {"expected_people", "level", "is_dummy", ...})
  각 함수 안의 # [A1] TODO / # [A2] TODO / # [A3] TODO 표시가 담당자 자리다.

▶ 담당별
  A1  get_stations · get_lines · get_stations_by_line · get_station_info
      load_ridership 의 normal · get_weather (날씨 카드)
  A2  get_events · get_today_event
      연결이 끝나면 아래 EVENTS_READY = True 로 바꾼다.
  A3  load_ridership 의 predicted · summarize (추천 도착·귀가 시간)

▶ 화면 어디에 나오나
  get_stations / get_station_info   홈·예측 화면 역 선택 목록
  load_ridership                    홈·예측 화면 그래프
  summarize                         홈 추천 도착/귀가 시간 및 AI 안내
  get_today_event                   홈 주변 행사 정보
  get_events                        행사 안내 화면 전체
  get_weather                       홈 날씨 정보

[반환 형식 약속]
get_stations()                       -> list[str]
get_station_info(station)            -> dict(name, lines, lat, lon)
get_today_event(station, date)       -> dict | None
get_events(station=None)             -> DataFrame
load_ridership(station, date, event)  -> DataFrame[hour, normal, predicted]
summarize(df, event)                 -> dict(peak_hour, ratio, arrive_hour, return_hour)
get_weather(station)                 -> dict(temp, desc, icon)
get_real_prediction(station, date)   -> DataFrame[hour, normal, predicted, usual_people, ratio, level, event_status]
"""

import hashlib
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from time import monotonic
from pathlib import Path
from datetime import date, timedelta

import numpy as np
import pandas as pd
import streamlit as st

# [A1/C1] Actual data connection
from part1_ml.data_loader import (
    get_supported_stations,
    get_usual_hourly_traffic,
    get_current_weather,
)


# 역 메타데이터 (위도/경도는 지도 표시용)
STATION_INFO = {
    "종합운동장": {"lines": ["2호선", "9호선"], "lat": 37.5109, "lon": 127.0736},
    "잠실": {"lines": ["2호선", "8호선"], "lat": 37.5133, "lon": 127.1001},
    "삼성": {"lines": ["2호선"], "lat": 37.5088, "lon": 127.0631},
    "교대": {"lines": ["2호선", "3호선"], "lat": 37.4934, "lon": 127.0140},
    "사당": {"lines": ["2호선", "4호선"], "lat": 37.4765, "lon": 126.9816},
    "월드컵경기장": {"lines": ["6호선"], "lat": 37.5696, "lon": 126.8990},
    "고척(구일)": {"lines": ["1호선"], "lat": 37.4966, "lon": 126.8706},
}


# [A2] 행사 데이터가 실제로 연결되면 True.
# False 인 동안 행사 안내 화면은 '연동 예정'으로 표시
EVENTS_READY = False


# 혼잡 단계 (기존 UI 임시 기준)
# [A3/C1] 신규 모델 혼잡도 UI 통합 전까지 유지
LEVELS = [
    ("여유", 1500, "#22c55e"),
    ("보통", 3000, "#facc15"),
    ("혼잡", 4500, "#fb923c"),
    ("매우 혼잡", float("inf"), "#ef4444"),
]


def congestion_level(value: float) -> tuple[str, str]:
    for name, limit, color in LEVELS:
        if value < limit:
            return name, color

    return LEVELS[-1][0], LEVELS[-1][2]


SUBWAY_LINES = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "subway_lines.csv"
)


# [C1] Station name mapping
STATION_DATA_ALIAS = {
    "당고개": "불암산",
    "뚝섬유원지": "자양",
}


def to_data_station(station: str) -> str:
    return STATION_DATA_ALIAS.get(station, station)


@st.cache_data
def get_model_stations() -> list[str]:
    return get_supported_stations()


def is_supported_station(station: str) -> bool:
    return to_data_station(station) in get_model_stations()


@st.cache_data
def _subway() -> pd.DataFrame:
    return (
        pd.read_csv(SUBWAY_LINES)
        if SUBWAY_LINES.exists()
        else pd.DataFrame()
    )


@st.cache_data
def get_stations() -> list[str]:
    """1~9호선 역 이름 (subway_lines.csv 기준, 가나다순)"""
    sub = _subway()

    return (
        sorted(sub["name"].unique())
        if not sub.empty
        else list(STATION_INFO.keys())
    )


@st.cache_data
def get_lines() -> list[str]:
    sub = _subway()

    return (
        sorted(
            sub["line"].unique(),
            key=lambda x: int(x.replace("호선", ""))
        )
        if not sub.empty
        else []
    )


@st.cache_data
def get_stations_by_line(line: str) -> list[str]:
    sub = _subway()

    return (
        sub[sub["line"] == line]
        .sort_values("seq")["name"]
        .drop_duplicates()
        .tolist()
    )


@st.cache_data
def get_station_info(station: str) -> dict:
    """역 이름 → {name, lines, lat, lon} (subway_lines.csv 기준)"""
    sub = _subway()

    if not sub.empty and station in set(sub["name"]):
        g = sub[sub["name"] == station]

        lines = sorted(
            g["line"].unique(),
            key=lambda x: int(x.replace("호선", ""))
        )

        return {
            "name": station,
            "lines": lines,
            "lat": float(g["lat"].mean()),
            "lon": float(g["lon"].mean())
        }

    return {
        "name": station,
        **STATION_INFO.get(
            station,
            {
                "lines": [],
                "lat": 37.5665,
                "lon": 126.978
            }
        )
    }


@st.cache_data
def get_events(station: str | None = None) -> pd.DataFrame:
    # [A2] TODO: 서울시 문화행사 OpenAPI 결과 + 장소명→거점역 매핑으로 교체
    today = date.today()

    df = pd.DataFrame(
        {
            "date": [
                today,
                today + timedelta(days=2),
                today + timedelta(days=4),
                today + timedelta(days=7)
            ],
            "start": [
                "18:30",
                "19:00",
                "20:00",
                "10:00"
            ],
            "event_name": [
                "두산 vs LG 경기",
                "K-POP 콘서트",
                "축구 A매치",
                "코엑스 박람회"
            ],
            "station": [
                "종합운동장",
                "종합운동장",
                "월드컵경기장",
                "삼성"
            ],
            "event_type": [
                "스포츠",
                "공연",
                "스포츠",
                "전시"
            ],
            "venue": [
                "잠실야구장",
                "잠실주경기장",
                "서울월드컵경기장",
                "코엑스"
            ],
            "venue_lat": [
                37.5122,
                37.5156,
                37.5683,
                37.5116
            ],
            "venue_lon": [
                127.0719,
                127.0729,
                126.8972,
                127.0591
            ],
            "expected_visitors": [
                23000,
                45000,
                60000,
                30000
            ],
        }
    )

    if station:
        df = df[df["station"] == station]

    return df.reset_index(drop=True)


def get_today_event(
    station: str,
    target_date: date
) -> dict | None:

    df = get_events(station)
    df = df[df["date"] == target_date]

    if df.empty:
        return None

    r = df.iloc[0]
    start_h = int(r["start"].split(":")[0])

    return {
        "title": r["event_name"],
        "start": r["start"],
        "start_hour": start_h,
        "end_hour": start_h + 3,
        "venue": r["venue"],
        "venue_lat": float(r["venue_lat"]),
        "venue_lon": float(r["venue_lon"])
    }


# [A2/C1] Share one weekly event snapshot across dates and stations.
def _collect_live_event_week(week_start: date):
    # Worker: no Streamlit calls or session_state access.
    from part1_ml.events.live.live_event_integration import (
        load_live_events
    )
    from part1_ml.events.live.live_event_features import (
        generate_live_features
    )

    week_end = week_start + timedelta(days=6)

    lo = (week_start - timedelta(days=1)).isoformat()
    hi = (week_end + timedelta(days=1)).isoformat()

    # [A2/C1] Use the new source-isolated collection pipeline.
    events = load_live_events(lo, hi)

    features = generate_live_features(
        events,
        week_start.isoformat(),
        week_end.isoformat()
    )

    features.attrs["source_statuses"] = events.attrs["source_statuses"]

    return events, features


# [C1] Shared weekly cache with one worker and no queue of obsolete weeks.
class _WeeklyEventJobs:
    def __init__(self):
        self.lock = Lock()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="flowai-events")
        self.cache = OrderedDict()
        self.active = None

    def poll(self, week_start):
        with self.lock:
            if self.active is not None:
                active_week, future = self.active
                if future.done():
                    try:
                        value = future.result()
                        source_states = value[0].attrs.get("source_statuses", {})
                        incomplete = any(
                            source_states.get(name, {}).get("status") not in {"ok", "empty"}
                            or source_states.get(name, {}).get("raw_cache_stale", False)
                            for name in ("culture", "stadium", "olympic", "sisul")
                        )
                        entry = (monotonic() + (60 if incomplete else 1800), "ready", value)
                    except Exception as exc:
                        print("[C1] Live event query failed:", type(exc).__name__)
                        entry = (monotonic() + 60, "error", None)
                    self.cache[active_week] = entry
                    self.cache.move_to_end(active_week)
                    while len(self.cache) > 8:
                        self.cache.popitem(last=False)
                    self.active = None

            entry = self.cache.get(week_start)
            if entry is not None and monotonic() < entry[0]:
                self.cache.move_to_end(week_start)
                return entry[1], entry[2], None
            self.cache.pop(week_start, None)

            if self.active is None:
                future = self.executor.submit(_collect_live_event_week, week_start)
                self.active = (week_start, future)
            # If another week is running, do not queue an obsolete request.
            return "loading", None, self.active[1]


@st.cache_resource
def _weekly_event_jobs():
    return _WeeklyEventJobs()


def _get_live_event_week(week_start: date):
    # Keep synchronous callers compatible; share the same snapshot and worker.
    jobs = _weekly_event_jobs()
    while True:
        status, snapshot, future = jobs.poll(week_start)
        if status == "ready":
            from copy import deepcopy
            return deepcopy(snapshot)
        if status == "error":
            raise RuntimeError("행사 데이터 수집 실패")
        try:
            future.result()
        except Exception:
            pass  # poll records a sanitized error and applies retry cooldown.


def poll_live_event_rows(target_date: date):
    """Shared non-blocking weekly snapshot for event guide."""
    from copy import deepcopy
    week_start = target_date - timedelta(days=target_date.weekday())
    status, snapshot, _ = _weekly_event_jobs().poll(week_start)
    if status != "ready":
        return status, pd.DataFrame(), {}
    events, _ = snapshot
    return "ready", deepcopy(events), deepcopy(events.attrs.get("source_statuses", {}))


def poll_live_station_events(station: str, target_date: date):
    """Non-blocking home UI query: (status, events, source_statuses)."""
    from copy import deepcopy

    week_start = target_date - timedelta(days=target_date.weekday())
    status, snapshot, _ = _weekly_event_jobs().poll(week_start)
    if status != "ready":
        return status, [], {}
    events, features = snapshot
    try:
        items = _station_events_from_snapshot(station, target_date, events, features)
        return "ready", items, deepcopy(events.attrs["source_statuses"])
    except Exception as exc:
        print("[C1] Live event display failed:", type(exc).__name__)
        return "error", [], {}


def _event_snapshot(target_date: date):
    return _get_live_event_week(
        target_date - timedelta(days=target_date.weekday())
    )


def get_live_event_source_statuses(target_date: date) -> dict:
    """Return per-source collection status from the shared weekly snapshot."""
    from copy import deepcopy

    events, _ = _event_snapshot(target_date)
    return deepcopy(events.attrs["source_statuses"])


def get_live_event_features(target_date: date) -> pd.DataFrame:
    _, features = _event_snapshot(target_date)

    return features.loc[
        features["date"] == target_date.isoformat()
    ].copy()


def get_live_station_events(
    station: str,
    target_date: date
) -> list[dict]:

    events, features = _event_snapshot(target_date)
    return _station_events_from_snapshot(station, target_date, events, features)


def _station_events_from_snapshot(station, target_date, events, features):
    import json

    from part1_ml.events.live.live_event_features import sessions

    selected = to_data_station(station)
    day = target_date.isoformat()

    matches = features.loc[
        (features["date"] == day)
        & (features["station"].map(to_data_station) == selected)
    ]

    result = {}
    used_ids = set()

    for row in matches.itertuples(index=False):

        for event_id, title, venue, start, end in zip(
            json.loads(row.event_ids),
            json.loads(row.event_names),
            json.loads(row.venue_names),
            json.loads(row.event_start_times),
            json.loads(row.event_end_times),
            strict=True,
        ):

            key = (event_id, start, end)

            used_ids.add(event_id)

            if key not in result:
                result[key] = {
                    "title": title,
                    "venue": venue,
                    "start": start,
                    "end": end,
                    "end_time_estimated": bool(
                        row.end_time_estimated
                    )
                }

            else:
                result[key]["end_time_estimated"] |= bool(
                    row.end_time_estimated
                )

    # Show mapped source records independently of model feature eligibility.
    # Unresolved schedules are explicitly marked, never treated as confirmed sessions.
    mapped = events.loc[
        events["mapping_status"].eq("완료")
        & events["station"]
        .fillna("")
        .map(to_data_station)
        .eq(selected)
    ]

    for _, row in mapped.iterrows():

        if row["event_id"] in used_ids:
            continue

        first = pd.to_datetime(
            row["start_date"],
            errors="coerce"
        )

        last = pd.to_datetime(
            row["end_date"],
            errors="coerce"
        )

        if (
            pd.isna(first)
            or pd.isna(last)
            or not first.date() <= target_date <= last.date()
        ):
            continue

        if row["event_name"] in {
            "",
            "일반행사",
            "문화행사"
        }:
            continue

        schedule, _ = sessions(row)

        if schedule:

            if not any(
                session[0].date() == target_date
                for session in schedule
            ):
                continue

            label = "일정 확인 · 예측 피처 미반영"

        else:
            label = "개최일 또는 시간 미확정 · 예측 제외"

        period = first.strftime("%Y-%m-%d")

        if first != last:
            period += " ~ " + last.strftime("%Y-%m-%d")

        result[(row["event_id"], "", "")] = {
            "title": str(row["event_name"]),
            "venue": str(row["venue_name"]),
            "start": "",
            "end": "",
            "end_time_estimated": False,
            "display_time": period + " · " + label,
        }

    return sorted(
        result.values(),
        key=lambda item: (
            not bool(item["start"]),
            item["start"],
            item["title"]
        )
    )


# [A1/C1] Actual hourly traffic
@st.cache_data
def get_real_hourly_traffic(
    station: str,
    target_date: date
) -> pd.DataFrame:

    data_station = to_data_station(station)

    if not is_supported_station(station):
        return pd.DataFrame(
            columns=["hour", "normal"]
        )

    is_weekend = int(target_date.weekday() >= 5)

    records = get_usual_hourly_traffic(
        data_station,
        is_weekend
    )

    df = pd.DataFrame(
        records,
        columns=["hour", "avg_people"]
    )

    return df.rename(
        columns={"avg_people": "normal"}
    )


# [A2/A3/C1] Shared event inputs for prediction
def get_prediction_event_inputs(
    target_date: date,
    station: str | None = None
):
    from copy import deepcopy

    week_start = target_date - timedelta(days=target_date.weekday())
    status, snapshot, _ = _weekly_event_jobs().poll(week_start)

    # Do not block UI while collecting event data.
    if status != "ready":
        return {}, {}

    _, features = snapshot
    source_statuses = deepcopy(features.attrs.get("source_statuses", {}))
    matches = features.loc[
        (features["date"] == target_date.isoformat())
        & (features["has_event"] == 1)
    ]

    if station is not None:
        selected = to_data_station(station)
        matches = matches.loc[
            matches["station"].map(to_data_station) == selected
        ]

    event_rows = {}
    for row in matches.to_dict("records"):
        key = (to_data_station(row["station"]), int(row["hour"]))
        if key in event_rows:
            raise ValueError(f"Duplicate event feature: {key}")
        event_rows[key] = row

    return event_rows, source_statuses


# [A3/C1] Actual ML prediction
def get_real_prediction(
    station: str,
    target_date: date
) -> pd.DataFrame:
    event_rows, source_statuses = get_prediction_event_inputs(
        target_date, station
    )
    return _get_real_prediction_cached(
        station, target_date, event_rows, source_statuses
    )


@st.cache_data(ttl=1800, max_entries=2048, show_spinner=False)
def _get_real_prediction_cached(
    station: str,
    target_date: date,
    event_rows: dict,
    source_statuses: dict
) -> pd.DataFrame:
    from part1_ml.predictor import predict_congestion

    normal = get_real_hourly_traffic(station, target_date)
    if normal.empty:
        return pd.DataFrame(columns=[
            "hour", "normal", "predicted", "usual_people",
            "ratio", "level", "event_status"
        ])

    data_station = to_data_station(station)
    records = []

    for hour in normal["hour"]:
        hour = int(hour)
        if 1 <= hour <= 4:
            continue

        result = predict_congestion(
            station=data_station,
            date=target_date.isoformat(),
            hour=hour,
            event_features=event_rows.get((data_station, hour)),
            source_statuses=source_statuses
        )

        records.append({
            "hour": hour,
            "predicted": result["expected_people"],
            "usual_people": result["usual_people"],
            "ratio": result["ratio"],
            "level": result["level"],
            "event_status": result["event_status"]
        })

    predicted = pd.DataFrame(records, columns=[
        "hour", "predicted", "usual_people", "ratio", "level", "event_status"
    ])
    return normal.merge(predicted, on="hour")


@st.cache_data
def load_ridership(
    station: str,
    target_date: date,
    event_start_hour: int | None = None
) -> pd.DataFrame:

    """시간대별 하차 인원: normal(평소 평균), predicted(선택일 예측)"""

    # [A1] TODO: normal = 마스터 데이터의 평소(비행사일) 시간대별 평균
    # [A3] TODO: predicted = LightGBM 모델(models/*.pkl) 예측값

    seed = int(
        hashlib.md5(
            f"{station}{target_date}".encode()
        ).hexdigest()[:8],
        16
    )

    rng = np.random.default_rng(seed)

    hours = np.arange(0, 24)

    normal = (
        900
        + 1700 * np.exp(-((hours - 8) ** 2) / 2.5)
        + 1300 * np.exp(-((hours - 18) ** 2) / 3)
    )

    # 심야 운행 없음 (기존 더미 데이터)
    normal[(hours >= 1) & (hours <= 4)] = 0

    normal[hours == 0] = 300

    predicted = normal + rng.normal(
        0,
        80,
        len(hours)
    )

    if event_start_hour is not None:
        # 행사 시작 1~2시간 전 하차 인원 급증 (도착 인파)
        predicted += 3800 * np.exp(
            -((hours - (event_start_hour - 1)) ** 2) / 1.2
        )

    predicted[(hours >= 1) & (hours <= 4)] = 0

    return pd.DataFrame(
        {
            "hour": hours,
            "normal": normal.clip(0).round(),
            "predicted": predicted.clip(0).round()
        }
    )


# [A1/C1] Current weather with 10-minute cache
@st.cache_data(ttl=600)
def _get_cached_weather() -> dict:
    return get_current_weather()


def get_weather(station: str) -> dict:

    weather = _get_cached_weather()

    if weather["snow"] > 0:
        desc = "적설 정보 있음"
        icon = "❄️"

    elif weather["rain"] > 0:
        desc = "강수 있음"
        icon = "🌧️"

    else:
        desc = "강수 없음"
        icon = "🌡️"

    if weather["source"] == "historical_avg":
        desc = "과거 평균 날씨"

    return {
        "temp": weather["temp"],
        "desc": desc,
        "icon": icon,
        "rain": weather["rain"],
        "wind": weather["wind"],
        "humidity": weather["humidity"],
        "snow": weather["snow"],
        "source": weather["source"]
    }


def summarize(
    df: pd.DataFrame,
    event: dict | None
) -> dict:

    """
    [A3] 최적 시간 추천 알고리즘
    반환 키(peak_hour, ratio, arrive_hour, return_hour)만 유지
    화면 카드·AI 안내 문구의 수치는 모두 여기서 계산
    """

    peak = df.loc[df["predicted"].idxmax()]
    peak_hour = int(peak["hour"])

    # 피크 시간대 ±1시간 평소 대비 배율
    win = df[
        (df["hour"] >= peak_hour - 1)
        & (df["hour"] <= peak_hour)
    ]

    ratio = (
        win["predicted"].sum()
        / max(win["normal"].sum(), 1)
    )

    # 추천 도착: 피크 이전 시간대 중 '보통' 이하인 마지막 시각
    before = df[
        (df["hour"] < peak_hour)
        & (df["hour"] >= 6)
    ]

    ok = before[
        before["predicted"] < LEVELS[1][1]
    ]

    arrive_hour = (
        int(ok["hour"].max())
        if not ok.empty
        else max(peak_hour - 3, 6)
    )

    return {
        "peak_hour": peak_hour,
        "ratio": ratio,
        "arrive_hour": arrive_hour,
        "return_hour": (
            event["end_hour"]
            if event
            else None
        )
    }
