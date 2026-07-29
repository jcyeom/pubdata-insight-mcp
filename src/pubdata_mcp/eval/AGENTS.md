<!-- Parent: ../AGENTS.md -->
<!-- Generated: 2026-07-20 | Updated: 2026-07-20 -->

# eval

## Purpose
에이전트 품질 회귀 검증 하네스. 결정론적 mock 데이터에서 유도한 골든 케이스를 실제 에이전트로 돌려
3축(answer-correctness / tool-trajectory / error-free)으로 채점하고, 표를 출력한 뒤
`data/eval_report.json`을 씁니다. 하나라도 실패하면 exit 1이라 CI에 그대로 연결됩니다.

## Key Files

| File | Description |
|------|-------------|
| `__init__.py` | 패키지 docstring만 |
| `cases.py` | `CASES` 리스트. 각 케이스: `id`, `question`, `expect_values`, `expect_tools`, 선택적 `allow_error` |
| `run.py` | `_norm` (콤마/공백 제거), `_seed_if_empty` (마트 비면 mock 시드), `_score` (채점), `_run_all`, `main()` (rich 표 + JSON 리포트 + exit code) |

## Scoring Dimensions

| 축 | 판정 방식 |
|----|-----------|
| answer-correctness | `expect_values`의 각 문자열이 정규화된 답변에 substring으로 존재하는가 (`166,556` == `166556`) |
| tool-trajectory | `expect_tools`의 모든 툴이 trace에서 호출됐는가 |
| error-free | trace에 `error: True` 항목이 없는가 (`allow_error: True`면 면제) |

## For AI Agents

### Working In This Directory
- **`cases.py`의 기대 숫자는 mock 커넥터에서 직접 유도된 값입니다.**
  `166556`/`113092`는 `ingest/apt_trade.py`의 `_mock_rows` 가격 공식(면적 × 1500 + i × 3000 +
  월 × 100, 지역 계수 적용)에서, `-0.95`는 `weather`/`air_quality`가 공유하는 풍속 파형에서 나옵니다.
  **mock 생성식을 바꾸면 여기 기대값도 반드시 재계산**해야 합니다.
- 실 API 키를 쓰면 숫자 기대값은 더 이상 맞지 않습니다 — 그 경우 기대값을 재생성하거나 mock 모드로
  eval을 돌리세요.
- 케이스를 추가할 때는 **답변 텍스트가 아니라 숫자/툴 궤적을 검증**하세요. LLM 문장 표현은
  모델·버전에 따라 흔들리지만 툴 결과에서 온 숫자는 안정적입니다. `list_datasets` 케이스가
  데이터셋 제목(`실거래가`) 같은 안정적 문자열을 쓰는 것도 같은 이유입니다.
- `_seed_if_empty`는 `apt_trade`/`weather`/`air_quality` 세 테이블이 모두 있을 때만 시드를
  건너뜁니다. 데이터셋을 추가하면 이 집합도 갱신하세요.
- 시드는 3개 지역(`11680`/`11650`/`11440`), `deal_ym="202406"` 고정입니다 — 기대 숫자가 이 조합에
  묶여 있습니다.
- 리포트 스키마 `{model, passed, total, cases[]}`는 `/api/eval`과 `frontend/src/types.ts`의
  `EvalReport`가 그대로 소비합니다. 필드를 바꾸면 세 곳을 함께 수정하세요.
- `main()`의 `sys.exit(0 if passed == total else 1)`은 CI 계약입니다. 제거하지 마세요.

### Testing Requirements
- **채점 로직 자체는 `tests/test_observability_eval.py`가 LLM 없이 단위 테스트**합니다
  (`_norm`, `_score`의 pass/fail/에러 허용 분기). `_score` 시그니처를 바꾸면 이 테스트를 갱신하세요.
- 전체 실행(`uv run pubdata-eval`)은 **Ollama가 필요**합니다. `SYSTEM_PROMPT`·툴 스키마·mock 데이터를
  건드린 뒤에는 반드시 한 번 돌리세요.

### Common Patterns
- 채점은 "무엇이 빠졌는가"를 리스트로 남깁니다 (`missing_values`, `missing_tools`) — 실패 원인이
  표와 리포트에 그대로 드러나게 하기 위함입니다.
- 케이스는 순차 실행됩니다 (병렬 아님) — 로컬 단일 Ollama 인스턴스를 가정.

## Dependencies

### Internal
- `..host.agent` — `run as run_agent` (실제 에이전트 실행)
- `..ingest` — `CONNECTORS` (시드용)
- `..store` — `list_tables`, `load_rows`
- `..config` — `settings.ollama_model`, `duckdb_path`, `ensure_dirs()`
- 소비자: `..web.app`의 `GET /api/eval` (리포트 파일 경유)

### External
- `rich` — 결과 표 출력

<!-- MANUAL: -->
