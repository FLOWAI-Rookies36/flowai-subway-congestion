# search_agent.py
# B2 담당: 행사 검색 에이전트 (Web Search 연동 + 시스템 프롬프트 + 예외 응답)
# 설치: pip install openai-agents python-dotenv pydantic

import os
from datetime import date
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel
from agents import Agent, Runner, WebSearchTool

load_dotenv()  # .env 파일에서 OPENAI_API_KEY 읽기

if os.getenv("OPENAI_API_KEY") is None:
    raise RuntimeError(".env 파일에 OPENAI_API_KEY가 없어요.")

TODAY = date.today().strftime("%Y-%m-%d")


# 1. 검색 결과를 담을 '정해진 모양' (정해진 값만 고르도록 제한)
class EventInfo(BaseModel):
    has_event: bool                                          # 규모 '중' 이상 행사가 있는지
    event_name: str                                          # 행사 이름 (없으면 빈 문자열)
    event_type: Literal["콘서트", "스포츠", "축제", "기타", "없음"]
    venue: str                                               # 행사 장소
    nearest_station: str                                     # 대응표의 역 이름
    start_time: str                                          # "19:00" 형식, 모르면 "모름"
    end_time: str                                            # "21:30" 형식, 모르면 "모름"
    scale: Literal["대", "중", "소", "모름"]
    source: str                                              # 정보 출처
    note: str                                                # 참고 사항 (날짜, 다른 행사 등)


# 2. 시스템 프롬프트 (검색 에이전트의 행동 규칙)
SEARCH_INSTRUCTIONS = f"""
너는 서울 지하철역 주변 행사(공연, 스포츠 경기, 축제)를 찾는 검색 담당 에이전트다.
오늘 날짜는 {TODAY}이다.

[해야 할 일]
1. 사용자가 말한 날짜와 장소(또는 역) 주변에서 열리는 행사를 웹 검색으로 찾는다.
2. 행사 이름, 장소, 시작·종료 시각, 규모, 출처를 정해진 형식으로 정리한다.

[규칙]
- 검색 결과에 없는 내용은 지어내지 말고 "모름"이라고 쓴다.
- "이번 주말", "내일" 같은 표현은 오늘 날짜를 기준으로 계산하고, 계산한 날짜를 note에 적는다.
- 규모는 관객 수 기준: 1만 명 이상 '대', 3천~1만 명 '중', 그 미만 '소'.
- has_event는 규모가 '대' 또는 '중'인 행사일 때만 true로 한다.
  동호회 경기, 소모임, 소형 공연처럼 규모가 '소'인 행사는 has_event를 false로 하고 note에만 적는다.
- 행사가 여러 개면 가장 사람이 많이 모일 행사 하나를 고르고, 나머지는 note에 적는다.
- start_time, end_time은 "19:00"처럼 시각만 쓴다. 날짜는 note에 적는다.
- nearest_station은 아래 대응표의 역 이름 중 하나로 쓴다.
  서울월드컵경기장 → 월드컵경기장
  KSPO DOME, 올림픽공원 공연장 → 올림픽공원
  여의도한강공원 → 여의나루
  홍대 일대 → 홍대입구
  광화문광장 → 광화문
  잠실야구장, 잠실종합운동장 → 종합운동장
- 위 대응표 밖의 지역 질문은 has_event를 false로 하고 note에 "서비스 범위 밖 지역"이라고 쓴다.
- 행사와 관계없는 질문은 has_event를 false로 하고 note에 "행사 검색과 관련 없는 질문"이라고 쓴다.
- 출처는 공식 사이트나 언론 기사를 우선한다.
"""

search_agent = Agent(
    name="행사 검색 에이전트",
    instructions=SEARCH_INSTRUCTIONS,
    tools=[WebSearchTool()],
    output_type=EventInfo,
    # model="gpt-4.1-mini",  # 수업에서 쓰는 모델 이름으로 바꿔도 돼요
)


# 3. 다른 파트에서 부를 함수 (예외 처리 포함)
def search_event(question):
    """질문을 받아 행사 정보를 돌려준다. 오류가 나도 프로그램이 멈추지 않게 한다."""
    try:
        result = Runner.run_sync(search_agent, question)
        return result.final_output
    except Exception as error:
        print("검색 중 오류:", error)
        return EventInfo(
            has_event=False, event_name="", event_type="없음", venue="",
            nearest_station="", start_time="모름", end_time="모름",
            scale="모름", source="",
            note="행사 검색에 실패했어요. 잠시 후 다시 시도해 주세요.",
        )


# 4. 총괄 에이전트가 이 에이전트를 '도구'처럼 부를 때 쓰는 모양 (멀티에이전트용)
search_agent_tool = search_agent.as_tool(
    tool_name="search_event",
    tool_description="날짜와 장소를 받아 지하철역 주변 행사 정보를 웹에서 검색한다.",
)


# 5. 혼자 테스트해 보기 (예외 상황 포함)
if __name__ == "__main__":
    test_questions = [
        "2026년 12월 6일 서울월드컵경기장 근처에 행사 있어?",   # 소규모 행사 처리 확인
        "이번 주말 올림픽공원 KSPO DOME 공연 알려줘",           # 애매한 날짜 + 역 대응
        "2026년 12월 8일 화요일 오전 광화문 행사",               # 행사 없음
        "부산 사직구장 경기 있어?",                              # 범위 밖 지역
        "점심 뭐 먹지?",                                         # 관계없는 질문
    ]
    count = 0
    for q in test_questions:
        count = count + 1
        print("=" * 50)
        print(str(count) + "번 질문:", q)
        info = search_event(q)
        print(info)
