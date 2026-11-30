# [보관용] 예시 데이터가 들어있던 이전 홈 대시보드 (실행되지 않음, 참고용)
"""홈 = 실시간 지도 화면 (상단 '홈' / 왼쪽 '실시간 지도' 공통). AI 챗봇 패널도 여기서 열림"""
from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st

from components import naver_map
from utils import chat_panel
from components.charts import congestion_bar
from services.data import STATION_INFO, get_station_info, get_today_event, get_weather, load_ridership, summarize
from utils.ui import footer, robot_html, shell

main = shell()

# 챗봇 열렸을 때 왼쪽 대시보드 영역 배치 (박스 + 영역 이름만)
WIREFRAME = """
<div class="fa-wf">
  <div class="fa-wf-box wf-station">지하철역 정보</div>
  <div class="fa-wf-box wf-weather">날씨 정보</div>
  <div class="fa-wf-box wf-event">행사 정보</div>
  <div class="fa-wf-box wf-map">네이버 지도 영역</div>
  <div class="fa-wf-box wf-chart">시간대별 혼잡도 예측</div>
  <div class="fa-wf-box wf-arrive">추천 도착 시간</div>
  <div class="fa-wf-box wf-return">추천 귀가 시간</div>
  <div class="fa-wf-box wf-guide">FlōAI 안내 영역</div>
</div>
"""
station, target_date = st.session_state.station, st.session_state.target_date

info = get_station_info(station)
event = get_today_event(station, target_date)
df = load_ridership(station, target_date, event["start_hour"] if event else None)
s = summarize(df, event)
weather = get_weather(station)
now_hour = datetime.now(ZoneInfo("Asia/Seoul")).hour
ctx = {"station": station, "date": target_date, "event": event, "df": df, "summary": s}

# 지도 마커: 선택 역 + 행사 장소 + 주변 역
markers = [{"lat": info["lat"], "lon": info["lon"], "name": f"{station}역", "type": "station"}]
if event:
    markers.append({"lat": event["venue_lat"], "lon": event["venue_lon"], "name": f"🏟 {event['venue']}", "type": "venue"})
markers += [{"lat": v["lat"], "lon": v["lon"], "name": f"{k}역", "type": "other"}
            for k, v in STATION_INFO.items() if k != station and abs(v["lat"] - info["lat"]) < 0.04
            and abs(v["lon"] - info["lon"]) < 0.08]

with main:
    chat_open = st.session_state.chat_open
    body, chat = st.columns([0.6, 0.4], gap="medium") if chat_open else (st.container(), None)

    if chat_open:
        # ---------- 챗봇 열림: 왼쪽 60% 레이아웃 설계용 영역 박스 (기능은 담당 팀원이 추후 구현) ----------
        with body:
            st.markdown(WIREFRAME, unsafe_allow_html=True)
    else:
        with body:
            map_col, info_col = st.columns([1, 1.75] if not chat_open else [1, 0.85], gap="medium")

            # ---------- 지도 ----------
            with map_col:
                with st.container(key="mapcard"):
                    naver_map.render({"lat": info["lat"], "lon": info["lon"]}, markers, height=600)

            with info_col:
                # ---------- 역 정보 + 날씨 ----------
                cmp = " compact" if chat_open else ""
                st.markdown(f"""
                <div class="fa-card fa-station{cmp}">
                  <div class="left"><div class="icon">🚆</div>
                    <div><div class="nm">{station}역</div><div class="ln">{" · ".join(info["lines"])}</div></div></div>
                  <div class="fa-weather"><div class="ic">{weather["icon"]}</div>
                    <div><div class="t">{weather["temp"]}°C</div><div class="d">{weather["desc"]}</div></div></div>
                </div>""", unsafe_allow_html=True)

                # ---------- 오늘 행사 배너 ----------
                if event:
                    st.markdown(f'<div class="fa-event{cmp}"><div class="l">⚾ 오늘 <b>{event["start"]}</b> {event["title"]}</div>'
                                f'<div class="r">{event["venue"]} ↗</div></div>', unsafe_allow_html=True)
                else:
                    st.markdown('<div class="fa-event none"><div class="l">오늘 이 역 주변 예정된 행사가 없어요</div></div>',
                                unsafe_allow_html=True)

                if not chat_open:
                    # ---------- 시간대별 혼잡도 ----------
                    st.write("")
                    with st.container(key="chartcard"):
                        st.markdown('<div class="fa-title"><span>📊 시간대별 혼잡도 예측</span><span class="fa-legend">'
                                    '<span><span class="fa-dot" style="background:#8c96d2"></span>평소</span>'
                                    '<span><span class="fa-dot" style="background:#7c5cff"></span>행사일 예측</span>'
                                    '</span></div>', unsafe_allow_html=True)
                        st.plotly_chart(congestion_bar(df, now_hour if target_date == datetime.now().date() else None),
                                        config={"displayModeBar": False})

                    # ---------- 추천 카드 ----------
                    c1, c2 = st.columns(2)
                    c1.markdown(f'<div class="fa-reco arrive"><div class="ic">🕓</div><div><div class="k">추천 도착 시간</div>'
                                f'<div class="v">{s["arrive_hour"]}시 이전</div>'
                                f'<div class="s">혼잡 시작 전에 여유롭게 이동하세요!</div></div></div>',
                                unsafe_allow_html=True)
                    ret = f'{s["return_hour"]}시 이후' if s["return_hour"] else "-"
                    c2.markdown(f'<div class="fa-reco ret"><div class="ic">🏠</div><div><div class="k">추천 귀가 시간</div>'
                                f'<div class="v">{ret}</div>'
                                f'<div class="s">{"행사 종료 직후 승차 인파를 피하세요" if event else "행사 영향 없음"}</div>'
                                f'</div></div>', unsafe_allow_html=True)

            # ---------- AI 안내 배너 ----------
            if event:
                msg = (f'오늘 {event["start"]} {event["title"]}로 {s["peak_hour"] - 1}~{s["peak_hour"]}시 하차 인원이 '
                       f'평소보다 <b>약 {s["ratio"]:.1f}배</b> 많을 것으로 예상돼요.<br>'
                       f'<span class="g">{s["arrive_hour"]}시 이전에 도착하는</span> 걸 추천해요.<br>'
                       f'경기가 끝난 직후에는 승차 인파가 몰리니, <span class="p">귀가는 30분 정도 늦추는 게</span> 좋아요.')
                tip = "행사로 인해 저녁 시간대 혼잡이 예상돼요!"
            else:
                msg = f'오늘 {station}역은 평소와 비슷한 수준이에요. 출퇴근 시간대(8시·18시)만 피하면 여유로워요.'
                tip = "오늘은 평소처럼 이용하셔도 좋아요!"
            st.markdown(f"""
            <div class="fa-banner"><div class="fa-robot">{robot_html()}</div>
              <div class="body"><div class="hd">FlōAI가 알려드려요!</div><div class="tx">{msg}</div></div>
              {"" if chat_open else f'<div class="fa-tip"><div class="badge">💡 오늘의 한마디</div><div class="tx">{tip}</div></div>'}
            </div>""", unsafe_allow_html=True)

    if chat_open:
        with chat:
            chat_panel.render(ctx)

    footer()
