"""
Part 1: 서울시 문화행사 데이터 전처리 모듈 (담당: A2)
"""

import re
from pathlib import Path

import pandas as pd


BASE_DIR = Path(__file__).resolve().parents[3]
TIME_PATTERN = r"(?:오전|오후|저녁)?\s*(?:[01]?\d|2[0-3])(?:\s*:\s*[0-5]\d|\s*시(?:\s*[0-5]?\d\s*분)?)"
WEEKDAY = r"(?:\([월화수목금토일]\)|[월화수목금토일](?:요일)?)"


def normalize_time(value, inherited=None):
    """시간 하나를 24시간제 문자열로 변환합니다."""
    match = re.fullmatch(
        r"(오전|오후|저녁)?\s*(\d{1,2})(?:\s*:\s*(\d{2})|\s*시(?:\s*(\d{1,2})\s*분)?)",
        value.strip(),
    )
    if not match:
        return None
    mer, hour, minute1, minute2 = match.groups()
    hour, minute = int(hour), int(minute1 or minute2 or 0)
    mer = mer or inherited
    if mer:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if mer in ("오후", "저녁") else 0)
    if hour >= 24 or minute >= 60:
        return None
    return f"{hour:02d}:{minute:02d}:00"


def parse_event_time(value):
    """단일 시간 또는 시간 범위를 읽고 모호한 종료 시각은 보류한다."""
    """단일 시간 또는 명확한 시간 범위만 추출합니다."""
    if pd.isna(value):
        return None, None, None
    text = str(value).strip()

    # 입장 안내, 소요시간 등 행사 시간과 구분되는 부가 설명만 제거
    text = re.sub(
        r"\s*\(\s*(?:약\s*)?\d+\s*(?:분|시간)\s*\)$|\s*\(인터미션 포함\)$",
        "", text,
    )
    text = re.sub(
        r"\s*\((?:※\s*)?(?:(?:오전|오후)\s*)?\d{1,2}(?::\d{2}|시(?:\s*\d+분)?)\s*(?:부터\s*)?(?:관객\s*)?입장(?:\s*(?:시작|마감))?\)$", "", text,
    )
    # 단순 요일 표기만 제거 (원문은 별도 컬럼에 보존)
    text = re.sub(rf"^{WEEKDAY}\s*", "", text)
    text = re.sub(rf"\s+{WEEKDAY}$", "", text)
    text = re.sub(r"^매일\s+", "", text)

    match = re.fullmatch(
        rf"({TIME_PATTERN})(?:\s*[~～\-–]\s*(익일\s*)?({TIME_PATTERN})?)?",
        text.strip(),
    )
    if not match:
        return None, None, None
    raw_start, next_day, raw_end = match.groups()
    start = normalize_time(raw_start)
    if not start:
        return None, None, None
    if not raw_end:
        return start, None, None
    # 오후 2시~5시처럼 생략된 오전/오후를 이어받음.
    # 12시간제 표기가 불명확하면 종료 시각은 보류.
    mer = re.match(r"(오전|오후|저녁)", raw_start)
    inherited = mer.group(1) if mer and not next_day else None
    if inherited and not re.match(r"(오전|오후|저녁)", raw_end.strip()):
        if int(re.search(r"\d+", raw_end).group()) > 12:
            inherited = None
    end = normalize_time(raw_end, inherited)
    if not end:
        return start, None, None
    if inherited and not re.match(r"(오전|오후|저녁)", raw_end.strip()) and end < start and not next_day:
        return start, None, None
    return start, end, int(bool(next_day) or end < start)


def classify_schedule(row):
    """날짜 확장 가능 여부를 보수적으로 구분합니다."""
    text = str(row.event_time_raw).strip() if pd.notna(row.event_time_raw) else ""
    if row.duration_days == 1:
        # 요일이 명시되어 있다면 실제 날짜와 대조
        match = re.match(rf"^{WEEKDAY}", text)
        if match:
            day = re.search(r"[월화수목금토일]", match.group()).group()
            if day != "월화수목금토일"[row.start_date.weekday()]:
                return "review", True
        return "single_date", pd.isna(row.start_time)
    if re.match(r"^매일\s+", text) and pd.notna(row.start_time):
        return "daily_explicit", False
    # 짧은 기간이라도 실제로 매일 열렸는지 원문만으로 확정하지 않음
    return "review", True


def preprocess_culture_data(
    culture_path: str | Path = BASE_DIR / "data/events/raw/서울시 문화행사 정보.csv",
    save_path: str | Path | None = BASE_DIR / "data/events/processed/culture_events.csv",
) -> pd.DataFrame:
    """2025년 서울시 콘서트 및 축제 데이터를 정제하여 반환합니다."""

    culture_cols = [
        "분류",
        "자치구",
        "공연/행사명",
        "장소",
        "시작일",
        "종료일",
        "행사시간",
        "위도(Y좌표)",
        "경도(X좌표)",
        "문화포털상세URL",
    ]

    culture = pd.read_csv(
        culture_path,
        encoding="cp949",
        encoding_errors="replace",
        usecols=culture_cols,
    )

    for col in ["시작일", "종료일"]:
        culture[col] = pd.to_datetime(
            culture[col],
            errors="coerce",
        )

    culture = culture[
        (culture["시작일"] <= pd.Timestamp("2025-12-31"))
        & (culture["종료일"] >= pd.Timestamp("2025-01-01"))
        & culture["종료일"].notna()
        & (culture["종료일"] >= culture["시작일"])
    ].copy()

    culture = culture[
        culture["분류"].eq("콘서트")
        | culture["분류"].str.startswith("축제-", na=False)
    ].copy()

    culture = culture.rename(columns={
        "분류": "category",
        "자치구": "district",
        "공연/행사명": "event_name",
        "장소": "venue_name",
        "시작일": "start_date",
        "종료일": "end_date",
        "행사시간": "event_time_raw",
        "위도(Y좌표)": "latitude",
        "경도(X좌표)": "longitude",
        "문화포털상세URL": "source_url",
    })

    # 문자열 앞뒤 공백 제거
    for col in [
        "event_name",
        "venue_name",
        "category",
        "district",
        "event_time_raw",
    ]:
        culture[col] = culture[col].str.strip()

    # 행사 유형 통일
    culture["event_type"] = culture["category"].map(
        lambda value: "콘서트" if value == "콘서트" else "축제"
    )

    for col in ["latitude", "longitude"]:
        culture[col] = pd.to_numeric(
            culture[col],
            errors="coerce",
        )

    valid_coords = (
        culture["latitude"].between(37.4, 37.8)
        & culture["longitude"].between(126.7, 127.3)
    )

    # 유효하지 않은 좌표는 결측값으로 처리
    culture.loc[
        ~valid_coords,
        ["latitude", "longitude"]
    ] = float("nan")

    time_cols = [
        "start_time",
        "end_time",
        "ends_next_day",
    ]

    parsed = culture["event_time_raw"].apply(parse_event_time)

    culture[time_cols] = pd.DataFrame(
        parsed.tolist(),
        index=culture.index,
        columns=time_cols,
    )

    culture["ends_next_day"] = (
        culture["ends_next_day"].astype("Int64")
    )

    culture["duration_days"] = (
        culture["end_date"] - culture["start_date"]
    ).dt.days + 1

    schedule = culture.apply(classify_schedule, axis=1)
    culture[["schedule_method", "review_required"]] = pd.DataFrame(
        schedule.tolist(), index=culture.index,
        columns=["schedule_method", "review_required"],
    )
    # 좌표 결측 및 종료 시간 미확인도 검토 대상
    culture["review_required"] = (
        culture["review_required"] | culture["latitude"].isna()
        | culture["longitude"].isna() | culture["end_time"].isna()
    )

    for col in ["start_date", "end_date"]:
        culture[col] = culture[col].dt.strftime("%Y-%m-%d")

    culture = culture.drop_duplicates(
        subset=[
            "event_name",
            "venue_name",
            "start_date",
            "end_date",
            "event_time_raw",
        ]
    ).copy()

    culture["source"] = "서울시 문화행사 정보"

    culture = culture[[
        "event_name",
        "event_type",
        "start_date",
        "end_date",
        "start_time",
        "end_time",
        "ends_next_day",
        "venue_name",
        "latitude",
        "longitude",
        "district",
        "category",
        "event_time_raw",
        "duration_days",
        "schedule_method",
        "review_required",
        "source",
        "source_url",
    ]]

    culture = culture.sort_values(
        ["start_date", "start_time", "venue_name"]
    ).reset_index(drop=True)

    if save_path:
        Path(save_path).parent.mkdir(parents=True, exist_ok=True)
        culture.to_csv(
            save_path,
            index=False,
            encoding="utf-8-sig",
        )

    return culture


if __name__ == "__main__":
    df = preprocess_culture_data()

    print(f"문화행사 데이터 전처리 완료: {df.shape}")

    print("\n[행사 유형별 건수]")
    print(df["event_type"].value_counts())

    print("\n[컬럼별 결측치]")
    print(df.isnull().sum())

    print("\n[일정 처리 방식]")
    print(df["schedule_method"].value_counts())
    print("\n[검토 필요 여부]")
    print(df["review_required"].value_counts())

    print("\n[행사 기간별 분포]")
    print(df["duration_days"].describe())

    print("\n[전처리 결과 상위 5개]")
    print(df[[
        "event_name",
        "event_type",
        "start_date",
        "start_time",
        "venue_name",
    ]].head().to_string(index=False))