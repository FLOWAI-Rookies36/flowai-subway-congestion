"""
[Part 3] 행사·혼잡도 지도  —  NAVER Maps JavaScript API v3

동작 방식
  지도 HTML은 static/naver_map.html 에 있고, Streamlit 정적 파일 기능으로
  http://localhost:8501/app/static/naver_map.html 주소에서 열린다.
  (iframe 안에서도 접속 주소가 localhost:8501 로 인식되어 네이버 인증이 정상 동작)

설정
  1) 네이버 클라우드 콘솔 > Maps > Application 등록 > Dynamic Map 체크
  2) Web 서비스 URL에 http://localhost:8501 등록 (배포 시 배포 주소도 추가)
  3) .env 에 NAVER_MAP_CLIENT_ID=Client ID 입력  (Client Secret 아님)
  4) .streamlit/config.toml 의 [server] enableStaticServing = true (설정 완료)

※ C2: 마커·정보창·노선 등 지도 기능은 static/naver_map.html 의 TODO 부분에 추가.
   render(center, markers, height, zoom) 형태만 유지하면 화면 코드는 수정할 필요 없다.

markers 형식: [{"lat": float, "lon": float, "name": str, "type": "station" | "venue" | "other"}]
"""
import json
import os
from urllib.parse import urlencode

import streamlit.components.v1 as components

DEFAULT_CENTER = {"lat": 37.5665, "lon": 126.9780}  # 서울 시청 (역 선택 전 기본 위치)


def render(center: dict | None = None, markers: list[dict] | None = None, height: int = 600, zoom: int = 12):
    """네이버 지도 표시. 실제 높이는 CSS가 박스에 맞춰 조정한다 (height는 최소값)."""
    key = os.getenv("NAVER_MAP_CLIENT_ID")
    if not key:
        return  # 키가 없으면 빈 박스 유지
    center = center or DEFAULT_CENTER
    params = urlencode({
        "key": key.strip(),
        "lat": center["lat"], "lon": center["lon"], "zoom": zoom,
        "markers": json.dumps(markers or [], ensure_ascii=False),
    })
    components.iframe(f"/app/static/naver_map.html?{params}", height=height)
