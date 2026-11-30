# tools_schema.py

tools = [
    # 1. 자체 데이터 및 행사 API 조회
    {
        "type": "function",
        "name": "get_event_data",
        "description": (
            "자체 데이터 또는 행사 API에서 해당 역, 날짜, "
            "시간의 행사 정보를 조회합니다. "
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

    # 2. 웹 행사 검색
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

    # 3. 혼잡도 예측
    {
        "type": "function",
        "name": "predict_congestion",
        "description": (
            "역 이름, 날짜, 시간, 행사 정보를 바탕으로 "
            "지하철 혼잡도를 예측합니다."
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
                    "description": "예측 날짜 (YYYY-MM-DD)"
                },
                "hour": {
                    "type": "integer",
                    "description": "예측 시간 (0~23)",
                    "minimum": 0,
                    "maximum": 23
                },
                "has_event": {
                    "type": "boolean",
                    "description": "해당 역 주변의 행사 여부"
                },
                "event_type": {
                    "type": "string",
                    "description": "행사 종류",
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