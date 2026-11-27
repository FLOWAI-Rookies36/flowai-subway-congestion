# search_agent.py
# B2 담당: 행사 검색 에이전트 (Web Search 연동 + 시스템 프롬프트 + 예외 응답)
# 설치: pip install openai-agents python-dotenv pydantic

import os
from dotenv import load_dotenv
from pydantic import BaseModel
from agents import Agent, Runner, WebSearchTool

load_dotenv()  # .env 파일에서 OPENAI_API_KEY 읽기

if os.getenv("OPENAI_API_KEY") is None:
    raise RuntimeError(".env 파일에 OPENAI_API_KEY가 없어요.")


# 1. 검색 결과를 담을 '정해진 모양' (Part 1 예측 함수에 넘기기 쉽게)
class EventInfo(BaseModel):
    has_event: bool          # 행사가 있는지 (True / False)
    event_name: str          # 행사 이름 (없으면 빈 문자열)
    event_type: str          # 콘서트 / 스포츠 / 축제 / 기타 / 없음
    venue: str               # 행사 장소
    nearest_station: str     # 가장 가까운 지하철역
    start_time: str          # 시작 시각 (예: "19:00", 모르면 "모름")
    end_time: str            # 종료 예상 시각 (모르면 "모름")
    scale: str               # 대 / 중 / 소 / 모름
    source: str              # 정보 출처 (사이트 이름 또는 주소)
    note: str                # 사용자에게 전할 참고 사항


# 2. 시스템 프롬프트 (검색 에이전트의 행동 규칙)
SEARCH_INSTRUCTIONS = """
너는 서울 지하철역 주변 행사(공연, 스포츠 경기, 축제)를 찾는 검색 담당 에이전트다.

[해야 할 일]
1. 사용자가 말한 날짜와 장소(또는 역) 주변에서 열리는 행사를 웹 검색으로 찾는다.
2. 행사 이름, 장소, 시작·종료 시각, 규모, 출처를 정해진 형식으로 정리한다.

[규칙]
- 검색 결과에 없는 내용은 지어내지 말고 "모름"이라고 쓴다.
- 행사가 여러 개면 가장 사람이 많이 모일 행사 하나를 고르고, 나머지는 note에 적는다.
- 행사를 찾지 못하면 has_event를 false로 하고 note에 "검색된 행사 없음"이라고 쓴다.
- 날짜가 애매하면("이번 주말" 등) 오늘 날짜를 기준으로 계산하고, 계산한 날짜를 note에 적는다.
- 규모는 관객 수 기준으로 정한다: 1만 명 이상 '대', 3천~1만 명 '중', 그 미만 '소'.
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


# 5. 혼자 테스트해 보기
if __name__ == "__main__":
    test_questions = [
        "2026년 12월 6일 서울월드컵경기장 근처에 행사 있어?",
        "이번 주말 올림픽공원 KSPO DOME 공연 알려줘",
        "2026년 12월 10일 광화문역 근처 행사",
    ]
    count = 0
    for q in test_questions:
        count = count + 1
        print("=" * 50)
        print(str(count) + "번 질문:", q)
        info = search_event(q)
        print(info)
