"""
[Part 2] AI 에이전트 연결 파일  —  B1 / B2 가 채우는 곳  (지금 chat() 은 화면 확인용 더미 답변)

▶ 이 파일에서 할 일
  챗봇 화면(C1, utils/chat_panel.py)은 chat() 하나만 부른다. 인자와 반환 형식만 지키면 안쪽은 자유.
  실제 에이전트 코드는 팀 폴더(part2_agent/)에 두고, 아래 chat() 안쪽에서 불러오기만 하면 된다.
      예) from part2_agent.agent_core import run_agent
          return run_agent(messages, ctx)          # 반환 dict 모양만 아래와 같게
  B1  OpenAI Responses API 호출, ML 예측 함수(services/data.py 또는 part1_ml)를 Custom Tool 로 등록
  B2  검색 에이전트(web_search), 시스템 프롬프트, 오류·범위 밖 질문 예외 답변

▶ 인자 (화면이 넘겨줌)
  messages : [{"role": "user"|"assistant", "content": str}, ...]   이번 질문까지 포함한 전체 대화
  ctx      : {"station": str, "date": date, "event": dict|None, "summary": dict, "df": DataFrame}
             사용자가 홈 화면에서 보고 있는 역 · 날짜 · 행사 · 추천 요약 · 시간대별 예측표
             → "이 역", "오늘" 같은 질문의 맥락으로 쓰면 된다

▶ 반환 dict (화면 표시 방식)
  content : str          (필수) 말풍선 본문
  reco    : str | None   (선택) 말풍선 아래 초록 강조 박스  예) "추천 도착 시간: 16시 이전"
  chart   : bool         (선택) True 면 답변 아래 ctx 역의 시간대별 미니 그래프 표시

▶ 예외
  chat() 안에서 오류가 나도 화면은 멈추지 않고 "답변 생성 중 오류" 문구를 보여준다 (chat_panel.py 처리).
  그래도 API 키 없음 · 범위 밖 질문 같은 예상 가능한 경우는 여기서 친절한 문구로 돌려주는 게 좋다.

▶ .env 키 (실제 값은 .env, 이름은 .env.example)
  OPENAI_API_KEY, OPENAI_MODEL
"""
import os


def chat(messages: list[dict], ctx: dict) -> dict:
    # [B1] TODO: OpenAI Responses API 호출로 교체
    #   from openai import OpenAI
    #   client = OpenAI()  # OPENAI_API_KEY는 .env에서 자동 로드
    #   resp = client.responses.create(model=os.getenv("OPENAI_MODEL"), input=..., tools=[...])
    # [B2] TODO: 시스템 프롬프트, web_search 도구, API 오류·범위 밖 질문 예외 응답

    prompt = messages[-1]["content"]
    s, ev = ctx["summary"], ctx["event"]
    if not os.getenv("OPENAI_API_KEY"):
        note = " (더미 응답 · API 미연동)"
    else:
        note = " (더미 응답)"
    if any(k in prompt for k in ["도착", "몇 시", "몇시", "언제"]):
        ev_txt = f"오늘 {ev['start']} {ev['title']}로 인해 " if ev else ""
        return {"content": f"{ev_txt}{ctx['station']}역 하차 인원이 {s['peak_hour']}시에 가장 많을 것으로 예상돼요.{note}",
                "reco": f"추천 도착 시간: {s['arrive_hour']}시 이전", "chart": True}
    return {"content": f"질문을 받았어요: '{prompt}'{note}"}
