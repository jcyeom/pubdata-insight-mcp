"""골든 평가 케이스.

각 케이스는 에이전트 실행의 세 가지 축을 검사한다:
  - expect_values : 답변에 반드시 나타나야 하는 부분 문자열 (숫자만 비교하므로
                    "166,556"이 "166556"과 매칭됨); 답변을 실제 데이터에 결부시킨다.
  - expect_tools  : 반드시 호출되었어야 하는 툴들 (trajectory 정확성).
  - allow_error   : 툴 에러를 허용할지 여부 (기본 False).

기대 숫자값은 결정론적 mock 커넥터에서 도출되므로 오프라인에서도 통과한다.
실 API 키를 사용할 경우 숫자 기대값을 다시 생성해야 한다.
"""

CASES = [
    {
        "id": "compare_gangnam_mapo",
        "question": "강남구와 마포구 아파트 평균 거래가를 비교해줘",
        "expect_values": ["166556", "113092"],
        "expect_tools": ["price_stats"],
    },
    {
        "id": "avg_gangnam",
        "question": "강남구 아파트 평균 거래가는 얼마야?",
        "expect_values": ["166556"],
        "expect_tools": ["price_stats"],
    },
    {
        "id": "list_datasets",
        "question": "어떤 데이터셋을 조회할 수 있어?",
        # 에이전트가 데이터셋의 사람이 읽는 제목을 노출하므로, 제목 텍스트로 매칭한다.
        "expect_values": ["실거래가"],
        "expect_tools": ["list_datasets"],
    },
    {
        "id": "wind_pm10_correlation",
        "question": "풍속과 미세먼지(PM10) 사이에 상관관계가 있어?",
        # 구성상 corr = -0.95; 답변은 이 계수를 인용해야 한다.
        "expect_values": ["-0.95"],
        "expect_tools": ["correlate"],
    },
]
