"""
Part 1: 프로야구 경기 데이터 전처리 모듈 (담당: A2)
"""

from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parents[3]


def preprocess_baseball_data(
    baseball_path: str = str(BASE_DIR / "data/events/raw/프로스포츠_구장인근_신고접수_융합데이터_야구_2025_2025.csv"),
    save_path: str | None = str(BASE_DIR / "data/events/processed/baseball_events.csv"),
) -> pd.DataFrame:
    """프로야구 원본 CSV에서 서울 지역 경기 정보를 추출하고 정제합니다."""

    baseball_cols = [
        "prgrs_yn",
        "hdmt_ymd",
        "hdmt_plc_nm",
        "hr",
        "home_team_nm",
        "away_team_nm",
        "atd_cnt",
    ]

    baseball = pd.read_csv(
        baseball_path,
        encoding="utf-8-sig",
        usecols=baseball_cols,
    )

    # 실제 진행된 경기 중 잠실·고척 경기만 사용한다.
    baseball = baseball[
        (baseball["prgrs_yn"] == "Y")
        & (baseball["hdmt_plc_nm"].isin(["잠실", "고척"]))
    ].copy()

    baseball = baseball.drop_duplicates(
        subset=[
            "hdmt_ymd",
            "hdmt_plc_nm",
            "hr",
            "home_team_nm",
            "away_team_nm",
        ]
    ).copy()

    baseball["hdmt_ymd"] = pd.to_datetime(
        baseball["hdmt_ymd"].astype(int).astype(str),
        format="%Y%m%d",
    ).dt.strftime("%Y-%m-%d")

    baseball["hr"] = pd.to_datetime(
        baseball["hr"].astype(int).astype(str).str.zfill(6),
        format="%H%M%S",
    ).dt.strftime("%H:%M:%S")

    baseball["atd_cnt"] = baseball["atd_cnt"].astype(int)

    baseball["hdmt_plc_nm"] = baseball["hdmt_plc_nm"].replace({
        "잠실": "잠실야구장",
        "고척": "고척스카이돔",
    })

    baseball = baseball.rename(columns={
        "hdmt_ymd": "start_date",
        "hdmt_plc_nm": "venue_name",
        "hr": "start_time",
        "home_team_nm": "home_team",
        "away_team_nm": "away_team",
        "atd_cnt": "attendance",
    })

    baseball["event_name"] = (
        baseball["home_team"] + " vs " + baseball["away_team"]
    )
    baseball["event_type"] = "스포츠"
    baseball["end_date"] = baseball["start_date"]
    baseball["source"] = "소방안전 빅데이터 플랫폼"

    baseball = baseball[[
        "event_name",
        "event_type",
        "start_date",
        "end_date",
        "start_time",
        "venue_name",
        "home_team",
        "away_team",
        "attendance",
        "source",
    ]]

    baseball = baseball.sort_values(
        ["start_date", "start_time", "venue_name"]
    ).reset_index(drop=True)

    if save_path:
        Path(save_path).parent.mkdir(parents=True, exist_ok=True)
        baseball.to_csv(
            save_path,
            index=False,
            encoding="utf-8-sig",
        )

    return baseball


if __name__ == "__main__":
    df = preprocess_baseball_data()

    print(f"야구 데이터 전처리 완료: {df.shape}")
    print(f"결측치: {df.isnull().sum().sum()}개")

    print("\n[경기장별 경기 수]")
    print(df["venue_name"].value_counts())

    print("\n[전처리 결과 상위 5개]")
    print(df.head().to_string(index=False))