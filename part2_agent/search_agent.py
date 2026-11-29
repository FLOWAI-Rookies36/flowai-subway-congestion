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


# 1. 검색 결과를 담을 '정해진 모양'
#    event_type, scale 값은 Part 1 학습 데이터(event_feature_generation.py)와 같은 이름을 쓴다.
class EventInfo(BaseModel):
    has_event: bool                                               # 공식 행사가 있는지
    event_name: str                                               # 행사 이름 (없으면 "없음")
    event_type: Literal["콘서트", "스포츠", "축제", "기타", "없음"]
    venue: str                                                    # 행사 장소 (모르면 "모름")
    nearest_station: str                                          # 가장 가까운 서울 지하철역 ('역' 없이)
    start_time: str                                               # "19:00" 형식, 모르면 "모름"
    end_time: str                                                 # "21:30" 형식, 모르면 "모름"
    scale: Literal["초대형", "대형", "중형", "소형", "미확인"]
    source: str                                                   # 정보 출처 (모르면 "모름")
    note: str                                                     # 참고 사항 (날짜, 다른 행사 등)


# 2. 시스템 프롬프트 (검색 에이전트의 행동 규칙)
SEARCH_INSTRUCTIONS = f"""
너는 서울 지하철역 주변 행사(공연, 스포츠 경기, 축제)를 찾는 검색 담당 에이전트다.
오늘 날짜는 {TODAY}이다.

[해야 할 일]
1. 사용자가 말한 날짜와 장소(또는 역) 주변에서 열리는 행사를 웹 검색으로 찾는다.
2. 행사 이름, 장소, 시작·종료 시각, 규모, 출처를 정해진 형식으로 정리한다.

[규칙]
- 검색 결과에 없는 내용은 지어내지 말고 "모름"이라고 쓴다.
- 정보가 없는 칸은 빈칸으로 두지 말고 모두 "모름"으로 쓴다. 행사가 없으면 event_name은 "없음"으로 쓴다.
- "이번 주말", "내일" 같은 표현은 오늘 날짜를 기준으로 계산하고, 계산한 날짜를 note에 적는다.
- 규모(scale)는 행사장 수용 인원 또는 관객 수 기준으로 정한다.
  2만 명 초과 '초대형', 5천~2만 명 '대형', 1천~5천 명 '중형', 1천 명 이하 '소형', 알 수 없으면 '미확인'.
- has_event는 공식 공연, 스포츠 경기, 축제가 열리면 true로 한다. 규모가 '소형'이어도 공식 행사면 true다.
  동호회 경기, 소모임, 개인 모임, 대관 연습처럼 일반 관객이 모이지 않는 일정은 has_event를 false로 하고 note에만 적는다.
- 행사가 여러 개면 가장 사람이 많이 모일 행사 하나를 고르고, 나머지는 note에 적는다.
- start_time, end_time은 "19:00"처럼 시각만 쓴다. 날짜는 note에 적는다.
- nearest_station은 행사장에서 가장 가까운 서울 지하철역 이름을 '역' 없이 쓴다.
  아래 장소는 대응표의 역을 쓴다.
  서울월드컵경기장 → 월드컵경기장
  KSPO DOME, 올림픽홀, 올림픽공원 공연장 → 올림픽공원
  잠실야구장, 잠실종합운동장 → 종합운동장
  장충체육관 → 동대입구
  고척스카이돔 → 구일
  여의도한강공원 → 여의나루
  홍대 일대 → 홍대입구
  광화문광장 → 광화문
- 서울특별시 밖의 지역 질문은 has_event를 false로 하고 note에 "서비스 범위 밖 지역"이라고 쓴다.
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
            has_event=False, event_name="없음", event_type="없음", venue="모름",
            nearest_station="모름", start_time="모름", end_time="모름",
            scale="미확인", source="모름",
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
        "2026년 12월 6일 서울월드컵경기장 근처에 행사 있어?",   # 소모임 처리 확인
        "이번 주말 올림픽공원 KSPO DOME 공연 알려줘",           # 애매한 날짜 + 역 대응 + 규모
        "2026년 12월 8일 화요일 오전 광화문 행사",               # 행사 없음
        "이번 주 토요일 강남역 근처 행사 있어?",                 # 서울 전체 범위 확인
        "12월 고척스카이돔 공연 있어?",                          # 코레일 역(구일) 대응
        "인천 문학경기장 경기 있어?",                            # 서울 밖 지역
        "점심 뭐 먹지?",                                         # 관계없는 질문
    ]
    count = 0
    for q in test_questions:
        count = count + 1
        print("=" * 50)
        print(str(count) + "번 질문:", q)
        info = search_event(q)
        print(info)
