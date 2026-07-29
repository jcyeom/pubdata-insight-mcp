<!-- Parent: ../AGENTS.md -->
<!-- Generated: 2026-07-20 | Updated: 2026-07-20 -->

# host

## Purpose
MCP 호스트 계층. MCP 서버를 subprocess로 띄워 stdio로 연결하고, MCP 툴 정의를 Ollama function-tool
스키마로 변환한 뒤, 모델이 최종 답변을 낼 때까지 툴콜 루프를 돕니다. 이 계층이 반환하는 `trace`
구조는 웹 UI·관측성·eval이 모두 공유하는 공통 데이터 구조입니다.

## Key Files

| File | Description |
|------|-------------|
| `__init__.py` | 패키지 docstring만 |
| `agent.py` | `SYSTEM_PROMPT`, `_mcp_tools_to_ollama` (스키마 변환), `_tool_result_text` (CallToolResult 평탄화), `async run(question, max_steps=8)` (툴콜 루프), `main()` (CLI 엔트리) |

## For AI Agents

### Working In This Directory

**`run()`의 반환 스키마는 공개 계약입니다.**
`{answer, model, tools, steps, elapsed_ms, trace}` 이며 각 trace 항목은
`{step, tool, args, error, result_preview, elapsed_ms}` 입니다. 이 형태를 바꾸면 다음이 모두 깨집니다:
- `web/app.py`의 `POST /api/ask` 응답
- `observability.record_run` (`trace[].tool`, `trace[].error`를 읽음)
- `eval/run.py`의 `_score` (`trace`에서 호출된 툴 집합과 에러 여부를 추출)
- `frontend/src/types.ts`의 `AskResult` / `TraceEntry` 타입

- **`temperature=0`은 재현성을 위한 의도적 설정입니다.** 소형 로컬 모델의 툴 선택 신뢰도를 크게
  높이고 eval 결과를 결정론적으로 만듭니다. 바꾸지 마세요.
- **`SYSTEM_PROMPT`는 정확도의 핵심 레버**입니다. 4개 규칙(① list_datasets→describe_schema로 실제
  스키마 확인, 컬럼명 임의 생성 금지 ② 집계는 price_stats·데이터셋 간 관계는 correlate ③ 모든
  숫자는 툴 결과에서 verbatim, 추정 금지 ④ 가격 단위 만원·한국어 간결 답변)이 서로 맞물려 있습니다.
  프롬프트를 수정하면 반드시 `uv run pubdata-eval`로 회귀를 확인하세요.
- 서버는 `sys.executable -m pubdata_mcp.server.app`로 기동합니다 — `uv run`이 아니라 **현재 인터프리터**를
  쓰므로 가상환경이 그대로 상속됩니다. 이 방식을 유지하세요.
- `max_steps=8`은 무한 툴콜 루프 방지 장치입니다. 소진되면
  `"(stopped: reached max tool-calling steps)"`가 답변으로 남습니다.
- 툴 호출 실패는 예외를 밖으로 던지지 않고 `trace` 항목의 `error: True`와 `"tool error: ..."`
  내용으로 기록한 뒤 모델에게 되돌려 줍니다 — 모델이 스스로 재시도할 수 있게 하기 위함입니다.
- Ollama의 `arguments`가 문자열로 올 수 있어 `json.loads` 폴백이 있습니다 (파싱 실패 시 `{}`).
- `result_preview`는 800자로 잘립니다. 늘리면 트레이스 로그와 UI 페이로드가 함께 커집니다.
- `run()`은 마지막에 반드시 `record_run(question, result)`를 호출합니다 — 관측성 훅을 제거하지 마세요.

### Testing Requirements
- 이 모듈은 **Ollama가 있어야** 동작하므로 pytest 스위트에 직접 커버리지가 없습니다.
- 검증 수단은 `uv run pubdata-eval` (골든 케이스 4종) 과 `uv run pubdata-agent "질문"` 수동 실행입니다.
- 툴콜 미지원 모델(`gemma3`, 구 `llama3`)로는 동작하지 않습니다. `qwen2.5:7b` 등을 사용하세요.

### Common Patterns
- `async with stdio_client(...) as (read, write)` → `async with ClientSession(...)` → `session.initialize()`
  → `session.list_tools()` 순서의 MCP 클라이언트 표준 흐름.
- `perf_counter()`로 전체/툴별 소요시간을 측정해 밀리초로 반올림.
- 진행 상황은 `rich` Console로 stderr가 아닌 콘솔에 출력합니다 (호스트 프로세스이므로 stdout 사용 무방).

## Dependencies

### Internal
- `..config` — `settings.ollama_host`, `ollama_model`
- `..observability` — `record_run`
- `..server.app` — subprocess로만 접근 (직접 임포트하지 않음)
- 소비자: `..web.app` (`run as run_agent`), `..eval.run`

### External
- `ollama` — `AsyncClient.chat(tools=...)`
- `mcp` — `ClientSession`, `StdioServerParameters`, `mcp.client.stdio.stdio_client`
- `rich`

<!-- MANUAL: -->
