"""서울 지하철 기본 MLP와 행사 잔차 앙상블의 통합 학습."""
import argparse
import copy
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


class SubwayRegressor:
    """원본 11열 DataFrame을 받아 역·시간대별 승하차 예측치를 반환한다."""
    def predict(self, frame):
        data = prepare(frame)
        typical = self.profile.transform(data)
        inputs = self.scaler.transform(features(data, typical))
        return np.maximum(0, typical + self.weight * scale_of(typical) * self.network.predict(inputs))


def base_metrics(actual, pred):
    return [float(mean_absolute_error(actual, pred)), float(np.sqrt(mean_squared_error(actual, pred))),
            float(r2_score(actual, pred))]


def fit_base(raw, train_rows, val_rows):
    dates = np.sort(raw.loc[train_rows, "date"].unique())
    data = prepare(raw)
    train_x, val_x = data[train_rows], data[val_rows]
    train_y = raw.loc[train_rows, TARGET].to_numpy()
    val_y = raw.loc[val_rows, TARGET].to_numpy()
    # 훈련 행의 평균 특성에는 해당 날짜 블록의 정답을 사용하지 않는다.
    folds = np.array_split(dates, 5)
    typical = np.empty(len(train_y))
    for fold in folds:
        held = train_x.date.isin(fold).to_numpy()
        typical[held] = fit_profile(train_x[~held], train_y[~held]).transform(train_x[held])
    model = SubwayRegressor()
    model.profile = fit_profile(train_x, train_y)
    val_typical = model.profile.transform(val_x)
    model.scaler = StandardScaler()
    inputs = model.scaler.fit_transform(features(train_x, typical))
    val_inputs = model.scaler.transform(features(val_x, val_typical))
    residual = ((train_y - typical) / scale_of(typical)).astype("float32")
    best_mae = np.inf
    for shape in [(32, 16), (64, 32), (128, 32), (128, 64)]:
        net = MLPRegressor(hidden_layer_sizes=shape, batch_size=2048, random_state=42,
                           learning_rate_init=.001, activation="relu")
        best_local = np.inf
        for epoch in range(1, 13):
            net.partial_fit(inputs, residual)
            correction = scale_of(val_typical) * net.predict(val_inputs)
            weights = [0, 0.05, 0.1, 0.25, 0.5, 1]
            weight = min(weights, key=lambda w: np.abs(val_y - np.maximum(0, val_typical + w * correction)).mean())
            scores = base_metrics(val_y, np.maximum(0, val_typical + weight * correction))
            if scores[0] < best_local:
                best_local, best_epoch, best_scores, best_weight = scores[0], epoch, scores, weight
            if scores[0] < best_mae:
                best_mae = scores[0]
                model.network = copy.deepcopy(net)
                model.weight = weight
            if epoch - best_epoch >= 3:
                break
        print(f"기본 MLP {shape} | epoch {best_epoch} | 검증 MAE {best_scores[0]:.2f} | 보정 비중 {best_weight}", flush=True)
    return model


CATEGORIES = ["station", "event_type", "event_scale", "scale_method"]
EVENT_NUMERIC = ["hour", "is_weekend", "event_capacity", "scale_known", "event_count", "capacity_known",
           "expected_visitors_daily", "visitors_known", "scale_unknown_event_count",
           "event_duration_minutes", "is_before_event", "is_during_event",
           "is_after_event", "end_time_estimated"]
SHAPES = [(32,), (64,), (32,32), (64,64), (128,128), (64,64,64), (256,), (256,256), (128,128,128), (256,256,256)]
SEEDS = [17, 42, 73]


def event_features(rows, base):
    data = rows[CATEGORIES + EVENT_NUMERIC].copy()
    for key in ["event_capacity", "expected_visitors_daily", "event_duration_minutes"]:
        data[key] = np.log1p(data[key].fillna(0))
    data["usual_people"] = np.log1p(base)
    center = pd.to_datetime(rows.date) + pd.to_timedelta(rows.hour + 0.5, unit="h")
    for key in ["event_start_times", "event_end_times"]:
        # 다중 행사에서는 해당 시간대에 가장 가까운 경계 시각을 사용한다.
        offsets = []
        for times, moment in zip(rows[key], center):
            diffs = [(moment - pd.Timestamp(t)).total_seconds()/3600 for t in json.loads(times) if t]
            offsets.append(min(diffs, key=abs) if diffs else 0)
        data[key] = np.clip(offsets, -24, 24)
    return data


def metrics(y, p):
    return dict(mae=mean_absolute_error(y,p), rmse=np.sqrt(mean_squared_error(y,p)), r2=r2_score(y,p),
                hit10=float(np.mean(abs(y-p)<=0.1*y)))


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


def fit_events(base, train, valid, select_by):
    model = EventMLP()
    model.base = base
    bt, bv = base.predict(train), base.predict(valid)
    ft, fv = event_features(train, bt), event_features(valid, bv)
    model.encoder = ColumnTransformer([
        ("category", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORIES),
        ("numeric", StandardScaler(), [col for col in ft if col not in CATEGORIES]),
    ])
    xt = model.encoder.fit_transform(ft).astype("float32")
    xv = model.encoder.transform(fv).astype("float32")
    residual = ((train[TARGET].to_numpy() - bt) / 1000).astype("float32")
    best = {"mae": np.inf, "r2": -np.inf}
    winners = {}
    for shape in SHAPES:
        nets = [MLPRegressor(hidden_layer_sizes=shape, batch_size=128, alpha=.001,
                             random_state=seed) for seed in SEEDS]
        for epoch in range(1, 65):
            for net in nets:
                net.partial_fit(xt, residual)
            if epoch not in (4, 8, 16, 32, 64):
                continue
            correction = np.mean([net.predict(xv) for net in nets], axis=0)
            scores = metrics(valid[TARGET].to_numpy(), np.maximum(0, bv + 1000 * correction))
            for key, improves in (("mae", scores["mae"] < best["mae"]),
                                  ("r2", scores["r2"] > best["r2"])):
                if improves:
                    best[key] = scores[key]
                    winners[key] = (shape, epoch)
                    if key == select_by:
                        model.nets = copy.deepcopy(nets)
        print(f"행사 MLP {shape} 학습 완료", flush=True)
    for key, (shape, epoch) in winners.items():
        print(f"행사 검증 {key} 최적 | {shape} | epoch {epoch} | {best[key]:.5f}")
    print(f"저장할 후보는 행사 검증 {select_by} 기준 {winners[select_by]}")
    return model


def train(csv, output, select_by):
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
    base = fit_base(raw, tr, va)
    model = fit_events(base, raw[tr & event], raw[va & event], select_by)
    test = raw.loc[te]
    X = test.drop(columns=TARGET)
    expected = model.predict(X)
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
    has = test.has_event.eq(1).to_numpy()
    base_pred = base.predict(X)
    np.testing.assert_array_equal(base_pred[~has], pred[~has])
    actual = test[TARGET].to_numpy()
    for group, mask in (("전체", np.ones(len(test), dtype=bool)), ("행사", has), ("비행사", ~has)):
        if mask.any():
            for label, values in (("기본", base_pred), ("멀티", pred)):
                y, p = actual[mask], values[mask]
                r2 = r2_score(y, p) if len(y) > 1 and np.ptp(y) else float("nan")
                print(f"{group} {label} | {len(y):,}행 | MAE {mean_absolute_error(y,p):,.2f}명"
                      f" | RMSE {np.sqrt(mean_squared_error(y,p)):,.2f}명 | R² {r2:.5f}")


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", nargs="?", type=Path,
                        default=root / "data/training/master_subway_weather_event.csv")
    parser.add_argument("--output", type=Path, default=root / "models/model.pkl")
    parser.add_argument("--select-by", choices=("mae", "r2"), default="mae")
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        train(args.csv, args.output, args.select_by)
