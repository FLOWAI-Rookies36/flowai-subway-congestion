"""검증에서 선택한 기본 MLP와 두 행사 잔차 MLP를 학습해 models/model.pkl에 저장한다."""
import argparse
import json
import os
import tempfile
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder
import pickle
from pathlib import Path

import cloudpickle
import holidays
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

TARGET = "expected_people"
BASE_NUMERIC = ["hour", "temp", "rain", "wind", "humidity", "snow", "day_of_week",
           "is_weekend", "is_rain_or_snow"]
INPUTS = ["date", "station", *BASE_NUMERIC]


def prepare(frame):
    data = frame[INPUTS].copy()
    date = pd.to_datetime(data["date"])
    unique = date.drop_duplicates()
    calendar = holidays.country_holidays("KR", years=unique.dt.year.unique().tolist())
    public = {d for d in unique if d.date() in calendar}
    data["holiday"] = date.isin(public).astype(int)
    data["service_day"] = data.day_of_week.where(data.holiday == 0, 6)
    return data


class HistoricalProfile:
    """훈련 기간의 역별 시간대 평균. 새 역에는 같은 시간·요일의 전체 역 평균을 적용한다."""

    def transform(self, data):
        keys = ["station", "hour", "service_day"]
        result = self.by_station.reindex(pd.MultiIndex.from_frame(data[keys])).to_numpy()
        fallback = self.by_time.reindex(pd.MultiIndex.from_frame(data[keys[1:]])).to_numpy()
        return np.nan_to_num(np.where(np.isnan(result), fallback, result), nan=self.global_mean)


def fit_profile(data, target):
    rows = data.assign(count=target)
    profile = HistoricalProfile()
    profile.by_station = rows.groupby(["station", "hour", "service_day"])["count"].mean()
    profile.by_time = rows.groupby(["hour", "service_day"])["count"].mean()
    profile.global_mean = float(np.mean(target))
    return profile


def features(data, typical):
    return np.column_stack([data[BASE_NUMERIC + ["holiday"]],
                            np.log1p(typical)]).astype("float32")


def scale_of(typical):
    return 100 + 0.25 * typical


def predict_batches(network, matrix, batch_size=8192):
    # 큰 은닉층을 전체 검증 기간에 적용할 때 최대 메모리 사용량을 제한한다.
    return np.concatenate([network.predict(matrix[i:i + batch_size])
                           for i in range(0, len(matrix), batch_size)])


class SubwayRegressor:
    """원본 11열 DataFrame을 받아 역·시간대별 승하차 예측치를 반환한다."""
    def predict(self, frame):
        data = prepare(frame)
        typical = self.profile.transform(data)
        inputs = self.scaler.transform(features(data, typical))
        return np.maximum(0, typical + self.weight * scale_of(typical) * predict_batches(self.network, inputs))


CATEGORIES = ["station", "event_type", "event_scale", "scale_method"]
EVENT_NUMERIC = ["hour", "is_weekend", "event_capacity", "scale_known", "event_count", "capacity_known",
           "expected_visitors_daily", "visitors_known", "scale_unknown_event_count",
           "event_duration_minutes", "is_before_event", "is_during_event",
           "is_after_event", "end_time_estimated"]

def event_features(rows, base):
    data = rows[CATEGORIES + EVENT_NUMERIC].copy()
    for key in ["event_capacity", "expected_visitors_daily", "event_duration_minutes"]:
        data[key] = np.log1p(data[key].fillna(0))
    data["usual_people"] = np.log1p(base)
    center = pd.to_datetime(rows.date) + pd.to_timedelta(rows.hour.replace(0, 24) + 0.5, unit="h")
    for key in ["event_start_times", "event_end_times"]:
        # 다중 행사에서는 해당 시간대에 가장 가까운 경계 시각을 사용한다.
        offsets = []
        for times, moment in zip(rows[key], center):
            diffs = [(moment - pd.Timestamp(t)).total_seconds()/3600 for t in json.loads(times) if t]
            offsets.append(min(diffs, key=abs) if diffs else 0)
        data[key] = np.clip(offsets, -24, 24)
    return data


class EventMLP:
    def predict(self, frame):
        pred = self.base.predict(frame)
        has = frame.has_event.eq(1).to_numpy()
        if has.any():
            features = event_features(frame.loc[has], pred[has])
            x = self.encoder.transform(features)
            correction = np.mean([net.predict(x) for net in self.nets], axis=0)
            pred[has] = np.maximum(0, pred[has] + 1000 * correction)
        return pred



BASE_SHAPE = (32, 64)
BASE_SEED = 42
BASE_EPOCHS = 8
BASE_WEIGHT = 0.5
EVENT_NETWORKS = (((128, 128, 128), 17), ((256, 256, 256), 42))
EVENT_EPOCHS = 64


def fit_base(train):
    data = prepare(train)
    target = train[TARGET].to_numpy(dtype=float)
    dates = np.sort(data.date.unique())
    typical = np.empty(len(train))
    # 해당 블록의 정답이 그 블록의 평균 특성에 들어가지 않게 한다.
    for block in np.array_split(dates, 5):
        held = data.date.isin(block).to_numpy()
        profile = fit_profile(data[~held], target[~held])
        typical[held] = profile.transform(data[held])
    model = SubwayRegressor()
    model.profile = fit_profile(data, target)
    model.scaler = StandardScaler()
    x = model.scaler.fit_transform(features(data, typical))
    residual = ((target - typical) / scale_of(typical)).astype("float32")
    model.network = MLPRegressor(hidden_layer_sizes=BASE_SHAPE, activation="relu",
                                 solver="adam", learning_rate_init=.001, alpha=.0001,
                                 batch_size=min(len(x), 2048), random_state=BASE_SEED)
    for _ in range(BASE_EPOCHS):
        model.network.partial_fit(x, residual)
    model.weight = BASE_WEIGHT
    model.epoch = BASE_EPOCHS
    return model


def fit_events(base, train):
    model = EventMLP()
    model.base = base
    base_pred = base.predict(train)
    frame = event_features(train, base_pred)
    model.encoder = ColumnTransformer([
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False, dtype=np.float32), CATEGORIES),
        ("num", StandardScaler(), [col for col in frame if col not in CATEGORIES]),
    ], sparse_threshold=1.0)
    x = model.encoder.fit_transform(frame).astype("float32")
    residual = ((train[TARGET].to_numpy() - base_pred) / 1000).astype("float32")
    model.nets = []
    for shape, seed in EVENT_NETWORKS:
        net = MLPRegressor(hidden_layer_sizes=shape, activation="relu", solver="adam",
                           learning_rate_init=.001, alpha=.001, batch_size=min(128, len(x)),
                           random_state=seed)
        for _ in range(EVENT_EPOCHS):
            net.partial_fit(x, residual)
        model.nets.append(net)
    return model


def evaluate(split, model, data):
    x = data.drop(columns=TARGET)
    actual = data[TARGET].to_numpy()
    pred = model.predict(x)
    event = data.has_event.eq(1).to_numpy()
    for group, mask in (("전체", np.ones(len(data), dtype=bool)), ("행사", event), ("비행사", ~event)):
        if mask.any():
            y, p = actual[mask], pred[mask]
            r2 = r2_score(y, p) if len(y) > 1 and np.ptp(y) else float("nan")
            print(f"{split} {group} | {len(y):,}행 | MAE {mean_absolute_error(y,p):,.2f}명"
                  f" | RMSE {np.sqrt(mean_squared_error(y,p)):,.2f}명 | R² {r2:.5f}")
    return pred


def train(csv, output):
    required = {TARGET, *INPUTS, *CATEGORIES, *EVENT_NUMERIC, "has_event",
                "event_start_times", "event_end_times"}
    raw = pd.read_csv(csv, usecols=lambda col: col in required, low_memory=False)
    if missing := required.difference(raw.columns):
        raise ValueError(f"CSV에 필요한 열이 없습니다: {sorted(missing)}")
    raw["date"] = pd.to_datetime(raw["date"], errors="raise").dt.strftime("%Y-%m-%d")
    raw = raw.sort_values("date", kind="stable").reset_index(drop=True)
    dates = np.sort(raw.date.unique())
    if len(dates) < 10:
        raise ValueError("날짜순 분할 및 기본 모델 내부 5분할에 필요한 날짜가 부족합니다.")
    cut1, cut2 = dates[int(.6 * len(dates))], dates[int(.8 * len(dates))]
    tr = raw.date < cut1
    va = raw.date.between(cut1, cut2, inclusive="left")
    te = raw.date >= cut2
    event = raw.has_event.eq(1)
    if not (tr & event).any() or (va & event).sum() < 2:
        raise ValueError("행사 학습 행 1개 이상과 행사 검증 행 2개 이상이 필요합니다.")
    if raw.loc[va & event, TARGET].nunique() < 2:
        raise ValueError("행사 검증 R²를 비교하려면 서로 다른 실제 인원이 필요합니다.")
    print(f"검증 시작 {cut1} | 테스트 시작 {cut2}", flush=True)
    base = fit_base(raw.loc[tr])
    model = fit_events(base, raw.loc[tr & event])
    evaluate("검증", model, raw.loc[va])
    expected = evaluate("테스트", model, raw.loc[te])
    X = raw.loc[te].drop(columns=TARGET)
    output.parent.mkdir(parents=True, exist_ok=True)
    # 복원 및 예측 확인이 끝난 파일만 서비스 경로에 배치한다.
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as tmp:
        temp_path = Path(tmp.name)
    try:
        with temp_path.open("wb") as stream:
            cloudpickle.dump(model, stream, protocol=5)
        with temp_path.open("rb") as stream:
            restored = pickle.load(stream)
        pred = restored.predict(X)
        np.testing.assert_allclose(pred, expected, rtol=1e-6)
        os.replace(temp_path, output)
    finally:
        temp_path.unlink(missing_ok=True)
    print(f"저장 완료 {output}", flush=True)
if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", nargs="?", type=Path,
                        default=root / "data/training/master_subway_weather_event.csv")
    parser.add_argument("--output", type=Path, default=root / "models/model.pkl")
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        train(args.csv, args.output)
