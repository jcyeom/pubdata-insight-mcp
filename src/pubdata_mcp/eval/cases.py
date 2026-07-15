"""Golden evaluation cases.

Each case checks three dimensions of an agent run:
  - expect_values : substrings that MUST appear in the answer (digit-only compare,
                    so "166,556" matches "166556"); ties the answer to real data.
  - expect_tools  : tools that MUST have been called (trajectory correctness).
  - allow_error   : whether a tool error is tolerated (default False).

Expected numbers are derived from the deterministic mock connector, so these pass
offline. With a real API key the numeric expectations should be regenerated.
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
        # The agent surfaces the dataset's human title, so match on the title text.
        "expect_values": ["실거래가"],
        "expect_tools": ["list_datasets"],
    },
    {
        "id": "wind_pm10_correlation",
        "question": "풍속과 미세먼지(PM10) 사이에 상관관계가 있어?",
        # corr = -0.95 by construction; the answer should cite the coefficient.
        "expect_values": ["-0.95"],
        "expect_tools": ["correlate"],
    },
]
