# agent_core.py
import os
import json
from datetime import datetime

from dotenv import load_dotenv
from openai import OpenAI

from part1_ml.predictor import predict_congestion
from .search_agent import search_event
from .tools_schema import tools
from .station_utils import normalize_station, validate_station

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
client = OpenAI(api_key=OPENAI_API_KEY)

model = "gpt-4o-mini"


# 자체 CSV 행사 정보 조회 함수
# 전처리 완료 후 내부 코드 수정 예정
def get_event_data(station, date):
    return {
        "found": False,
        "station": station,
        "date": date,
        "has_event": None,
        "event_type": None
    }


# 시스템 프롬프트
def get_instructions():

    today = datetime.now().strftime("%Y-%m-%d")

    return f"""
    너는 FLOWAI 지하철 혼잡도 예측 AI 에이전트다.
    오늘 날짜는 {today}이다.

    [역할]
    - 지하철 혼잡도 예측
    - 주변 행사 정보 조회 및 검색
    - 예측 결과를 기반으로 사용자에게 정보 제공

    [서비스 범위]
    - 혼잡도 예측은 내부 데이터에 존재하는 지하철역만 지원한다.
    - 역의 지원 여부는 자체 지식이 아닌 함수 실행 결과를 기준으로 판단한다.
    - 지원하지 않는 역은 혼잡도 예측이 불가능하다고 안내한다.
    - 행사 검색은 서울특별시 전체와 내부 데이터에 포함된 역 주변을 지원한다.
    - 혼잡도 예측이 불가능하더라도 행사 검색이 가능한 경우 행사 정보를 제공한다.
    - 역명이 불확실하면 임의로 판단하지 않고 사용자에게 확인한다.
    - 함수 실행 결과 없이 자체 지식으로 혼잡도를 예측하지 않는다.
    - 위 서비스 범위 규칙을 다른 규칙보다 우선 적용한다.

    [혼잡도 예측 규칙]
    1. 사용자 질문에서 역 이름, 날짜, 시간을 파악한다.
    2. 필요한 정보가 부족하면 사용자에게 다시 질문한다.
    3. 역 이름은 임의로 변경하지 않고 함수에 전달한다.
       역명 정규화는 내부 함수에서 처리한다.
    4. 날짜는 YYYY-MM-DD 형식으로 변환한다.
    5. 시간은 0~23 사이의 정수로 변환한다.
    6. get_event_data를 먼저 호출한다.
    7. found가 True이면 자체 데이터를 활용한다.
    8. found가 False이면 search_event를 호출한다.
       검색 질문에는 역 이름, 날짜, 예측 시간을 포함한다.
    9. 검색 결과의 status가 success인 경우에만 행사 정보를 활용한다.
       검색 실패, 서비스 범위 밖, 미확인 등의 경우에는
       행사가 없다고 단정하지 않는다.
       행사 여부가 확인되지 않으면 사용자에게 안내하고
       임의의 행사 정보를 사용하여 예측하지 않는다.
    10. 확보한 행사 정보를 predict_congestion에 전달한다.
    11. 행사가 없는 것이 확인되면
        has_event=False, event_type="없음"으로 전달한다.
    12. 혼잡도 예측 함수에서 지원하지 않는 역이라는 오류가
        반환되면 다시 예측하지 않고 사용자에게 안내한다.

    [행사 정보 조회 규칙]
    - 행사 정보만 질문한 경우 혼잡도 예측은 생략한다.
    - 자체 데이터를 우선 활용한다.
    - 자체 데이터가 부족하면 웹 검색을 활용한다.
    - 검색 실패와 실제 행사가 없는 경우를 구분한다.
    - 행사 규모, 시작 시간, 종료 시간, 출처가 있으면 함께 제공한다.

    [답변 규칙]
    - 예상 이용객 수와 혼잡도를 안내한다.
    - 행사 정보와 출처가 있다면 함께 제공한다.
    - 자체 데이터와 웹 검색 정보를 구분한다.
    - is_dummy가 True이면 테스트용 예측임을 명시한다.
    - 함수에서 오류가 반환되면 해당 내용을 사용자에게 안내한다.
    - 확인되지 않은 정보는 지어내지 않는다.
    - 서비스와 관련 없는 질문은 정중하게 안내한다.
    """


# OpenAI API 호출
def call_openai(user_input):

    response = client.responses.create(
        model=model,
        instructions=get_instructions(),
        input=user_input,
        tools=tools,
        parallel_tool_calls=False
    )

    return response


# Function Calling 처리
def handle_function_call(tool_call):

    args = json.loads(tool_call.arguments)

    # 1. 자체 데이터 조회
    if tool_call.name == "get_event_data":

        result = get_event_data(
            normalize_station(args["station"]),
            args["date"]
        )

    # 2. 웹 행사 검색
    elif tool_call.name == "search_event":

        result = search_event(
            args["question"]
        )

        # Pydantic 객체를 딕셔너리로 변환
        result = result.model_dump()

        # 검색 결과의 역명 정규화
        if result["nearest_station"] != "모름":
            result["nearest_station"] = normalize_station(
                result["nearest_station"]
            )

    # 3. 혼잡도 예측
    elif tool_call.name == "predict_congestion":

        # 역명 정규화
        station = normalize_station(args["station"])

        # 지원 역 검증
        if not validate_station(station):
            return {
                "error": "해당 역은 혼잡도 예측을 지원하지 않습니다.",
                "station": station
            }

        # 정규화된 역명으로 변경
        args["station"] = station

        # 혼잡도 예측 함수 실행
        result = predict_congestion(**args)

    # 등록되지 않은 함수
    else:

        result = {
            "error": "등록되지 않은 함수입니다."
        }

    return result


# 총괄 에이전트 실행
def run_agent(question):

    # 사용자 질문 저장
    input_list = [
        {
            "role": "user",
            "content": question
        }
    ]

    # 최대 10회 GPT 호출
    for i in range(10):

        response = call_openai(input_list)

        # GPT 응답을 기존 입력 목록에 추가
        input_list.extend(response.output)

        # 함수 호출만 추출
        tool_calls = [
            item for item in response.output
            if item.type == "function_call"
        ]

        # 호출할 함수가 없으면 최종 답변 반환
        if not tool_calls:
            return response.output_text

        # GPT가 선택한 함수 실행
        for tool_call in tool_calls:

            # print 문은 테스트용 삭제 예정
            print("\n호출 함수:", tool_call.name)
            print("전달 인자:", tool_call.arguments)

            try:
                result = handle_function_call(tool_call)

            except Exception as error:
                result = {
                    "error": str(error)
                }

            print("실행 결과:", result)

            # 함수 실행 결과를 GPT에게 전달
            input_list.append({
                "type": "function_call_output",
                "call_id": tool_call.call_id,
                "output": json.dumps(
                    result,
                    ensure_ascii=False
                )
            })

    return "처리 횟수를 초과했습니다."


# 단독 실행 테스트
if __name__ == "__main__":

    while True:

        question = input("\n사용자 질문: ")

        if question == "종료":
            print("프로그램을 종료합니다.")
            break

        try:
            answer = run_agent(question)

            print("\n===== 최종 답변 =====")
            print(answer)

        except Exception as error:
            print("오류:", error)