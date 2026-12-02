"""
[Part 2] AI 에이전트 연결 파일 — C1 / B1 / B2

C1 챗봇 화면과 B1 총괄 에이전트를 연결한다.

▶ 인자
  messages : [{"role": "user"|"assistant", "content": str}, ...]
  ctx      : 현재 선택된 역, 날짜, 행사, 예측 데이터

▶ 반환 dict
  content : str
  reco    : str | None
  chart   : bool
"""

import os
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv


logger = logging.getLogger(__name__)

load_dotenv()


def _load_agent():
    # API 키 확인 이후 실제 에이전트 불러오기
    from part2_agent.agent_core import run_agent

    return run_agent


def chat(messages: list[dict], ctx: dict) -> dict:

    # 1. 사용자 질문 확인
    if not messages:
        return {
            "content": "궁금한 교통 정보를 입력해 주세요.",
            "reco": None,
            "chart": False
        }

    prompt = str(messages[-1].get("content", "")).strip()

    if not prompt:
        return {
            "content": "질문을 입력해 주세요.",
            "reco": None,
            "chart": False
        }

    # 2. API 키 설정 확인
    load_dotenv()

    if not os.getenv("OPENAI_API_KEY", "").strip():
        return {
            "content": (
                "현재 AI 챗봇의 API 설정이 완료되지 않았어요. "
                "홈 화면과 혼잡도 예측 기능은 이용할 수 있습니다."
            ),
            "reco": None,
            "chart": False
        }

    # 3. 현재 화면의 역명 및 날짜 확인
    station = str(ctx.get("station") or "미선택")
    selected_date = str(ctx.get("date") or "미선택")
    # [C1] '오늘·내일·이번 주' 같은 상대 날짜 기준 (조회 날짜와 오늘 날짜를 구분)
    today = datetime.now(ZoneInfo("Asia/Seoul"))
    today_text = f"{today:%Y-%m-%d} ({'월화수목금토일'[today.weekday()]}요일)"

    # 4. 기존 대화 기록 전달
    input_list = []

    for message in messages[:-1]:
        role = message.get("role")
        content = message.get("content")

        if role in ("user", "assistant") and content:
            input_list.append({
                "role": role,
                "content": str(content)
            })

    # 5. 현재 화면 정보와 사용자 질문 전달
    question = (
        f"[현재 화면 정보]\n"
        f"오늘 날짜(한국 시간): {today_text}\n"
        f"선택된 지하철역: {station}\n"
        f"선택된 조회 날짜: {selected_date}\n\n"
        f"현재 화면 정보는 사용자 질문에서 생략된 맥락을 "
        f"보완하는 참고 정보입니다.\n"
        f"사용자가 직접 지정한 역명, 날짜 및 시간과 "
        f"이전 대화에서 명확하게 확인한 조건을 우선 적용하세요.\n"
        f"'오늘·내일·이번 주' 같은 상대 날짜는 조회 날짜가 아니라 "
        f"오늘 날짜를 기준으로 계산하세요.\n"
        f"역의 예측 지원 여부는 스스로 판단하지 말고, 반드시 함수를 호출한 결과로만 판단하세요. "
        f"함수가 지원하지 않는 역이라고 반환한 경우에만 그렇게 안내하세요.\n"
        f"사용자가 말한 역을 선택된 지하철역으로 바꾸어 답하지 마세요.\n\n"
        f"[사용자 질문]\n"
        f"{prompt}"
    )

    try:
        # 6. B1 실제 총괄 에이전트 호출
        run_agent = _load_agent()

        answer = run_agent(question, input_list)

        # 7. 응답 검증
        if not isinstance(answer, str) or not answer.strip():
            return {
                "content": (
                    "AI 에이전트의 응답을 확인하지 못했어요. "
                    "다시 질문해 주세요."
                ),
                "reco": None,
                "chart": False
            }

        # 8. C1 챗봇 화면용 응답 반환
        return {
            "content": answer.strip(),
            "reco": None,
            "chart": False
        }

    except Exception as error:
        # 에이전트 오류가 전체 화면에 영향을 주지 않도록 처리
        logger.warning(
            "FLOWAI Agent Error: %s",
            type(error).__name__
        )

        return {
            "content": (
                "AI 답변을 생성하는 중 오류가 발생했어요. "
                "잠시 후 다시 시도해 주세요."
            ),
            "reco": None,
            "chart": False
        }