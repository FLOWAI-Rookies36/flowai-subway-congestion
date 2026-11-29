# search_agent.py
# B2 담당: 행사 검색 에이전트 (Web Search 연동 + 시스템 프롬프트 + 예외 응답)
# 설치: pip install openai-agents python-dotenv pydantic

import os
from datetime import date
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel
from agents import Agent, Runner, WebSearchTool

from .station_utils import supported_stations, normalize_station

load_dotenv()  # .env 파일에서 OPENAI_API_KEY 읽기

if os.getenv("OPENAI_API_KEY") is None:
    raise RuntimeError(".env 파일에 OPENAI_API_KEY가 없어요.")

TODAY = date.today().strftime("%Y-%m-%d")

# 혼잡도 예측 지원 역 목록
station_list = ", ".join(sorted(supported_stations))


# 1. 검색 결과를 담을 '정해진 모양'
# event_type, scale 값은 Part 1 학습 데이터와 같은 이름을 쓴다.
class EventInfo(BaseModel):
    status: Literal["success", "out_of_scope", "failed", "irrelevant", "unknown"]
    has_event: bool
    event_name: str
    event_type: Literal["콘서트", "스포츠", "축제", "기타", "없음"]
    venue: str
    nearest_station: str
    start_time: str
    end_time: str
    scale: Literal["초대형", "대형", "중형", "소형", "미확인"]
    source: str
    note: str


# 2. 시스템 프롬프트 (검색 에이전트의 행동 규칙)
SEARCH_INSTRUCTIONS = f"""
너는 지하철역 주변 행사(공연, 스포츠 경기, 축제)를 찾는 검색 담당 에이전트다.
오늘 날짜는 {TODAY}이다.

[해야 할 일]
1. 사용자가 말한 날짜와 장소(또는 역) 주변에서 열리는 행사를 웹 검색으로 찾는다.
2. 행사 이름, 장소, 시작·종료 시각, 규모, 출처를 정해진 형식으로 정리한다.

[서비스 범위]
- 서울특별시 전체 지하철역 주변의 행사 검색을 지원한다.
- 서울특별시 외부라도 아래 지원 역 목록에 포함된 역 주변은 행사 검색을 지원한다.
- 두 조건에 모두 해당하지 않으면 서비스 범위 밖으로 판단한다.
- 서비스 범위 밖이면 status는 "out_of_scope",
  has_event는 false로 하고 note에 "서비스 범위 밖 지역"이라고 쓴다.

[혼잡도 예측 지원 역 목록]
{station_list}

[검색 상태 규칙]
- 행사 여부를 정상적으로 확인했으면 status는 "success"로 한다.
- 서비스 범위 밖이면 "out_of_scope"로 한다.
- 검색에 실패했으면 "failed"로 한다.
- 행사와 관련 없는 질문이면 "irrelevant"로 한다.
- 검색했지만 행사 여부를 확인할 수 없으면 "unknown"으로 한다.
- status가 "success"가 아닌 경우 has_event가 false이더라도
  실제 행사가 없다는 의미는 아니다.

[규칙]
- 검색 결과에 없는 내용은 지어내지 말고 "모름"이라고 쓴다.
- 정보가 없는 일반 문자열 칸은 빈칸으로 두지 말고 "모름"으로 쓴다.
- event_type을 확인할 수 없으면 "기타"를 사용하고 note에 미확인임을 적는다.
- 행사가 없거나 확인되지 않은 경우 event_type은 "없음"으로 쓴다.
- 행사가 없는 것이 확인되면 event_name은 "없음"으로 쓴다.
- 행사 여부를 확인할 수 없으면 event_name은 "모름"으로 쓴다.
- "이번 주말", "내일" 같은 표현은 오늘 날짜를 기준으로 계산하고, 계산한 날짜를 note에 적는다.
- 규모(scale)는 행사장 수용 인원 또는 관객 수 기준으로 정한다.
  2만 명 초과 '초대형', 5천 명 이상 2만 명 이하 '대형',
  1천 명 초과 5천 명 미만 '중형', 1천 명 이하 '소형',
  알 수 없으면 '미확인'.
- has_event는 공식 공연, 스포츠 경기, 축제가 열리면 true로 한다.
  규모가 '소형'이어도 공식 행사면 true다.
  동호회 경기, 소모임, 개인 모임, 대관 연습처럼 일반 관객이 모이지 않는 일정은
  has_event를 false로 하고 note에만 적는다.
- 행사가 여러 개면 가장 사람이 많이 모일 행사 하나를 고르고, 나머지는 note에 적는다.
- start_time, end_time은 "19:00"처럼 시각만 쓴다. 날짜는 note에 적는다.
- nearest_station은 행사장에서 가장 가까운 지하철역 이름을 쓴다.
- 역 이름은 일반적으로 '역' 접미사를 제외하되 서울역은 '서울역'으로 작성한다.
- 아래 장소는 대응표의 역을 쓴다.
  서울월드컵경기장 → 월드컵경기장
  KSPO DOME, 올림픽홀, 올림픽공원 공연장 → 올림픽공원
  잠실야구장, 잠실종합운동장 → 종합운동장
  장충체육관 → 동대입구
  고척스카이돔 → 구일
  여의도한강공원 → 여의나루
  홍대 일대 → 홍대입구
  광화문광장 → 광화문
- 행사와 관계없는 질문은 status를 "irrelevant",
  has_event를 false로 하고 note에 "행사 검색과 관련 없는 질문"이라고 쓴다.
- 출처는 공식 사이트나 언론 기사를 우선한다.
"""

search_agent = Agent(
    name="행사 검색 에이전트",
    instructions=SEARCH_INSTRUCTIONS,
    tools=[WebSearchTool()],
    output_type=EventInfo,
    # model="gpt-4.1-mini",
)


# 3. 다른 파트에서 부를 함수 (예외 처리 포함)
def search_event(question):
    """질문을 받아 행사 정보를 돌려준다."""
    try:
        result = Runner.run_sync(search_agent, question)

        info = result.final_output

        # 검색 결과의 역명 정규화
        if info.nearest_station != "모름":
            info.nearest_station = normalize_station(
                info.nearest_station
            )

        return info

    except Exception as error:
        print("검색 중 오류:", error)

        return EventInfo(
            status="failed",
            has_event=False,
            event_name="모름",
            event_type="없음",
            venue="모름",
            nearest_station="모름",
            start_time="모름",
            end_time="모름",
            scale="미확인",
            source="모름",
            note="행사 검색에 실패했어요. 잠시 후 다시 시도해 주세요.",
        )


# 4. 총괄 에이전트가 이 에이전트를 도구처럼 부를 때 쓰는 모양
search_agent_tool = search_agent.as_tool(
    tool_name="search_event",
    tool_description="날짜와 장소를 받아 지하철역 주변 행사 정보를 웹에서 검색한다.",
)


# 5. 혼자 테스트해 보기 (예외 상황 포함)
if __name__ == "__main__":
    test_questions = [
        "2026년 12월 6일 서울월드컵경기장 근처에 행사 있어?",
        "이번 주말 올림픽공원 KSPO DOME 공연 알려줘",
        "2026년 12월 8일 화요일 오전 광화문 행사",
        "이번 주 토요일 강남역 근처 행사 있어?",
        "12월 고척스카이돔 공연 있어?",
        "인천 문학경기장 경기 있어?",
        "점심 뭐 먹지?",
        "내일 철산역 주변에 행사 있어?",
        "내일 모란역 주변에 행사 있어?",
        "내일 서울역 주변에 행사 있어?",
        "내일 수원역 주변에 행사 있어?",
    ]

    count = 0

    for q in test_questions:
        count = count + 1
        print("=" * 50)
        print(str(count) + "번 질문:", q)
        info = search_event(q)
        print(info)
