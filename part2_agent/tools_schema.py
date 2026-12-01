# tools_schema.py

tools = [
    # 1. 자체 데이터 및 행사 API 조회
    {
        "type": "function",
        "name": "get_event_data",
        "description": (
            "자체 데이터 또는 행사 API에서 해당 역, 날짜, "
            "시간의 행사 정보를 조회합니다. "
            "상세 행사 피처와 수집처별 상태를 함께 확인합니다. "
            "혼잡도 예측 전 우선 호출합니다."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "station": {
                    "type": "string",
                    "description": "지하철 역 이름"
                },
                "date": {
                    "type": "string",
                    "description": "조회 날짜 (YYYY-MM-DD)"
                },
                "hour": {
                    "type": "integer",
                    "description": "조회 시간 (0~23)",
                    "minimum": 0,
                    "maximum": 23
                }
            },
            "required": ["station", "date", "hour"],
            "additionalProperties": False
        },
        "strict": True
    },

    # 2. 기간별 행사 정보 조회
    {
        "type": "function",
        "name": "get_events_by_period",
        "description": (
            "특정 역의 하루 또는 기간별 행사 정보를 "
            "자체 행사 수집 데이터에서 조회합니다. "
            "오늘, 내일, 이번 주, 다음 주, 이번 달 등 "
            "시간이 지정되지 않은 행사 조회 질문에 사용합니다. "
            "웹 검색보다 반드시 먼저 호출합니다."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "station": {
                    "type": "string",
                    "description": "지하철 역 이름"
                },
                "start_date": {
                    "type": "string",
                    "description": "조회 시작 날짜 (YYYY-MM-DD)"
                },
                "end_date": {
                    "type": "string",
                    "description": "조회 종료 날짜 (YYYY-MM-DD)"
                }
            },
            "required": [
                "station",
                "start_date",
                "end_date"
            ],
            "additionalProperties": False
        },
        "strict": True
    },
    # 3. 웹 행사 검색
    {
        "type": "function",
        "name": "search_event",
        "description": (
            "자체 데이터 또는 행사 API에서 행사 정보를 "
            "확인할 수 없는 경우 웹에서 행사 정보를 검색합니다. "
            "행사명, 규모, 예상 관람객 수, 시작 및 종료 시간, "
            "행사 장소 등을 확인합니다."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "question": {
                    "type": "string",
                    "description": (
                        "날짜와 역 이름 또는 행사 장소를 포함한 검색 질문"
                    )
                }
            },
            "required": ["question"],
            "additionalProperties": False
        },
        "strict": True
    },

    # 4. 혼잡도 예측
    {
        "type": "function",
        "name": "predict_congestion",
        "description": (
            "역 이름, 날짜, 시간, 행사 정보를 바탕으로 "
            "지하철 혼잡도를 예측합니다. "
            "상세 행사 피처(event_features)와 "
            "수집처별 상태(source_statuses)는 내부 함수에서 조회합니다. "
            "행사가 확인되었더라도 상세 행사 피처가 없는 경우 "
            "행사를 반영한 혼잡도 예측이 제한됩니다."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "station": {
                    "type": "string",
                    "description": "지하철 역 이름"
                },
                "date": {
                    "type": "string",
                    "description": "예측 날짜 (YYYY-MM-DD, 수송일 기준)"
                },
                "hour": {
                    "type": "integer",
                    "description": "수송일 기준 예측 시간 (0 또는 5~23)",
                    "enum": [0, *range(5, 24)]
                },
                "has_event": {
                    "type": "boolean",
                    "description": "행사 데이터 조회 또는 웹 검색으로 확인된 행사 여부"
                },
                "event_type": {
                    "type": "string",
                    "description": "확인된 행사 종류",
                    "enum": [
                        "콘서트",
                        "스포츠",
                        "축제",
                        "기타",
                        "없음"
                    ]
                }
            },
            "required": [
                "station",
                "date",
                "hour",
                "has_event",
                "event_type"
            ],
            "additionalProperties": False
        },
        "strict": True
    }
]