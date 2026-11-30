"""
행사 안내 화면(C1)용 데이터 연결부 — 화면은 이 파일만 통해 행사 데이터를 받는다.

▶ A2 는 이 파일을 고칠 필요 없음. 할 일은 두 가지뿐:
    ① services/data.py 의 get_events() 가 아래 열을 가진 표를 돌려주게 하기
    ② 같은 파일의 EVENTS_READY = True
  그러면 행사 안내 화면(분류·캘린더·역/호선 필터·목록·지도·TOP 5·동시 개최)이 자동으로 채워진다.

[연동 방법: A2 / B 담당]
  1) services/data.py 에 EVENTS_READY = True 를 추가하면 '연동 전' 화면이 실제 데이터 화면으로 바뀐다.
     (현재 get_events() 는 화면 확인용 예시 값이므로 False 상태에서는 화면에 보여주지 않는다)
  2) get_events() 가 아래 열을 가진 DataFrame 을 돌려주면 된다. 없는 열은 빈 값으로 처리한다.
       필수  event_name, date
       권장  event_id, category(또는 event_type), start, end("HH:MM"), venue, venue_lat, venue_lon,
             station, station_id(역사마스터 ID), line, image_url, detail_url, description,
             end_date(여러 날 진행되는 축제·전시의 마지막 날), time_daily(True: start~end 가 매일 같은 운영 시간)
     · category 는 서울시 문화행사 OpenAPI 분류값(CODENAME) 그대로 줘도 된다 → 아래 CATEGORY_MAP 으로 5개 분류
     · 같은 이름의 역(예: 신촌)은 station_id 또는 line 이 있어야 정확히 연결된다. 이름만으로 임의 연결하지 않는다
     · end 가 없으면 '종료 시간 정보 없음'으로 표시하고 동시 개최 판단에서 제외한다 (임의 추정 없음)
     · 여러 날 행사는 date~end_date 기간 전체를 캘린더·날짜 필터·TOP 5 에 반영한다.
       동시 개최 판단에는 time_daily=True 일 때만 넣는다 (날짜별 시간을 모르면 판단하지 않음)

화면은 행사명·일정·건수·순위·중첩 시간을 만들지 않는다. 모두 위 데이터에서 계산한다.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

DATA = Path(__file__).resolve().parent.parent / "data"
CATEGORIES = ["전체", "스포츠", "공연", "축제", "전시·문화"]

# 원본 분류값 → 화면 분류 5개. 여기 없는 값(예: 기타)은 '전체'에서만 보인다
#   · 서울시 문화행사 OpenAPI 분류(CODENAME): 콘서트·클래식·국악·무용·연극·뮤지컬/오페라·독주/독창회·
#     전시/미술·교육/체험·영화·축제-○○·기타
#   · 현재 services/data.py 의 event_type: 스포츠·공연·전시
#   · 스포츠 경기 일정(야구·축구 등)은 문화행사 API 에 없으므로 A2 가 붙일 때 아래 종목명 또는 '스포츠'로 준다
CATEGORY_MAP = {
    "스포츠": "스포츠", "경기": "스포츠", "프로야구": "스포츠", "야구": "스포츠", "프로축구": "스포츠",
    "축구": "스포츠", "농구": "스포츠", "배구": "스포츠", "마라톤": "스포츠",
    "공연": "공연", "콘서트": "공연", "클래식": "공연", "국악": "공연", "무용": "공연", "연극": "공연",
    "뮤지컬/오페라": "공연", "뮤지컬": "공연", "오페라": "공연", "독주/독창회": "공연", "음악": "공연",
    "축제": "축제", "야시장": "축제",
    "전시": "전시·문화", "전시/미술": "전시·문화", "전시·문화": "전시·문화", "문화": "전시·문화",
    "문화행사": "전시·문화", "교육/체험": "전시·문화", "체험": "전시·문화", "영화": "전시·문화",
    "박람회": "전시·문화", "박물관": "전시·문화", "특별전": "전시·문화",
}
COLUMNS = ["event_id", "event_name", "category", "raw_category", "date", "end_date", "time_daily", "start", "end",
           "venue", "venue_lat",
           "venue_lon", "station", "station_id", "line", "image_url", "detail_url", "description", "group_id"]
_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)")


# ---------------- 역사(지하철역) 묶음: 이름이 같아도 호선·위치가 다르면 다른 역 ----------------
@st.cache_data
def station_groups() -> pd.DataFrame:
    """data/station_info.csv 1행 = 실제 역 1곳 (환승 호선 묶음). group_id = '역이름|호선1|호선2'
    station_ids: data/stations.json(서울시 역사마스터)의 역사 ID 중 이 역에 속하는 것"""
    info = pd.read_csv(DATA / "station_info.csv", encoding="utf-8-sig")
    info["lines"] = info["lines"].astype(str).str.split("|")
    info["group_id"] = info["name"] + "|" + info["lines"].str.join("|")
    info["station_ids"] = [[] for _ in range(len(info))]
    recs = json.loads((DATA / "stations.json").read_text(encoding="utf-8"))
    by_name: dict[str, list[int]] = {}
    for i, n in enumerate(info["name"]):
        by_name.setdefault(n, []).append(i)
    lines, lat, lon = info["lines"].tolist(), info["lat"].tolist(), info["lon"].tolist()
    for r in recs:  # 같은 이름 묶음 중 가장 가까운 곳 (호선이 겹치는 묶음 우선)
        same = by_name.get(r["name"])
        if not same:
            continue
        cand = [i for i in same if r["line"] in lines[i]] or same
        i = min(cand, key=lambda k: (lat[k] - r["lat"]) ** 2 + (lon[k] - r["lon"]) ** 2)
        info.at[i, "station_ids"].append(int(r["station_id"]))
    dup = info["name"].duplicated(keep=False)
    info["label"] = info["name"] + (" (" + info["lines"].str.join("·") + ")").where(dup, "")
    return info[["group_id", "name", "label", "lines", "transfer", "region", "lat", "lon", "station_ids"]]


def group_options(line: str | None = None) -> list[str]:
    g = station_groups()
    if line:
        g = g[g["lines"].map(lambda ls: line in ls)]
    return g.sort_values(["name", "group_id"])["group_id"].tolist()


def group_row(gid: str | None) -> dict | None:
    if not gid:
        return None
    g = station_groups()
    hit = g[g["group_id"] == gid]
    return None if hit.empty else hit.iloc[0].to_dict()


def all_lines() -> list[str]:
    s = set()
    for ls in station_groups()["lines"]:
        s.update(ls)
    return sorted(s)


def _match_group(station, station_id, line) -> str | None:
    """행사 → 역 묶음. ID → (이름+호선) → (이름이 1곳뿐일 때 이름) 순서. 그 외는 연결하지 않음"""
    g = station_groups()
    if pd.notna(station_id) and str(station_id).strip():
        try:
            sid = int(float(station_id))
            hit = g[g["station_ids"].map(lambda ids: sid in ids)]
            if not hit.empty:
                return hit.iloc[0]["group_id"]
        except ValueError:
            pass
    if not isinstance(station, str) or not station.strip():
        return None
    name = station.strip()
    name = name[:-1] if name.endswith("역") and name not in set(g["name"]) else name
    same = g[g["name"] == name]
    if isinstance(line, str) and line.strip():
        hit = same[same["lines"].map(lambda ls: line.strip() in ls)]
        if not hit.empty:
            return hit.iloc[0]["group_id"]
    return same.iloc[0]["group_id"] if len(same) == 1 else None


# ---------------- 행사 데이터 ----------------
def _time(v) -> str | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    m = _TIME.match(str(v).strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def _category(v) -> str | None:
    if not isinstance(v, str) or not v.strip():
        return None
    v = v.strip()
    if v in CATEGORY_MAP:
        return CATEGORY_MAP[v]
    if "축제" in v:  # 축제-문화/예술, 불꽃축제, 음식축제 등
        return "축제"
    return None


def normalize(raw: pd.DataFrame) -> pd.DataFrame:
    """get_events() 결과 → 화면 공통 형식 (없는 열은 빈 값)"""
    if raw is None or len(raw) == 0:
        return pd.DataFrame(columns=COLUMNS)
    df = raw.copy()
    for c in COLUMNS:
        if c not in df.columns:
            df[c] = None
    df["raw_category"] = raw["category"] if "category" in raw else raw.get("event_type")
    df["category"] = df["raw_category"].map(_category)
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
    df = df[df["date"].notna() & df["event_name"].notna()].copy()
    ed = pd.to_datetime(df["end_date"], errors="coerce").dt.date
    df["end_date"] = [e if pd.notna(e) and isinstance(e, date) and e >= d else d for d, e in zip(df["date"], ed)]  # 없으면 하루 행사
    df["time_daily"] = df["time_daily"].map(lambda v: v is True or str(v).strip().lower() in ("true", "1", "y"))
    df["start"], df["end"] = df["start"].map(_time), df["end"].map(_time)
    df["event_id"] = [str(e) if pd.notna(e) and str(e) else f"row{i}" for i, e in zip(df.index, df["event_id"])]
    df["group_id"] = [_match_group(s, sid, ln) for s, sid, ln in zip(df["station"], df["station_id"], df["line"])]
    df = df.astype({c: object for c in COLUMNS})
    df = df.where(df.notna(), None)  # 빈 값은 모두 None (NaN 이 '값 있음'으로 보이지 않게)
    return df[COLUMNS].sort_values(["date", "start"], na_position="last").reset_index(drop=True)


def load_events(target_date: date | None = None) -> tuple[str, pd.DataFrame, str | None]:
    """Selected week from the shared A2 snapshot, never the sample feed."""
    from services import data as D
    from part1_ml.events.live.live_event_features import sessions
    status, raw, sources = D.poll_live_event_rows(target_date or date.today())
    if status != "ready":
        return ("pending" if status == "loading" else "error"), pd.DataFrame(columns=COLUMNS), None

    def val(row, key):
        v = row.get(key)
        return None if v is None or pd.isna(v) else v

    rows = []
    for _, r in raw.iterrows():
        title = val(r, "event_name")
        if not title or not str(title).strip() or title in {"일반행사", "문화행사"}:
            continue
        first, last = val(r, "start_date"), val(r, "end_date")
        if not first or not last:
            continue
        schedule, _ = sessions(r)
        mapped = val(r, "mapping_status") == "완료"
        # Do not invent a daily schedule or an end time for overlap detection.
        start = val(r, "start_time") if schedule else None
        end = val(r, "end_time") if schedule else None
        if schedule and schedule[0][3]:
            end = None  # existing overlap UI excludes overnight intervals
        note = None if schedule else "실제 개최일 또는 시간 미확정 · 원본 행사 기간 기준"
        if schedule and schedule[0][3]:
            note = "익일 종료 일정 · 동시 개최 집계 제외"
        rows.append({
            "event_id": str(r["event_id"]), "event_name": title,
            "category": val(r, "event_type"), "date": first, "end_date": last,
            "start": start, "end": end, "time_daily": False,
            "venue": val(r, "venue_name"), "venue_lat": val(r, "latitude"),
            "venue_lon": val(r, "longitude"),
            "station": val(r, "station") if mapped else None,
            "station_id": val(r, "station_id") if mapped else None,
            "line": val(r, "line") if mapped else None,
            "image_url": val(r, "image_url"), "detail_url": val(r, "source_url"),
            "description": note,
        })
    result = normalize(pd.DataFrame(rows))
    day = target_date or date.today()
    lo = day - timedelta(days=day.weekday())
    hi = lo + timedelta(days=6)
    if not result.empty:
        result = result[(result["date"] <= hi) & (result["end_date"] >= lo)].copy()
    result.attrs["source_statuses"] = sources
    return "ok", result, None


# ---------------- 필터 · 집계 ----------------
def event_lines(gid: str | None) -> list[str]:
    r = group_row(gid)
    return list(r["lines"]) if r else []


def filter_events(df: pd.DataFrame, cat: str = "전체", day: date | None = None, line: str | None = None,
                  gid: str | None = None, q: str = "") -> pd.DataFrame:
    if df.empty:
        return df
    out = df
    if cat and cat != "전체":
        out = out[out["category"] == cat]
    if line:
        out = out[out["group_id"].map(lambda g: line in event_lines(g))]
    if gid:
        out = out[out["group_id"] == gid]
    if q and q.strip():
        k = q.strip().lower()
        text = (out["event_name"].fillna("").astype(str) + " " + out["venue"].fillna("").astype(str) + " "
                + out["station"].fillna("").astype(str)).str.lower()
        out = out[text.str.contains(k, regex=False)]
    if day:  # 여러 날 행사는 기간 안의 날짜면 포함
        out = out[(out["date"] <= day) & (out["end_date"] >= day)]
    return out


def active_days(df: pd.DataFrame, lo: date, hi: date) -> set[date]:
    """lo~hi 안에서 행사가 열리는 날 (여러 날 행사는 실제 기간 전체)"""
    days = set()
    for s, e in zip(df["date"], df["end_date"]) if not df.empty else []:
        d, last = max(s, lo), min(e, hi)
        while d <= last:
            days.add(d)
            d += timedelta(days=1)
    return days


def top_stations(df: pd.DataFrame, today: date, days: int = 7) -> pd.DataFrame:
    """향후 days 일 행사 건수 기준 역 순위 (최대 5곳, 실제 있는 역만)"""
    if df.empty:
        return pd.DataFrame(columns=["group_id", "count"])
    win = df[(df["end_date"] >= today) & (df["date"] < today + timedelta(days=days)) & df["group_id"].notna()]
    if win.empty:
        return pd.DataFrame(columns=["group_id", "count"])
    c = win.groupby("group_id").size().reset_index(name="count")
    return c.sort_values(["count", "group_id"], ascending=[False, True]).head(5).reset_index(drop=True)


def _min(t: str) -> int:
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def overlaps(df: pd.DataFrame, days: list[date]) -> list[dict]:
    """같은 역·같은 날, 시작·종료 시간이 모두 확인된 행사 중 시간이 겹치는 묶음 (days 의 각 날짜 기준).
    여러 날 행사는 time_daily=True(매일 같은 운영 시간)일 때만 판단에 넣는다.
    반환: [{group_id, date, events:[{name,start,end,s,e}], segments:[(s,e)분]}] — 겹치는 행사 수가 많은 순"""
    if df.empty:
        return []
    ok = df[df["group_id"].notna() & df["start"].notna() & df["end"].notna()
            & ((df["end_date"] == df["date"]) | df["time_daily"])].copy()
    if ok.empty:
        return []
    ok["s"], ok["e"] = ok["start"].map(_min), ok["end"].map(_min)
    ok = ok[ok["e"] > ok["s"]]  # 자정을 넘기는 등 해석이 필요한 값은 판단하지 않음
    rows = [r._asdict() | {"on": d} for d in days for r in ok.itertuples(index=False) if r.date <= d <= r.end_date]
    if not rows:
        return []
    ok = pd.DataFrame(rows)
    out = []
    for (gid, d), g in ok.groupby(["group_id", "on"]):
        g = g.sort_values("s")
        cluster, end = [], -1
        clusters = []
        for r in g.itertuples():
            if cluster and r.s < end:
                cluster.append(r); end = max(end, r.e)
            else:
                if len(cluster) > 1:
                    clusters.append(cluster)
                cluster, end = [r], r.e
        if len(cluster) > 1:
            clusters.append(cluster)
        for cl in clusters:
            segs = []
            for i, a in enumerate(cl):
                for b in cl[i + 1:]:
                    s, e = max(a.s, b.s), min(a.e, b.e)
                    if e > s:
                        segs.append((s, e))
            segs.sort()
            merged = []
            for s, e in segs:
                if merged and s <= merged[-1][1]:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], e))
                else:
                    merged.append((s, e))
            out.append({"group_id": gid, "date": d, "segments": merged,
                        "events": [{"name": r.event_name, "start": r.start, "end": r.end, "s": r.s, "e": r.e,
                                    "category": r.category} for r in cl]})
    out.sort(key=lambda o: (-len(o["events"]), o["date"], o["group_id"]))
    return out


def fmt_min(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"
