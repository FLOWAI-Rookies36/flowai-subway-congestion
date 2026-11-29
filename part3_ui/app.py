"""
FlōAI (FLOWAI) — 공연·행사일 지하철역 혼잡도 예측 화면 (Part 3 · C1)

실행 (저장소 최상위 폴더에서):  streamlit run part3_ui/app.py
처음 열었다면 part3_ui/README.md 의 '나는 어디를 고치면 되나?' 표부터 보세요.
"""
import sys
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

UI_DIR = Path(__file__).resolve().parent          # part3_ui/
ROOT = UI_DIR.parent                              # 저장소 최상위 (part1_ml/, part2_agent/ 가 있는 곳)
for p in (str(UI_DIR), str(ROOT)):                # 화면 코드(services/ 등)와 다른 파트 폴더를 모두 불러올 수 있게
    if p not in sys.path:
        sys.path.insert(0, p)

load_dotenv(ROOT / ".env")  # 키는 저장소 최상위 .env (없으면 .env.example 을 복사해서 만들기)

st.set_page_config(page_title="FlōAI", page_icon="🚇", layout="wide", initial_sidebar_state="collapsed")

# 메뉴는 상단 헤더/좌측 레일에서 직접 그리므로 기본 내비게이션은 숨김 (경로는 이 파일 기준)
pages = [
    st.Page("pages/home.py", title="홈", default=True),
    st.Page("pages/prediction.py", title="혼잡도 예측"),
    st.Page("pages/events.py", title="행사 정보"),
    st.Page("pages/settings.py", title="설정"),
    st.Page("pages/mypage.py", title="마이페이지"),
]
st.navigation(pages, position="hidden").run()
