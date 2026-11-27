# flowai-subway-congestion

공연·행사일 지하철역 혼잡도 예측 AI 멀티에이전트

> 팀 **FLOWAI** — 사람의 흐름(FLOW)을 AI로 읽는다
> SK쉴더스 루키즈 모듈프로젝트(1)

## 서비스 소개

사용자가 "12월 6일 저녁 7시에 월드컵경기장역 붐빌까?"처럼 물으면,
AI가 **그날 행사 정보 + 예상 혼잡도 + 대처 방법**을 알려줍니다.

```
사용자 질문
   ↓
[총괄 에이전트]  질문을 분석해서 일을 나눠줌
   ├─→ [행사 검색 에이전트]   웹 검색으로 그날 행사 확인
   ├─→ [혼잡도 예측 에이전트] 팀이 학습한 ML 모델로 인원·혼잡도 예측
   └─→ [안내]                 추천 도착 시간, 대체 역 안내
   ↓
Streamlit 화면에 답변 + 그래프 표시
```

## 폴더 구조

| 폴더 | 담당 | 내용 |
|---|---|---|
| `data/` | Part 1 | CSV 데이터 (원본 다운로드 파일) |
| `models/` | Part 1 | 학습된 모델 파일 (`model.pkl`) |
| `part1_ml/` | Part 1 | `data_loader.py`, `event_api.py`, `predictor.py` |
| `part2_agent/` | Part 2 | `agent_core.py`, `tools_schema.py`, `search_agent.py` |
| `part3_ui/` | Part 3 | `app.py`, `visualizer.py` |
| `docs/` | 전체 | 툴 정의서, 사용자 가이드, 에이전트 흐름도 |

## 처음 설정하기 (팀원 모두 한 번씩)

```bash
# 1. 내 컴퓨터로 내려받기
git clone https://github.com/FLOWAI-Rookies36/flowai-subway-congestion.git
cd flowai-subway-congestion

# 2. 필요한 라이브러리 설치
pip install -r requirements.txt

# 3. .env.example 파일을 복사해서 .env 파일 만들기
#    (Windows) copy .env.example .env
#    (Mac)     cp .env.example .env
#    → .env 파일을 열어 실제 API 키를 붙여 넣기 (키는 팀 단톡방 참고)
```

## 실행하기

```bash
streamlit run part3_ui/app.py
```

## 팀 규칙

1. **작업 시작 전에 항상 `git pull`** — 안 하면 충돌이 나요.
2. **내 파트 파일만 수정** — 다른 파트 파일은 담당자에게 요청하기.
3. **`.env`는 절대 올리지 않기** — `git add` 전에 `git status`로 `.env`가 없는지 확인.
4. **커밋 메시지에 담당 코드 붙이기** — 예: `B2: 검색 에이전트 예외 처리 추가`
5. **오류를 해결하면 노션 '이슈·해결 기록'에 한 줄 남기기**

## 파트 간 약속: 예측 함수 모양

Part 2, 3은 Part 1의 진짜 모델이 나오기 전까지 `part1_ml/predictor.py`의
**가짜(더미) 함수**로 개발합니다. 진짜 모델이 나오면 함수 안쪽만 바뀌고 모양은 그대로입니다.

```python
predict_congestion(station, date, hour, has_event, event_type)
# 입력: 역 이름, 날짜("2026-12-06"), 시간(0~23), 행사 여부(True/False), 행사 종류
# 출력: {"station":..., "date":..., "hour":..., "expected_people": 숫자,
#        "level": "여유/보통/약간 붐빔/붐빔", "is_dummy": True/False}
```

## 데이터 출처

- 서울 열린데이터광장: 서울교통공사 역별 일별 시간대별 승하차인원 정보 (공공누리 1유형)
- 서울 열린데이터광장: 서울시 지하철호선별 역별 승하차 인원 정보 (공공누리 1유형)
- 서울 열린데이터광장: 서울시 문화행사 정보 (공공누리 1유형)
- 행사 일정: KBO·K리그 공식 일정, 언론 보도 (팀 직접 정리)

## 팀원

| 파트 | 이름 |
|---|---|
| 조장 | 이강원 |
| 부조장 | 정승우 |
| Part 1 · 데이터 & ML | 이진, 최윤정, 정승우 |
| Part 2 · AI 에이전트 & 검색 | 김민준, 이강원 |
| Part 3 · UI & 시각화·통합 | 이시현, 김동위 |
