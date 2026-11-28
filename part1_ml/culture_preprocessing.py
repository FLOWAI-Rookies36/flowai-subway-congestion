"""
Part 1: 서울시 문화행사 데이터 전처리 모듈 (담당: A2)
"""

import re
from pathlib import Path

import pandas as pd


# 프로젝트 경로 설정
BASE_DIR = Path(__file__).resolve().parent.parent
TIME_PATTERN = r"(?:[01]?\d|2[0-3]):[0-5]\d"


def parse_event_time(value):
    """행사 시간 문자열에서 시작 시간과 종료 시간을 추출합니다."""

    if pd.isna(value):
        return None, None, None

    text = str(value).strip()

    # 단일 시간 또는 단순 시간 범위만 변환
    match = re.fullmatch(
        rf"({TIME_PATTERN})(?:\s*[~～\-–]\s*(익일\s*)?({TIME_PATTERN}))?",
        text,
    )

    # 복잡한 일정은 임의로 변환하지 않음
    if not match:
        return None, None, None

    start, next_day, end = match.groups()

    start = start.zfill(5) + ":00"

    if end is None:
        return start, None, None

    end = end.zfill(5) + ":00"

    # 자정을 넘겨 종료되는 행사 확인
    return start, end, int(bool(next_day) or end < start)


def preprocess_culture_data(
    culture_path: str | Path = BASE_DIR / "data/raw/서울시 문화행사 정보.csv",
    save_path: str | Path | None = BASE_DIR / "data/culture_events.csv",
) -> pd.DataFrame:
    """2025년 서울시 콘서트 및 축제 데이터를 정제하여 반환합니다."""

    # 1. 필요한 원본 컬럼만 불러오기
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

    # 2. 날짜 변환 및 2025년 시작 행사 추출
    for col in ["시작일", "종료일"]:
        culture[col] = pd.to_datetime(
            culture[col],
            errors="coerce",
        )

    culture = culture[
        culture["시작일"].dt.year.eq(2025)
        & culture["종료일"].notna()
        & (culture["종료일"] >= culture["시작일"])
    ].copy()

    # 3. 콘서트 및 축제만 추출
    culture = culture[
        culture["분류"].eq("콘서트")
        | culture["분류"].str.startswith("축제-", na=False)
    ].copy()

    # 4. 공통 컬럼명으로 변경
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

    # 5. 좌표 변환 및 서울 주변 좌표 범위 확인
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

    # 6. 행사 시작 및 종료 시간 추출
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

    # 7. 행사 기간 계산 및 날짜 형식 통일
    culture["duration_days"] = (
        culture["end_date"] - culture["start_date"]
    ).dt.days + 1

    for col in ["start_date", "end_date"]:
        culture[col] = culture[col].dt.strftime("%Y-%m-%d")

    # 8. 동일 행사 중복 제거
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

    # 9. 최종 컬럼 선택 및 정렬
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
        "source",
        "source_url",
    ]]

    culture = culture.sort_values(
        ["start_date", "start_time", "venue_name"]
    ).reset_index(drop=True)

    # 10. 결과 저장 및 반환
    if save_path:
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