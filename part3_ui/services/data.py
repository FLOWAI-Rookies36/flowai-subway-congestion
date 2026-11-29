"""
[Part 1] 데이터 & ML 연결 파일  —  A1 / A2 / A3 가 채우는 곳  (지금 값은 전부 화면 확인용 더미)

▶ 이 파일에서 할 일
  화면(C1)은 아래 함수만 부른다. 함수 이름 · 인자 · 반환 형식만 지키면 안쪽은 자유롭게 바꿔도 된다.
  실제 코드는 팀 폴더(part1_ml/)에 두고, 여기 함수 안쪽에서 불러오기만 하면 화면에 바로 반영된다.
      예) from part1_ml.predictor import predict_congestion
          (노션 약속: predict_congestion(station, date, hour, has_event, event_type)
                      → {"expected_people", "level", "is_dummy", ...})
  각 함수 안의  # [A1] TODO / # [A2] TODO / # [A3] TODO  표시가 담당자 자리다.

▶ 담당별
  A1  get_stations · get_lines · get_stations_by_line · get_station_info   역 목록·호선 (지금도 data/subway_lines.csv 실제 값)
      load_ridership 의 normal (평소 시간대별 하차 인원) · get_weather (날씨 카드)
  A2  get_events · get_today_event  ← 서울시 문화행사 + 경기 일정 + 행사장↔역 매핑
      연결이 끝나면 아래 EVENTS_READY = True 로 바꾼다 → 행사 안내 화면이 '연동 예정'에서 실제 표시로 바뀜
      (행사 화면이 받는 열 목록: utils/event_feed.py 맨 위 설명 참고)
  A3  load_ridership 의 predicted (모델 예측) · summarize (추천 도착·귀가 시간)

▶ 화면 어디에 나오나
  get_stations / get_station_info   홈·예측 화면 역 선택 목록
  load_ridership                    홈 '시간대별 혼잡도 예측' 그래프, 예측 화면 그래프·지표
  summarize                         홈 '추천 도착/귀가 시간', 'FlōAI AI 안내' 문구
  get_today_event                   홈 '주변 행사 정보', 예측 화면 행사 표시
  get_events                        행사 안내 화면 전체 (EVENTS_READY = True 일 때)
  get_weather                       홈 '날씨 정보'
  (선택) get_station_now(station) → {"level", "color", "count"}  를 새로 만들면
         홈 '현재 혼잡 단계 · 예상 이용객 수' 칸이 '--' 대신 그 값으로 채워진다 (없으면 '--' 유지)

[반환 형식 약속]
get_stations()                       -> list[str]
get_station_info(station)            -> dict(name, lines, lat, lon)
get_today_event(station, date)       -> dict(title, start, start_hour, end_hour, venue, venue_lat, venue_lon) | None
get_events(station=None)             -> DataFrame[date, start, event_name, station, venue, venue_lat, venue_lon, expected_visitors]
load_ridership(station, date, event) -> DataFrame[hour, normal, predicted]   # 시간대별 하차 인원
summarize(df, event)                 -> dict(peak_hour, ratio, arrive_hour, return_hour)
get_weather(station)                 -> dict(temp, desc, icon)
"""
import hashlib
from pathlib import Path
from datetime import date, timedelta

import numpy as np
import pandas as pd
import streamlit as st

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

# [A2] 행사 데이터가 실제로 연결되면 True. False 인 동안 행사 안내 화면은 '연동 예정'으로 표시
EVENTS_READY = False

# 혼잡 단계 (예측 하차 인원 기준 임계값, 명/시간) — [A3] TODO: 팀 기준 확정 후 수정
#   ※ 노션 약속의 단계 이름은 여유 / 보통 / 약간 붐빔 / 붐빔 → 확정되면 이름·기준값을 여기서만 바꾸면
#     홈·예측 화면·하단 범례가 함께 바뀐다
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


SUBWAY_LINES = Path(__file__).resolve().parent.parent / "data" / "subway_lines.csv"


@st.cache_data
def _subway() -> pd.DataFrame:
    return pd.read_csv(SUBWAY_LINES) if SUBWAY_LINES.exists() else pd.DataFrame()


@st.cache_data
def get_stations() -> list[str]:
    """1~9호선 역 이름 (subway_lines.csv 기준, 가나다순)"""
    sub = _subway()
    return sorted(sub["name"].unique()) if not sub.empty else list(STATION_INFO.keys())


@st.cache_data
def get_lines() -> list[str]:
    sub = _subway()
    return sorted(sub["line"].unique(), key=lambda x: int(x.replace("호선", ""))) if not sub.empty else []


@st.cache_data
def get_stations_by_line(line: str) -> list[str]:
    sub = _subway()
    return sub[sub["line"] == line].sort_values("seq")["name"].drop_duplicates().tolist()


@st.cache_data
def get_station_info(station: str) -> dict:
    """역 이름 → {name, lines, lat, lon}  (subway_lines.csv 기준)"""
    sub = _subway()
    if not sub.empty and station in set(sub["name"]):
        g = sub[sub["name"] == station]
        lines = sorted(g["line"].unique(), key=lambda x: int(x.replace("호선", "")))
        return {"name": station, "lines": lines, "lat": float(g["lat"].mean()), "lon": float(g["lon"].mean())}
    return {"name": station, **STATION_INFO.get(station, {"lines": [], "lat": 37.5665, "lon": 126.978})}


@st.cache_data
def get_events(station: str | None = None) -> pd.DataFrame:
    # [A2] TODO: 서울시 문화행사 OpenAPI 결과 + 장소명→거점역 매핑으로 교체
    today = date.today()
    df = pd.DataFrame(
        {
            "date": [today, today + timedelta(days=2), today + timedelta(days=4), today + timedelta(days=7)],
            "start": ["18:30", "19:00", "20:00", "10:00"],
            "event_name": ["두산 vs LG 경기", "K-POP 콘서트", "축구 A매치", "코엑스 박람회"],
            "station": ["종합운동장", "종합운동장", "월드컵경기장", "삼성"],
            "event_type": ["스포츠", "공연", "스포츠", "전시"],
            "venue": ["잠실야구장", "잠실주경기장", "서울월드컵경기장", "코엑스"],
            "venue_lat": [37.5122, 37.5156, 37.5683, 37.5116],
            "venue_lon": [127.0719, 127.0729, 126.8972, 127.0591],
            "expected_visitors": [23000, 45000, 60000, 30000],
        }
    )
    if station:
        df = df[df["station"] == station]
    return df.reset_index(drop=True)


def get_today_event(station: str, target_date: date) -> dict | None:
    df = get_events(station)
    df = df[df["date"] == target_date]
    if df.empty:
        return None
    r = df.iloc[0]
    start_h = int(r["start"].split(":")[0])
    return {"title": r["event_name"], "start": r["start"], "start_hour": start_h,
            "end_hour": start_h + 3, "venue": r["venue"],
            "venue_lat": float(r["venue_lat"]), "venue_lon": float(r["venue_lon"])}  # 종료 시각은 임시로 +3시간


@st.cache_data
def load_ridership(station: str, target_date: date, event_start_hour: int | None = None) -> pd.DataFrame:
    """시간대별 하차 인원: normal(평소 평균), predicted(선택일 예측)"""
    # [A1] TODO: normal  = 마스터 데이터의 평소(비행사일) 시간대별 평균
    # [A3] TODO: predicted = LightGBM 모델(models/*.pkl) 예측값
    seed = int(hashlib.md5(f"{station}{target_date}".encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    hours = np.arange(0, 24)
    normal = 900 + 1700 * np.exp(-((hours - 8) ** 2) / 2.5) + 1300 * np.exp(-((hours - 18) ** 2) / 3)
    normal[(hours >= 1) & (hours <= 4)] = 0  # 심야 운행 없음
    normal[hours == 0] = 300
    predicted = normal + rng.normal(0, 80, len(hours))
    if event_start_hour is not None:
        # 행사 시작 1~2시간 전 하차 인원 급증 (도착 인파)
        predicted += 3800 * np.exp(-((hours - (event_start_hour - 1)) ** 2) / 1.2)
    predicted[(hours >= 1) & (hours <= 4)] = 0
    return pd.DataFrame({"hour": hours, "normal": normal.clip(0).round(),
                         "predicted": predicted.clip(0).round()})


def get_weather(station: str) -> dict:
    return {"temp": 14, "desc": "구름 조금", "icon": "⛅"}  # [A1] TODO: 날씨 데이터 연동


def summarize(df: pd.DataFrame, event: dict | None) -> dict:
    """[A3] 최적 시간 추천 알고리즘 — 반환 키(peak_hour, ratio, arrive_hour, return_hour)만 유지
    화면 카드·AI 안내 문구의 수치는 모두 여기서 계산 (화면에 하드코딩 금지)"""
    peak = df.loc[df["predicted"].idxmax()]
    peak_hour = int(peak["hour"])
    # 피크 시간대 ±1시간 평소 대비 배율
    win = df[(df["hour"] >= peak_hour - 1) & (df["hour"] <= peak_hour)]
    ratio = win["predicted"].sum() / max(win["normal"].sum(), 1)
    # 추천 도착: 피크 이전 시간대 중 '보통' 이하인 마지막 시각
    before = df[(df["hour"] < peak_hour) & (df["hour"] >= 6)]
    ok = before[before["predicted"] < LEVELS[1][1]]
    arrive_hour = int(ok["hour"].max()) if not ok.empty else max(peak_hour - 3, 6)
    return {"peak_hour": peak_hour, "ratio": ratio, "arrive_hour": arrive_hour,
            "return_hour": (event["end_hour"] if event else None)}
