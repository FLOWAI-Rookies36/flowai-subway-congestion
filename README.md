
# flowai-subway-congestion

공연·행사일 지하철역 혼잡도 예측 AI 멀티에이전트

> 팀 **FLOWAI** — 사람의 흐름(FLOW)을 AI로 읽는다
> SK쉴더스 루키즈 모듈프로젝트(1)

## 서비스 소개

공연이나 행사가 있는 날, 역과 날짜를 선택하면 시간대별 혼잡도와 추천 이용 시간을 확인할 수 있습니다. 예상 이용객 수는 해당 역과 시간대의 승차 인원과 하차 인원을 합한 값입니다. AI 챗봇에서도 주변 행사와 예상 혼잡도를 자연어로 물어볼 수 있습니다.

```text
사용자
   ├─→ [혼잡도 예측 화면]  역·날짜 선택
   │      ├─→ 행사·기상 정보 연동
   │      └─→ 공통 ML 모델로 혼잡도 예측
   │
   └─→ [AI 챗봇]  자연어 질문
          └─→ [총괄 에이전트]
                 ├─→ [행사 조회]  수집된 행사 정보 확인
                 ├─→ [행사 검색 에이전트]  웹 검색으로 정보 보완
                 └─→ [혼잡도 예측 도구]  공통 ML 모델 활용
   ↓
Streamlit 화면에 예측 결과·그래프·추천 시간·AI 답변 제공
```

## 주요 기능 및 기술 스택

| 기능                | 구현 내용                                                                                                                      | 주요 기술                        |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------ | -------------------------------- |
| 데이터 수집·전처리 | 지하철 승하차·기상·행사 데이터를 정리하고, 행사를 역·날짜·시간대에 연결합니다. 행사 조회에 캐싱 및 예외 처리를 적용합니다. | pandas, Requests, Beautiful Soup |
| 혼잡도 예측         | 시간대별 예상 이용객 수를 계산하고 평소 이용객 수와 비교해 혼잡 단계를 산정합니다.                                             | scikit-learn, NumPy              |
| AI 챗봇             | 질문에 따라 수집된 행사 조회, 웹 검색, 혼잡도 예측 도구를 호출해 답변합니다.                                                   | OpenAI API, OpenAI Agents SDK    |
| 화면·시각화        | 평소와 예측 이용객 수를 그래프로 비교하고, 추천 이용 시간과 주변 행사 정보를 표시합니다.                                       | Streamlit, Plotly, Pydeck        |

## 예측 및 에이전트 동작

- **예측 모델**은 기본 MLP로 이용객 수를 먼저 예측합니다. 해당 역·날짜·시간대에 구조화된 행사 피처가 있으면 행사 보정용 MLP 두 개가 예측한 보정값의 평균을 기본 예측에 더합니다.
- **혼잡 단계**는 평소 이용객 수 대비 예측값의 비율과 예상 이용객 수의 절대 기준을 함께 적용해 `여유`, `보통`, `약간 붐빔`, `붐빔`으로 나눕니다.
- **총괄 에이전트**는 질문에 따라 행사 조회, 행사 검색 에이전트, 혼잡도 예측 도구를 함수 호출로 실행합니다. 예측 도구는 Streamlit 예측 화면과 같은 모델을 사용합니다.
- **웹 검색 결과**는 행사 일정과 장소 등 답변에 필요한 정보를 보완합니다. 행사 보정에는 수집·전처리 과정에서 생성한 행사 종류, 규모, 시작·종료 시각 등의 피처가 필요합니다. 웹 검색에서만 확인된 행사에 해당 피처가 없으면 챗봇은 행사 영향을 반영한 예측을 제공할 수 없다고 안내합니다.

## 폴더 구조

| 폴더             | 내용                                              |
| ---------------- | ------------------------------------------------- |
| `data/`        | 지하철 승하차·기상·행사 데이터                  |
| `models/`      | 학습된 혼잡도 예측 모델과 평소 이용객 기준 데이터 |
| `part1_ml/`    | 데이터 수집·전처리, 모델 학습 및 예측            |
| `part2_agent/` | 총괄 에이전트, 행사 검색 에이전트 및 도구 정의    |
| `part3_ui/`    | Streamlit 화면, 그래프 및 지도                    |
| `docs/`        | 프로젝트 관련 문서                                |

## 환경 설정

Python 3.12 환경에서 저장소를 내려받고 라이브러리를 설치합니다.

```bash
git clone https://github.com/FLOWAI-Rookies36/flowai-subway-congestion.git
cd flowai-subway-congestion
python -m pip install -r requirements.txt cloudpickle pydeck
```

저장소 최상위에서 `.env.example`을 `.env`로 복사합니다. Windows PowerShell에서는 `Copy-Item .env.example .env`, macOS와 Linux에서는 `cp .env.example .env`를 실행합니다.

| 변수명             | 용도                                                     |
| ------------------ | -------------------------------------------------------- |
| `OPENAI_API_KEY` | AI 챗봇과 행사 검색 에이전트의 OpenAI API 인증           |
| `SEOUL_API_KEY`  | 서울 열린데이터광장 문화행사·체육시설 공연행사 API 인증 |

**실제 API 키가 포함된 `.env` 파일은 Git에 올리지 않습니다.**

## 실행하기

저장소 최상위에서 실행합니다.

```bash
streamlit run part3_ui/app.py
```

## 데이터 출처

### 학습용 데이터

- 지하철 승하차 인원 · 서울교통공사 역별 일별 시간대별 승하차인원 정보. [서울 열린데이터광장](https://data.seoul.go.kr/)
- 과거 기상 · 서울 종관기상관측(ASOS) 자료. [기상청 기상자료개방포털](https://data.kma.go.kr/data/grnd/selectAsosRltmList.do?pgmNo=36)
- 공휴일 · `holidays` 라이브러리의 대한민국(`KR`) 달력.
- 문화행사·공연 · [서울 열린데이터광장](https://data.seoul.go.kr/), [서울시설공단](https://www.sisul.or.kr/), [올림픽공원](https://www.ksponco.or.kr/)
- 대규모 행사·축제 · 서울빛초롱축제 등 행사 규모를 확인하는 데 사용한 공개 보도자료와 언론 보도.
- 프로야구 경기 일정·관중 수 · 소방안전 빅데이터 플랫폼의 [프로스포츠 구장 인근 신고접수 융합데이터](https://bigdata-119.kr/goods/goodsInfo?goods_mng_sn=564)

### 실서비스용 데이터

- 행사 일정 · 서울시 문화행사·체육시설 공연행사 정보는 서울 열린데이터광장 API로 조회하고, 서울시설공단·올림픽공원 일정은 각 웹사이트를 크롤링해 수집합니다. [서울 열린데이터광장](https://data.seoul.go.kr/), [서울시설공단](https://www.sisul.or.kr/), [올림픽공원](https://www.ksponco.or.kr/)
- 기상 예보 · [Open-Meteo Forecast API](https://open-meteo.com/en/docs)

### 노선도·지도

- 역명·좌표 · 서울시 역사마스터 정보. [서울 열린데이터광장](https://data.seoul.go.kr/)
- 홈 노선도 · IRTC1015, `Seoul_subway_linemap_ko.svg` (Public Domain). [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Seoul_subway_linemap_ko.svg)
- 지도 선로 · [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright) (ODbL)
- 지도 배경 · © CARTO, © OpenStreetMap contributors

## 팀원

| 파트                         | 이름                 |
| ---------------------------- | -------------------- |
| 조장                         | 이강원               |
| 부조장                       | 정승우               |
| Part 1 · 데이터 & ML        | 이진, 최윤정, 정승우 |
| Part 2 · AI 에이전트 & 검색 | 김민준, 이강원       |
| Part 3 · UI & 시각화·통합  | 이시현, 김동위       |
