# predictor.py
# Part 1 담당 (A3): 혼잡도 예측 함수
#
# 지금은 '가짜(더미) 버전'이에요.
# Part 2, 3은 이 함수로 먼저 개발하고, Part 1이 진짜 모델을 완성하면
# 함수 안쪽만 바꾸면 돼요. (함수 이름, 입력, 출력 모양은 그대로 유지!)

import os

MODEL_PATH = os.path.join(os.path.dirname(__file__), "..", "models", "model.pkl")


def level_from_people(expected_people):
    """예상 인원을 4단계 혼잡도로 바꾼다. (기준값은 Part 1이 데이터 보고 조정)"""
    if expected_people < 2000:
        return "여유"
    elif expected_people < 5000:
        return "보통"
    elif expected_people < 9000:
        return "약간 붐빔"
    else:
        return "붐빔"


def predict_congestion(station, date, hour, has_event=False, event_type="없음"):
    """
    입력
      station    : 역 이름 (예: "월드컵경기장")
      date       : 날짜 문자열 (예: "2026-12-06")
      hour       : 시간 0~23 (예: 19)
      has_event  : 행사 여부 True / False
      event_type : 행사 종류 ("콘서트", "스포츠", "축제", "기타", "없음")
    출력
      딕셔너리 (README의 '파트 간 약속' 참고)
    """
    # ---------- 가짜(더미) 계산: 진짜 모델이 나오면 이 부분만 교체 ----------
    base_people = 1500

    # 출퇴근·저녁 시간은 조금 더 많게
    if 7 <= hour <= 9 or 17 <= hour <= 20:
        base_people = base_people + 2000

    # 행사가 있으면 크게 증가
    if has_event:
        if event_type == "콘서트":
            base_people = base_people * 4
        elif event_type == "스포츠":
            base_people = base_people * 3
        else:
            base_people = base_people * 2

    expected_people = int(base_people)
    is_dummy = True
    # ------------------------------------------------------------------------

    return {
        "station": station,
        "date": date,
        "hour": hour,
        "expected_people": expected_people,
        "level": level_from_people(expected_people),
        "is_dummy": is_dummy,
    }


# 혼자 테스트해 보기
if __name__ == "__main__":
    print(predict_congestion("월드컵경기장", "2026-12-06", 19, True, "콘서트"))
    print(predict_congestion("광화문", "2026-12-08", 11))
