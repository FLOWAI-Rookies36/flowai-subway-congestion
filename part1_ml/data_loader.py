"""
Part 1: 지하철 승하차 및 기상청(ASOS) 데이터 전처리·마스터 병합 모듈 (담당: 이진)
"""

from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[1] / "data/subway_weather"


def load_and_merge_data(
    subway_path: str = str(DATA_DIR / "서울교통공사_역별 일별 시간대별 승하차인원 정보_20251231.csv"),
    weather_path: str = str(DATA_DIR / "종관기상관측(ASOS)2025서울.csv"),
    save_path: str | None = str(DATA_DIR / "master_subway_weather.csv"),
) -> pd.DataFrame:
    """지하철·날씨 원본 CSV를 정제 및 병합하여 마스터 DataFrame을 반환합니다."""

    # 1. 지하철 승하차 데이터 전처리
    sub = pd.read_csv(subway_path, encoding="cp949")
    sub = sub.dropna(how="all")  # 원본 하단 빈 행(134개) 제거

    # Join Key 통일: 부역명 괄호 제거(예: '월드컵경기장(성산)' -> '월드컵경기장') 및 날짜 정제
    sub["station"] = sub["역명"].str.replace(r"\(.*\)", "", regex=True).str.strip()
    sub["date"] = sub["수송일자"].str.strip()

    # Wide -> Long 변환 (가로 시간대 컬럼을 세로 행으로 변환해 병합 키 구조 통일)
    time_cols = [c for c in sub.columns if "시간대" in c or "시이전" in c or "시이후" in c]
    sub_long = sub.melt(
        id_vars=["date", "station", "승하차구분"],
        value_vars=time_cols,
        var_name="time_slot",
        value_name="people",
    )

    def _parse_hour(slot: str) -> int:
        if slot == "06시이전":
            return 5
        if slot == "24시이후":
            return 0
        return int(slot.split("-")[0])

    sub_long["hour"] = sub_long["time_slot"].apply(_parse_hour)

    # 환승역(다중 호선) 및 승·하차 인원 합산 -> 역·시간대별 총 유동인구(Y) 산출
    sub_master = (
        sub_long.groupby(["date", "station", "hour"], as_index=False)["people"]
        .sum()
        .rename(columns={"people": "expected_people"})
    )
    sub_master["expected_people"] = sub_master["expected_people"].astype(int)

    # 2. 기상청 날씨 데이터 전처리
    wea = pd.read_csv(weather_path, encoding="cp949")
    wea["dt"] = pd.to_datetime(wea["일시"])
    wea["date"] = wea["dt"].dt.strftime("%Y-%m-%d")
    wea["hour"] = wea["dt"].dt.hour

    wea_clean = wea[["date", "hour", "기온(°C)", "강수량(mm)", "풍속(m/s)", "습도(%)", "적설(cm)"]].copy()
    wea_clean.columns = ["date", "hour", "temp", "rain", "wind", "humidity", "snow"]
    wea_clean[["rain", "snow"]] = wea_clean[["rain", "snow"]].fillna(0)  # 무강수·무적설 NaN -> 0 처리

    # 3. 마스터 데이터 병합 및 결측치 보정
    master = pd.merge(sub_master, wea_clean, on=["date", "hour"], how="left")

    # 1/1 00시(첫 행) 및 12/31 01~23시 경계 구간 결측치까지 채우기 위해 ffill 후 bfill 연속 적용
    weather_cols = ["temp", "rain", "wind", "humidity", "snow"]
    master[weather_cols] = master[weather_cols].ffill().bfill()

    # 4. 파생변수 생성
    dt_series = pd.to_datetime(master["date"])
    master["day_of_week"] = dt_series.dt.day_of_week  # Pandas 경고(Warning) 방지를 위해 day_of_week 사용
    master["is_weekend"] = (master["day_of_week"] >= 5).astype(int)
    master["is_rain_or_snow"] = ((master["rain"] > 0) | (master["snow"] > 0)).astype(int)

    # 5. 결과 저장 및 반환 (모듈 import 시 불필요한 출력 방지를 위해 내부 print문 생략)
    if save_path:
        # 원본 CSV 보존을 위해 별도 파일로 저장 (엑셀·파이썬 한글 호환용 utf-8-sig)
        Path(save_path).parent.mkdir(parents=True, exist_ok=True)
        master.to_csv(save_path, index=False, encoding="utf-8-sig")

    return master


if __name__ == "__main__":
    df = load_and_merge_data()
    print(f"마스터 데이터 생성 완료: {df.shape} | 결측치: {df.isnull().sum().sum()}개")