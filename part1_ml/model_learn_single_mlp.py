"""최종 CSV의 입력 열 전체로 단일 Keras MLP 회귀 모델을 학습하고 .pckl로 저장한다.
실행: python train_pbl5_mlp.py "master_subway_weather_event(1).csv"
재현 환경: Python 3.12, tensorflow-cpu==2.20.0, scikit-learn==1.8.0,
keras==3.15.1, pandas==2.2.3, numpy==2.3.5, scipy==1.17.0, joblib==1.5.3.
입력은 expected_people을 제외한 원본 32열. 결과 파일에는 전처리기와 선택된
한 네트워크의 구조·가중치가 포함된다. pickle.load 후 model.predict(DataFrame).
"""
import argparse
import json
import pickle
from pathlib import Path
import numpy as np
import pandas as pd
import tensorflow as tf
from tensorflow import keras
from tensorflow.keras import layers
import cloudpickle
from scipy import sparse
from sklearn.feature_extraction import DictVectorizer
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

TARGET = "expected_people"
CATEGORIES = ["station", "event_type", "event_scale", "scale_method"]
LISTS = ["event_ids", "event_names", "venue_names"]
TIMES = ["event_start_times", "event_end_times"]
SPECIAL = {"date", *CATEGORIES, *LISTS, *TIMES}


def build_model(input_dim):
    """인원수를 회귀하는 단일 MLP."""
    model = keras.Sequential(
        [
            keras.Input(shape=(input_dim,), sparse=True),
            layers.Dense(64, activation="relu"),
            layers.Dropout(0.20),
            layers.Dense(1, activation="linear"),
        ],
        name="subway_people_mlp",
    )
    model.compile(
        optimizer=keras.optimizers.Adam(learning_rate=0.001),
        loss="mse",
        metrics=["mae"],
    )
    return model


def categories(frame):
    values = frame[CATEGORIES].fillna("미확인").astype(str).copy()
    # 같은 8시라도 역마다 이용 규모가 달라 역×시간대도 함께 제공한다.
    hour = frame["hour"].astype(str)
    values["hour_category"] = hour
    values["station_hour"] = values.station + "|" + hour
    values["weekday_category"] = frame.day_of_week.astype(str)
    return values


def calendar(frame):
    date = pd.to_datetime(frame.date)
    angle = 2 * np.pi * (date.dt.dayofyear - 1) / 365.25
    return np.column_stack([np.sin(angle), np.cos(angle), date.dt.day / 31])


def event_details(frame):
    # 대부분의 행은 빈 목록이다. 실제 목록이 있는 행만 JSON을 파싱한다.
    present = np.zeros(len(frame), dtype=bool)
    for col in LISTS + TIMES:
        present |= ~frame[col].fillna("[]").isin(["[]", ""]).to_numpy()
    positions = np.flatnonzero(present)
    records = []
    timing = np.zeros((len(frame), 8), dtype=np.float32)
    for pos, row in zip(positions, frame.iloc[positions].itertuples(index=False)):
        tokens = {}
        for col in LISTS:
            for item in json.loads(getattr(row, col) or "[]"):
                tokens[f"{col}={item}"] = 1
        records.append(tokens)
        # 0은 수송일의 24시 이후, 5는 06시 이전 구간을 나타내는 대표 코드다.
        midpoint = pd.Timestamp(row.date) + pd.Timedelta(hours=(24 if row.hour == 0 else row.hour) + 0.5)
        for j, col in enumerate(TIMES):
            times = [pd.Timestamp(t) for t in json.loads(getattr(row, col) or "[]") if t]
            if times:
                diffs = [(midpoint - t).total_seconds() / 3600 for t in times]
                nearest = times[int(np.argmin(np.abs(diffs)))]
                timing[pos, 4*j:4*j+4] = [1, np.clip(min(diffs), -48, 48) / 48,
                                         np.clip(max(diffs), -48, 48) / 48,
                                         (nearest.hour + nearest.minute / 60) / 24]
    return positions, records, timing


def sparse_batch(matrix):
    coo = matrix.tocoo()
    indices = np.column_stack([coo.row, coo.col]).astype(np.int64)
    return tf.sparse.reorder(tf.SparseTensor(indices, coo.data, coo.shape))


class SubwayMLP:
    def fit_preprocessing(self, frame):
        self.columns = frame.columns.tolist()
        self.numeric = [c for c in self.columns if c not in SPECIAL]
        self.imputer = SimpleImputer(strategy="median", add_indicator=True)
        numbers = self.imputer.fit_transform(frame[self.numeric])
        self.scaler = StandardScaler().fit(numbers)
        self.encoder = OneHotEncoder(handle_unknown="ignore", dtype=np.float32)
        self.encoder.fit(categories(frame))
        self.words = DictVectorizer(dtype=np.float32)
        _, records, _ = event_details(frame)
        self.words.fit(records or [{}])

    def transform(self, frame):
        frame = frame[self.columns]
        numbers = self.scaler.transform(self.imputer.transform(frame[self.numeric]))
        pos, records, timing = event_details(frame)
        if records:
            active = self.words.transform(records).tocoo()
            words = sparse.csr_matrix((active.data, (pos[active.row], active.col)),
                                      shape=(len(frame), len(self.words.vocabulary_)))
        else:
            words = sparse.csr_matrix((len(frame), len(self.words.vocabulary_)))
        numeric = np.column_stack([numbers, calendar(frame), timing]).astype(np.float32)
        return sparse.hstack([sparse.csr_matrix(numeric), self.encoder.transform(categories(frame)), words],
                             format="csr", dtype=np.float32)

    def predict(self, frame):
        if not hasattr(self, "_net"):
            input_dim, hidden_units = self.weights[0].shape

            self._net = keras.Sequential([
                keras.Input(shape=(input_dim,), sparse=True),
                keras.layers.Dense(hidden_units, activation="relu"),
                keras.layers.Dropout(0.2),
                keras.layers.Dense(1, activation="linear"),
            ])
            self._net.set_weights(self.weights)
        matrix = self.transform(frame)
        parts = []
        for i in range(0, len(frame), 4096):
            x = sparse_batch(matrix[i:i+4096])
            parts.append(self._net(x, training=False).numpy().ravel())
        return np.maximum(0, np.concatenate(parts) * self.target_sd + self.target_mean)


def load_model(path):
    """저장된 .pckl 상태 딕셔너리를 예측 가능한 모델 객체로 복원한다."""
    with Path(path).open("rb") as file:
        state = cloudpickle.load(file)
    model = SubwayMLP()
    model.__dict__.update(state)
    return model


def batches(matrix, y, shuffle):
    """원본의 희소 특성을 유지한 채 미니배치로 전달한다."""
    size = 4096
    def generate():
        order = np.arange(len(y))
        if shuffle:
            rng.shuffle(order)
        for start in range(0, len(y), size):
            idx = order[start:start+size]
            yield sparse_batch(matrix[idx]), y[idx, None]
    rng = np.random.default_rng(42)
    signature = (tf.SparseTensorSpec((None,matrix.shape[1]),tf.float32), tf.TensorSpec((None,1),tf.float32))
    ds = tf.data.Dataset.from_generator(generate, output_signature=signature)
    ds = ds.apply(tf.data.experimental.assert_cardinality((len(y)+size-1)//size))
    options = tf.data.Options()
    options.threading.private_threadpool_size = 1
    return ds.with_options(options).prefetch(1)


def train(csv, output, epochs):
    df = pd.read_csv(csv, low_memory=False)
    if TARGET not in df.columns:
        raise ValueError(f"CSV에 정답 열 {TARGET!r}이 없습니다.")

    X = df.drop(columns=TARGET)
    y = df[TARGET].to_numpy(dtype=np.float32)

    # 날짜순 60/20/20. 테스트 날짜는 전처리와 학습에 사용하지 않는다.
    dates = np.sort(X["date"].astype(str).unique())
    validation_start = dates[int(len(dates) * 0.60)]
    test_start = dates[int(len(dates) * 0.80)]

    train_mask = (X["date"].astype(str) < validation_start).to_numpy()
    validation_mask = (
        (X["date"].astype(str) >= validation_start)
        & (X["date"].astype(str) < test_start)
    ).to_numpy()
    test_mask = (X["date"].astype(str) >= test_start).to_numpy()

    X_train, y_train = X.loc[train_mask], y[train_mask]
    X_validation, y_validation = X.loc[validation_mask], y[validation_mask]
    X_test, y_test = X.loc[test_mask], y[test_mask]

    print("정답 열:", TARGET)
    print("입력 열 수:", X.shape[1])
    print("훈련/검증/테스트 행:", len(X_train), len(X_validation), len(X_test))
    print("검증 시작 날짜:", validation_start)
    print("테스트 시작 날짜:", test_start)

    # 범주 인코더와 스케일러는 훈련 구간에만 fit한다.
    saved = SubwayMLP()
    saved.fit_preprocessing(X_train)
    train_matrix = saved.transform(X_train)
    validation_matrix = saved.transform(X_validation)
    test_matrix = saved.transform(X_test)

    # 표준화된 정답으로 학습하고 예측 결과는 다시 인원 단위로 환산한다.
    saved.target_mean = float(y_train.mean())
    saved.target_sd = float(y_train.std())
    if saved.target_sd == 0:
        raise ValueError("훈련 구간 expected_people 값의 표준편차가 0입니다.")

    y_train_scaled = ((y_train - saved.target_mean) / saved.target_sd).astype(np.float32)
    y_validation_scaled = (
        (y_validation - saved.target_mean) / saved.target_sd
    ).astype(np.float32)

    keras.utils.set_random_seed(42)
    network = build_model(train_matrix.shape[1])
    network.summary()

    early_stopping = keras.callbacks.EarlyStopping(
        monitor="val_mae",
        patience=3,
        restore_best_weights=True,
    )
    network.fit(
        batches(train_matrix, y_train_scaled, shuffle=True),
        validation_data=batches(validation_matrix, y_validation_scaled, shuffle=False),
        epochs=epochs,
        callbacks=[early_stopping],
        shuffle=False,
        verbose=1,
    )

    # 보관 객체에 전처리와 네트워크 가중치를 함께 넣는다.
    saved.architecture = network.to_json()
    saved.weights = network.get_weights()
    saved.selected_structure = (64,)
    # 테스트 점수는 학습·구조 선택에 사용하지 않은 마지막 날짜 구간에서 계산한다.
    y_pred = saved.predict(X_test)
    print("\n=== 최종 테스트 평가 ===")
    print(f"MAE:  {mean_absolute_error(y_test, y_pred):,.2f}명")
    print(f"RMSE: {np.sqrt(mean_squared_error(y_test, y_pred)):,.2f}명")
    print(f"R²:   {r2_score(y_test, y_pred):.5f}")

    # event_mask = X_test["has_event"].eq(1).to_numpy()
    # if event_mask.any():
    #     print("\n=== 행사 행 테스트 평가 ===")
    #     print(f"행 수: {event_mask.sum():,}")
    #     print(f"MAE:  {mean_absolute_error(y_test[event_mask], y_pred[event_mask]):,.2f}명")
    #     print(f"RMSE: {np.sqrt(mean_squared_error(y_test[event_mask], y_pred[event_mask])):,.2f}명")
    #     print(f"R²:   {r2_score(y_test[event_mask], y_pred[event_mask]):.5f}")

    # predict()에서 만들어진 Keras 네트워크 객체는 직렬화하지 않는다.
    # 구조(JSON)와 가중치만 저장하고, 불러온 뒤 predict()에서 네트워크를 재구성한다.
    saved.__dict__.pop("_net", None)
    # 커스텀 객체 자체 대신 전처리기와 Keras 구조·가중치만 딕셔너리로 저장한다.
    # Keras 모델 인스턴스나 keras lazy-loader 전역 참조는 저장하지 않는다.
    payload = {
        key: value
        for key, value in saved.__dict__.items()
        if key != "_net"
    }

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as file:
        cloudpickle.dump(payload, file, protocol=5)

    # 저장 파일을 다시 읽고 예측값이 같은지 확인한다.
    restored = load_model(output)

    np.testing.assert_allclose(
        saved.predict(X_test.iloc[:16]),
        restored.predict(X_test.iloc[:16]),
        rtol=1e-5,
        atol=1e-3,
    )
    print(f"\n모델 저장 및 재불러오기 확인 완료: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="단일 Keras MLP로 시간대별 지하철 인원을 예측합니다."
    )
    parser.add_argument(
        "csv",
        nargs="?",
        default="data/training/master_subway_weather_event.csv",
        help="학습 CSV 경로",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("models/subway_mlp.pckl"),
        help="저장할 모델 경로",
    )
    parser.add_argument("--epochs", type=int, default=12)
    args = parser.parse_args()

    if args.epochs < 1:
        parser.error("--epochs는 1 이상이어야 합니다.")

    tf.config.threading.set_intra_op_parallelism_threads(3)
    tf.config.threading.set_inter_op_parallelism_threads(1)
    train(args.csv, args.output, args.epochs)
