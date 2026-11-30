# FlōAI 화면 (Part 3 · UI) — 처음 열었다면 이것부터 읽어 주세요

공연·행사일 지하철역 혼잡도 예측 서비스의 **Streamlit 화면**입니다.
화면은 이미 동작합니다. 지금 보이는 숫자·행사·챗봇 답변은 **화면 확인용 임시(더미) 값**이고,
각 파트가 아래 표의 **"내 파일"** 안쪽만 채우면 화면에 그대로 연결됩니다.

> 이 문서의 경로는 모두 `part3_ui/` 기준입니다. (예: `services/data.py` = `part3_ui/services/data.py`)

---

## 1. 실행

저장소 **최상위 폴더**에서 실행합니다.

```bash
pip install -r requirements.txt
copy .env.example .env        # Mac: cp .env.example .env  → .env 에 실제 키 입력 (키는 팀 단톡방)
streamlit run part3_ui/app.py
```

- `.env` 는 저장소 최상위에 둡니다 (화면이 거기서 읽음). **절대 커밋 금지**
- 화면 색·표시 설정은 최상위 `.streamlit/config.toml` (최상위에서 실행할 때 적용)
- 상단에 **`예시 데이터`** 배지가 보이면 아직 더미 값으로 표시 중이라는 뜻입니다.

## 2. 나는 어디를 고치면 되나? (파트별 안내)

화면 코드(`pages/`, `utils/ui.py` 등)는 **아래 함수만 호출**합니다.
**함수 이름 · 인자 · 반환 형식만 지키면 안쪽은 마음대로 바꿔도 화면은 수정할 필요가 없습니다.**
각 파일 맨 위 주석에 "▶ 할 일"이 자세히 적혀 있습니다.

| 담당 | 열 파일 | 바꿀 곳 | 화면 어디에 나오나 |
|---|---|---|---|
| **A1 데이터** | `services/data.py` | `get_stations`, `get_lines`, `get_stations_by_line`, `get_station_info`, `load_ridership` 의 `normal`, `get_weather` | 역 선택 목록, 날씨 카드, 그래프의 '평소' 막대 |
| **A2 데이터** | `services/data.py` 의 `get_events`, `get_today_event` + `EVENTS_READY` | 행사 표 반환, 연결되면 `EVENTS_READY = True` | 홈 '주변 행사 정보', 행사 안내 화면 전체 |
| **A3 ML** | `services/data.py` 의 `load_ridership` 의 `predicted`, `summarize` | 모델 예측값, 최적 시간 추천 | 그래프의 예측 막대, 추천 도착/귀가 시간, AI 안내 문구 |
| **B1·B2 에이전트** | `services/agent.py` 의 `chat()` | 실제 에이전트 호출로 교체 | 홈 'AI 챗봇' 패널 답변 |
| **C2 시각화** | `components/charts.py` 의 `congestion_bar()` | 그래프 디자인·내용 | 홈 '시간대별 혼잡도 예측', 챗봇 답변 아래 미니 그래프 |
| C1 UI·통합 | 그 외 화면 파일 전부, 최상위 `.env.example` | — | — |

**실제 코드가 팀 폴더(`part1_ml/`, `part2_agent/`)에 생기면?**
이 폴더의 더미 함수 **안쪽에서 그 코드를 불러오도록** 바꾸면 됩니다 (함수 모양은 그대로).

```python
# 예) services/data.py 의 load_ridership 안쪽
from part1_ml.predictor import predict_congestion   # 노션 약속: predict_congestion(station, date, hour, has_event, event_type)
```

---

## 3. 폴더 안내 (이 파일은 뭐 하는 곳?)

```
app.py                  시작 파일. 페이지 등록, 다른 파트 폴더(part1_ml 등) 불러오기 경로 설정 (홈 / 혼잡도 예측 / 행사 정보 / 설정 / 마이페이지)
pages/
  home.py               홈 = 메인 대시보드 (노선도, 역 정보, 날씨, 행사, 그래프, 추천 시간, AI 안내, 챗봇)
  prediction.py         혼잡도 예측 화면 (호선·역·날짜·시간대 → 예측 결과)
  events.py             행사 안내 화면 (분류 5개, 캘린더, 역·호선 필터, 목록/지도, TOP 5, 동시 개최)
  settings.py, mypage.py  설정, 마이페이지
services/               ★ 다른 파트가 채우는 곳 (지금은 임시 더미)
  data.py               A1·A2·A3 데이터 / 행사 / 예측·추천 함수
  agent.py              B1·B2 챗봇 답변 chat()
components/
  charts.py             C2 시간대별 혼잡도 그래프 (Plotly)
  linemap/              홈 지하철 노선도 (SVG, 완료)
  subway_map.py         실제 지도 위 노선 (Pydeck, 행사 지도 보기에서 사용, 완료)
  naver_map.py          네이버 지도 (현재 화면에서 사용 안 함, 키가 있을 때 쓸 수 있게 보관)
utils/
  ui.py                 상단 메뉴, 왼쪽 메뉴, 하단 혼잡 단계 범례
  chat_panel.py         챗봇 패널 화면 (답변은 services/agent.py 가 만듦)
  dialogs.py            설정 창, 이용약관, 개인정보 처리방침
  event_feed.py         행사 데이터 → 행사 안내 화면 연결 (A2 연동 방법 맨 위에 설명)
assets/                 디자인 (style.css 전체, events.css 행사 화면 전용)
data/                   화면이 쓰는 지하철 기본 데이터 (아래 표)
scripts/                data/ 파일을 다시 만드는 코드
static/                 네이버 지도 HTML (components/naver_map.py 용, 현재 미사용)
legacy/                 예전 화면 보관 (실행 안 됨, 참고용)
```

---

## 4. data/ 파일 (화면용 · 커밋됨)

| 파일 | 내용 | 만든 방법 |
|---|---|---|
| `stations.json` | 역사마스터 (역사 ID, 역명, 호선, 위경도) | 서울시 역사마스터 정보 변환 |
| `station_info.csv` | 역별 호선·환승 여부·소재지 | `scripts/build_station_info.py` |
| `subway_lines.csv`, `subway_network.csv` | 1~9호선 역 순서, 역 간 연결 | `scripts/build_subway_lines.py`, `build_subway_network.py` |
| `subway_routes.geojson` | 실제 선로 모양 (지도용) | `scripts/build_subway_geojson.py` |

원본 파일은 올리지 않았습니다 (위 결과 파일만 있으면 화면은 동작합니다). 다시 만들 때만 필요합니다.
- OSM 선로 원본(18MB): Overpass API 로 다시 받기
- 시군구 경계: `build_station_info.py` 가 없으면 자동으로 내려받음
- 서울시 역사마스터 정보 CSV, 전국 도시철도 역사정보 CSV: 서울 열린데이터광장 / 공공데이터포털에서 받기

각 스크립트의 입력·출력·실행 방법은 `scripts/*.py` 맨 위 설명에 있습니다.

**출처**
- 서울 열린데이터광장 (공공누리 1유형): 역사마스터 정보, 문화행사 정보
- 지도 선로: © OpenStreetMap contributors (ODbL)
- 홈 노선도: Seoul_subway_linemap_ko.svg · IRTC1015 · Wikimedia Commons (Public Domain)

---

## 5. 지켜 주세요

- 작업 전 **`git pull`**, 내 파트 파일만 수정 (다른 파트 파일은 담당자에게 요청)
- **`.env` 는 절대 커밋 금지** → 키 이름이 바뀌면 최상위 `.env.example` 만 수정
- 화면에 **임의의 숫자·행사를 직접 적지 않기** (값은 모두 함수에서 받아 표시)
- 새 패키지를 쓰면 최상위 `requirements.txt` 에 추가
- 오류를 해결하면 노션 '이슈·해결 기록'에 한 줄
