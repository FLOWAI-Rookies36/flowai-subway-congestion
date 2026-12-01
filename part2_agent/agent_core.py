# agent_core.py
import os
import json
from datetime import datetime

import pandas as pd
from functools import lru_cache

from part1_ml.events.live.live_event_features import load_live_features
from part1_ml.events.live._live_event_collection import LiveEventCollectionError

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

# 날짜별 실서비스 행사 데이터 수집
@lru_cache(maxsize=10)
def load_live_events(date):

    print(f"[새로운 행사 데이터 수집] {date}")

    features = load_live_features(date)

    source_statuses = features.attrs.get("source_statuses", {})

    return features, source_statuses

# 역명, 날짜, 시간대별 실제 행사 피처 조회
def get_matched_event_features(station, date, hour):

    station = normalize_station(station)

    features, source_statuses = load_live_events(date)

    matched = features[
        (features["station"] == station)
        & (features["date"] == date)
        & (features["hour"] == hour)
        & (features["has_event"] == 1)
    ]

    event_features = None

    if not matched.empty:
        event_features = matched.iloc[0].to_dict()

    return event_features, source_statuses

# 실제 행사 정보 조회
def get_event_data(station, date, hour):

    station = normalize_station(station)

    try:
        event_features, source_statuses = (
            get_matched_event_features(station, date, hour)
        )

        print("캐시 상태:", load_live_events.cache_info())

        # 행사 피처가 조회되지 않은 경우
        if event_features is None:
            return {
                "found": False,
                "station": station,
                "date": date,
                "hour": hour,
                "has_event": None,
                "event_type": None,
                "source_statuses": source_statuses,
                "source": "행사 수집 데이터",
                "status": "not_found"
            }

        # JSON 호환 형태로 변환
        result = json.loads(
            pd.Series(event_features).to_json(force_ascii=False)
        )

        result["found"] = True
        result["has_event"] = bool(result["has_event"])
        result["source_statuses"] = source_statuses
        result["source"] = "행사 API 및 크롤링 데이터"
        result["status"] = "success"

        return result

    # 모든 행사 수집처 조회 실패
    except LiveEventCollectionError as error:
        return {
            "found": False,
            "station": station,
            "date": date,
            "hour": hour,
            "has_event": None,
            "event_type": None,
            "source_statuses": error.source_statuses,
            "status": "error",
            "error": str(error)
        }

    # 기타 오류
    except Exception as error:
        return {
            "found": False,
            "station": station,
            "date": date,
            "hour": hour,
            "has_event": None,
            "event_type": None,
            "status": "error",
            "error": str(error)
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
    1. 현재 질문과 이전 대화 내용을 함께 참고하여 역 이름,
       날짜, 시간 및 사용자의 의도를 파악한다.
    2. 이전 대화에서 확인된 정보는 다시 질문하지 않는다.
    3. 사용자가 역명, 날짜, 시간 중 일부만 변경하면
       나머지 정보는 이전 대화의 내용을 유지한다.
    4. 이전 대화에서도 필요한 정보를 확인할 수 없는 경우에만
       부족한 정보를 사용자에게 질문한다.
    5. 역 이름은 임의로 변경하지 않고 함수에 전달한다.
       역명 정규화는 내부 함수에서 처리한다.
    6. 날짜는 YYYY-MM-DD 형식으로 변환한다.
    7. 시간은 수송일 기준 0 또는 5~23 사이의 정수로 변환한다.
       지원하지 않는 시간대는 혼잡도 예측이 불가능하다고 안내한다.
    8. get_event_data를 호출하여 행사 정보를 우선 조회한다.
    9. found가 True이고 status가 success이면 조회 결과를 활용한다.
    10. found가 False이거나 status가 error이면
        search_event를 호출하여 웹 검색으로 보완한다.
        검색 결과에서도 행사 여부가 확인되지 않으면
        행사가 없다고 단정하거나 임의로 예측하지 않는다.
    11. predict_congestion 호출 시 다음 5개의 정보를 전달한다.
        - station: 지하철 역명
        - date: 예측 날짜
        - hour: 예측 시간
        - has_event: 행사 여부
        - event_type: 행사 유형
    12. 행사 유형은 콘서트, 스포츠, 축제, 기타, 없음으로 구분한다.
    13. 행사가 없는 것이 확인되면
        has_event=False, event_type="없음"으로 전달한다.
    14. 행사 여부가 확인되지 않으면 임의로 판단하지 않는다.
    15. 혼잡도 예측 결과는 predict_congestion의 반환값을 활용한다.
    16. 지원하지 않는 역이라는 오류가 반환되면
        다시 예측하지 않고 사용자에게 안내한다.
    17. 상세 행사 피처(event_features)와 수집처 상태(source_statuses)는
        내부 함수에서 직접 처리하므로 임의로 생성하지 않는다.

    18. 웹 검색으로만 행사가 확인되고 상세 행사 피처가 없는 경우
        event_features_missing 오류가 반환될 수 있다.
        이 경우 행사를 반영한 혼잡도 예측이 불가능하다고 안내하고
        동일한 조건으로 예측 함수를 반복 호출하지 않는다.

    19. 상세 행사 피처가 부족하다는 이유로 행사 여부를 False로
        변경하여 다시 예측하지 않는다.

    20. 혼잡도 예측 결과의 event_status를 확인한다.
        - confirmed: 행사 피처 존재 및 수집처 정상 판정
        - partial: 행사 피처 존재 및 일부 수집처 불완전
        - none: 수집된 행사 피처 없음 및 수집처 정상 판정
        - unknown: 행사 피처 없음 및 수집처 불완전

    21. event_status가 unknown이면 행사가 없다고 단정하지 않는다.
        예측값이 반환된 경우 행사 영향이 확인되지 않은 상태의
        예측값이라는 한계를 안내한다.

    22. 수집처 상태에 partial 또는 raw_cache_stale이 표시된 경우
        일부 행사 정보가 누락되거나 최신 정보가 아닐 수 있음을 안내한다.

    23. event_status가 none이더라도 모든 실제 행사가 없다고
        단정하지 않고 수집된 데이터 기준임을 안내한다.

    [행사 정보 조회 규칙]
    - 행사 정보만 질문한 경우 혼잡도 예측은 생략한다.
    - 자체 데이터 또는 행사 API를 우선 활용한다.
    - 행사 정보를 확인할 수 없는 경우 웹 검색을 활용한다.
    - 검색 실패와 실제 행사가 없는 경우를 구분한다.
    - 조회된 행사가 없다는 이유만으로 행사가 없다고 단정하지 않는다.
    - 행사명, 행사 규모, 예상 관람객 수, 시작 시간,
      종료 시간, 행사 장소, 출처가 있으면 함께 제공한다.
    - 확인되지 않은 행사 정보는 임의로 생성하지 않는다.
    - 행사 정보만 질문하고 시간이 지정되지 않았다면
    시간을 임의로 설정하지 않고 웹 검색을 활용한다.

    [답변 규칙]
    - 사용자가 요청한 정보를 중심으로 자연스럽고 간결하게 답변한다.
    - 사용자가 요청하지 않은 정보를 불필요하게 나열하지 않는다.
    - 이전 대화에서 확인한 정보를 활용하여 후속 질문에 답변한다.
    - 이미 확인된 정보를 반복해서 질문하지 않는다.
    - 혼잡도 예측을 요청한 경우 예상 이용객 수와 혼잡도를 안내한다.
    - 이용객 수와 혼잡도는 예측 함수의 반환 결과를 기준으로 안내하며,
      임의로 수정하거나 재계산하지 않는다.
    - 예측 이용객 수를 실제 실시간 이용객 수로 표현하지 않는다.
    - 행사 정보는 사용자 질문과 관련된 경우에 제공한다.
    - 행사 정보의 출처를 명시하고 자체 데이터, 행사 API,
      크롤링 데이터, 웹 검색 정보를 구분한다.
    - 시설 수용 인원과 예상 관람객 수를 구분하며,
      필요한 경우에만 행사 규모와 인원 정보를 제공한다.
    - 여러 행사가 조회되면 행사명, 장소, 시작 시간, 종료 시간을
      행사별로 정확하게 연결하여 안내한다.
    - 여러 행사의 정보를 서로 혼합하지 않는다.
    - end_time_estimated가 1이면 종료 시간에 추정값이 포함되어 있음을 안내한다.
    - 실제 예측에 사용되지 않은 행사 정보가 모델에 반영되었다고
      설명하지 않는다.
    - 임시 날씨 및 행사 시간 정보가 예측에 사용된 경우
      그 한계를 안내한다.
    - 함수에서 오류가 반환되면 사용자에게 이해하기 쉽게 안내한다.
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
            args["date"],
            args["hour"]
        )

    # 2. 웹 행사 검색
    elif tool_call.name == "search_event":

        result = search_event(
            args["question"]
        )

        # Pydantic 객체를 딕셔너리로 변환
        result = result.model_dump()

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

        args["station"] = station

        # 지원 시간대 검증
        if args["hour"] not in (0, *range(5, 24)):
            return {
                "error": "해당 시간대는 혼잡도 예측을 지원하지 않습니다."
            }

        # 실제 행사 피처 및 수집 상태 조회
        try:
            event_features, source_statuses = (
                get_matched_event_features(
                    station,
                    args["date"],
                    args["hour"]
                )
            )

        except LiveEventCollectionError as error:
            event_features = None
            source_statuses = error.source_statuses or {}

        # 웹 검색으로만 행사가 확인된 경우
        if args["has_event"] and event_features is None:
            return {
                "error": (
                    "행사는 확인되었으나 상세 행사 피처가 부족하여 "
                    "행사를 반영한 혼잡도 예측을 제공할 수 없습니다."
                ),
                "status": "event_features_missing",
                "station": station,
                "date": args["date"],
                "hour": args["hour"],
                "source_statuses": source_statuses
            }

        # 실제 행사 피처가 있는 경우
        if event_features is not None:
            args["has_event"] = True
            args["event_type"] = event_features["event_type"]

        # 행사 피처가 없는 경우
        else:
            args["has_event"] = False
            args["event_type"] = "없음"

        # 실제 행사 피처 및 수집 상태 전달
        args["event_features"] = event_features
        args["source_statuses"] = source_statuses

        # 혼잡도 예측 함수 실행
        result = predict_congestion(**args)
        result["source_statuses"] = source_statuses

    # 등록되지 않은 함수
    else:
        result = {
            "error": "등록되지 않은 함수입니다."
        }

    return result

# 총괄 에이전트 실행
def run_agent(question, input_list):

    # 기존 대화 기록에 새로운 사용자 질문 추가
    input_list.append({
        "role": "user",
        "content": question
    })

    # 최대 10회 GPT 호출
    for i in range(10):

        response = call_openai(input_list)

        # GPT 응답을 기존 대화 기록에 추가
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

    # 터미널 테스트용 대화 기록
    input_list = []

    while True:

        question = input("\n사용자 질문: ")

        if question == "종료":
            print("프로그램을 종료합니다.")
            break

        try:
            answer = run_agent(question, input_list)

            print("\n===== 최종 답변 =====")
            print(answer)

        except Exception as error:
            print("오류:", error)