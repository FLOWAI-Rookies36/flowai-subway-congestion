"""
서울시 역사마스터 정보(CSV) → 1~9호선 노선도용 데이터(data/subway_lines.csv) 생성

실행:  python scripts/build_subway_lines.py
입력:  data/서울시 역사마스터 정보.csv  (서울 열린데이터광장, CP949 인코딩)
출력:  data/subway_lines.csv  (UTF-8)

출력 컬럼
  line        호선 (1호선 ~ 9호선)
  segment     구간 (본선 / 2호선 성수지선·신정지선 / 5호선 하남선·마천지선 / 6호선 응암순환)
  seq         구간 안에서 선을 잇는 순서 (0부터)
  station_id  역사_ID
  name        괄호를 뗀 역 이름 (예: 잠실(송파구청) → 잠실)  ← 다른 데이터와 합칠 때 키로 사용
  name_full   원래 역 이름
  lat, lon    위도, 경도
  transfer    1~9호선 안에서 2개 이상 호선이 지나는 환승역이면 True

노선도 그리는 법: (line, segment) 별로 seq 순서대로 점을 이으면 된다.
  - 2호선 본선은 순환선이라 마지막 행에 시청(201)을 한 번 더 넣어 원을 닫았다.
  - 지선은 분기역에서 시작하도록 분기역 행을 앞에 넣었다.
    (2호선 성수지선=성수, 신정지선=신도림 / 5호선 하남선=상일동, 마천지선=강동)
  - 6호선 응암순환은 응암으로 다시 돌아오게 닫았다.
  - 8호선 남위례(2828)는 ID가 마지막이지만 실제 위치인 복정-산성 사이에 넣었다.
"""
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "서울시 역사마스터 정보.csv"
OUT = ROOT / "data" / "subway_lines.csv"

LINES = [f"{i}호선" for i in range(1, 10)]


def clean_name(s: str) -> str:
    return re.sub(r"\(.*?\)", "", str(s)).strip()


def main():
    df = pd.read_csv(SRC, encoding="cp949")
    df["호선"] = df["호선"].replace({"9호선(연장)": "9호선"})
    df = df[df["호선"].isin(LINES)].copy()
    df["name"] = df["역사명"].map(clean_name)

    rows = []

    def add(line, segment, ids):
        g = df[df["호선"] == line].set_index("역사_ID")
        for seq, sid in enumerate(ids):
            r = g.loc[sid]
            rows.append({"line": line, "segment": segment, "seq": seq, "station_id": sid,
                         "name": r["name"], "name_full": r["역사명"], "lat": r["위도"], "lon": r["경도"]})

    for line in LINES:
        ids = sorted(df.loc[df["호선"] == line, "역사_ID"])
        if line == "2호선":
            main_ids = [i for i in ids if 201 <= i <= 243]
            add(line, "본선", main_ids + [201])                 # 순환선: 시청으로 닫기
            add(line, "성수지선", [211, 244, 245, 250, 246])     # 성수-용답-신답-용두-신설동
            add(line, "신정지선", [234, 247, 248, 249])          # 신도림-도림천-양천구청-신정네거리
        elif line == "5호선":
            add(line, "본선", list(range(2511, 2555)))                  # 방화 ~ 상일동
            add(line, "하남선", [2554, 2562, 2563, 2564, 2565, 2566])   # 상일동-강일-미사-하남풍산-하남시청-하남검단산
            add(line, "마천지선", [2549] + list(range(2555, 2562)))     # 강동-둔촌동-...-마천
        elif line == "6호선":
            add(line, "응암순환", list(range(2611, 2617)) + [2611])     # 응암-역촌-불광-독바위-연신내-구산-응암
            add(line, "본선", [2611] + list(range(2617, 2650)))         # 응암-새절-...-신내
        elif line == "8호선":
            add(line, "본선", [i for i in ids if i <= 2821] + [2828] + [i for i in ids if 2822 <= i <= 2827])  # 남위례는 복정-산성 사이
        else:
            add(line, "본선", ids)

    out = pd.DataFrame(rows)
    lines_per_name = out.drop_duplicates(["name", "line"]).groupby("name")["line"].nunique()
    out["transfer"] = out["name"].map(lines_per_name).fillna(1) > 1
    out.to_csv(OUT, index=False, encoding="utf-8-sig")
    print(f"저장: {OUT}  ({len(out)}행, 역 {out['name'].nunique()}개)")
    print(out.groupby(["line", "segment"]).size().to_string())


if __name__ == "__main__":
    main()
