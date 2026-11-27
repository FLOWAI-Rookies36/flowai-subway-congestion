# app.py
# Part 3 담당 (C1): Streamlit 메인 화면 뼈대
# 실행: streamlit run part3_ui/app.py

import os
import sys
import streamlit as st

# 다른 파트 폴더의 파일을 불러올 수 있게 경로 추가
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.append(ROOT)

from part1_ml.predictor import predict_congestion  # 지금은 더미 함수

st.set_page_config(page_title="FLOWAI 지하철 혼잡도", page_icon="🚇")
st.title("🚇 FLOWAI")
st.caption("공연·행사일 지하철역 혼잡도 예측 AI")

# 대화 기록 저장
if "messages" not in st.session_state:
    st.session_state.messages = []

# 이전 대화 보여주기
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.write(message["content"])

# 사용자 입력
question = st.chat_input("예: 12월 6일 저녁 7시에 월드컵경기장역 붐빌까?")

if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.write(question)

    # TODO(Part 2 연결 후): 아래 더미 답변을 총괄 에이전트 호출로 교체
    result = predict_congestion("월드컵경기장", "2026-12-06", 19, True, "콘서트")
    answer = (
        "(화면 테스트용 더미 답변이에요)\n\n"
        + "예상 인원: " + str(result["expected_people"]) + "명\n\n"
        + "혼잡도: " + result["level"]
    )

    st.session_state.messages.append({"role": "assistant", "content": answer})
    with st.chat_message("assistant"):
        st.write(answer)
