# 주석 한글화 및 최종 동작 점검 (2026-07-29)

기준 커밋: `ec0df2b` · 대상: 저장소 전체의 주석·독스트링

프로젝트 전체의 영문 주석과 독스트링을 한국어로 옮기고, 실행 코드가 변하지 않았음을 기계적으로
증명한 뒤, 유닛 테스트를 넘어 실제 파이프라인까지 태워 확인한 기록이다.

## 1. 변경 범위

| 구분 | 파일 수 | 비고 |
|---|---|---|
| Python (`src/`) | 23 | 커넥터·스토어·MCP 서버·호스트·웹·eval 전 계층 |
| Python (`tests/`) | 12 | 회귀 테스트 독스트링의 배경 설명 포함 |
| TypeScript (`frontend/src/`) | 9 | 뷰·타입 계약·테스트 |
| 문서 (`CLAUDE.md`, `AGENTS.md`) | 2 | 규약 명문화 |

합계 46개 파일, 480 삽입 / 456 삭제. 삽입과 삭제가 거의 같은 것은 줄 단위 치환만 일어났다는 뜻이다.

## 2. 번역 규칙

- 평서형 기술문("~한다", "~이다"). 존댓말·이모지·아이콘 없음.
- 기술 용어와 코드 식별자는 영문 유지: `read-only`, `idempotent`, `partition`, `Protocol`,
  `threadpool`, `stacked statement`, `partition_col`, `sigungu` 등. 억지 번역은 오히려 검색성을 해친다.
- **요약 금지.** 원문이 설명하는 근거·경고를 그대로 옮긴다. 특히 회귀 테스트 독스트링의
  "과거에 무엇이 뚫렸는가" 서술은 이 저장소에서 가장 값진 주석이므로 손실 없이 보존했다.

### 번역하지 않은 것

주석처럼 보이지만 실제로는 **동작에 영향을 주는 값**이라 손대지 않았다.

| 대상 | 이유 |
|---|---|
| `host/agent.py`의 `SYSTEM_PROMPT` | LLM에 전달되는 프롬프트. 문자열 리터럴이지 주석이 아니다 |
| `UnsafeSQLError(...)`의 에러 메시지 | MCP 툴이 에이전트에게 돌려주는 값이고 테스트가 참조한다 |
| `eval/cases.py`의 `CASES` | 채점 기준값 |
| `Dataset`의 `title`/`description`/`columns` | MCP 카탈로그로 노출된다 (이미 한국어) |
| `web/app.py`의 `_HINT_HTML` | UI 문자열 (이미 한국어) |
| `types.ts`의 `// GET /api/... ← module.py:func` | 산문이 아니라 출처 참조 표기 |
| `vite-env.d.ts`의 `/// <reference ... />` | 주석이 아니라 컴파일러 지시자 |

### 예외 처리: MCP 툴 독스트링

`@mcp.tool()`이 붙은 함수의 독스트링은 `_mcp_tools_to_ollama`를 거쳐 **그대로 LLM에게 전달되는
툴 설명**이다. 한국어로 옮기되 테이블·컬럼·툴 이름은 영문 그대로 두었다. 모델이 잡는 앵커
토큰이기 때문이다. 실제 MCP 라운드트립으로 전달 결과를 확인했다.

```
--- correlate ---
두 데이터셋에 걸친 두 숫자 컬럼 간 Pearson 상관을 구한다.

    두 테이블을 공유 키(obs_date 및/또는 region_code)로 조인해 corr(col_a, col_b)와
    조인된 표본 크기를 반환한다. 예: weather.avg_wind_ms와 air_quality.pm10을 correlate하면
    바람이 센 날에 공기가 더 깨끗한지 볼 수 있다.
```

## 3. 실행 코드 불변 증명

"주석만 고쳤다"는 주장은 눈으로 확인할 규모가 아니었다(46개 파일). 대신 기계적으로 증명했다.

각 Python 파일의 변경 전(`git show HEAD:<path>`)과 변경 후를 `ast.parse`로 파싱하고, 모든
독스트링 노드를 제거한 뒤 `ast.dump()` 결과를 비교했다. 주석은 애초에 AST에 남지 않으므로,
두 덤프가 같다면 실행 의미가 동일하다는 뜻이다.

```
검사 35개 | 변경 없음 0 | 주석만 변경(AST 동일) 35 | 문제 0
```

35개 Python 파일 전부 AST가 일치했다. 식별자·리터럴·제어흐름·타입 주석 어느 것도 바뀌지 않았다.

TypeScript는 AST 비교 대신 `tsc --noEmit`(exit 0)과 vitest 28건 통과로 확인했다.

## 4. 최종 동작 점검

### 4.1 테스트·빌드

| 항목 | 명령 | 결과 |
|---|---|---|
| Python | `.venv/bin/python -m pytest -q` | 121 passed |
| 타입체크 | `cd frontend && npx tsc --noEmit` | exit 0 |
| 프론트 테스트 | `cd frontend && npx vitest run` | 28 passed (5 files) |
| 프론트 빌드 | `cd frontend && npm run build` | 성공 (148.62 kB, gzip 48.11 kB) |

### 4.2 실제 파이프라인 스모크 (22항목 전부 통과)

유닛 테스트는 모듈을 직접 import한다. 그것과 별개로 **콘솔 스크립트와 MCP 서버 subprocess를
실제로 띄워** 임시 DuckDB(`PUBDATA_DUCKDB_PATH`)에 대고 확인했다.

**ingest** — `pubdata-ingest`로 `apt_trade`/`weather`/`air_quality` 3종 적재 (mock 폴백 경로).

**MCP stdio 라운드트립** — 서버를 subprocess로 띄우고 프로토콜로 통신:

- 툴 5개 등록, 리소스 `pubdata://catalog` 등록
- `list_datasets`, `describe_schema`, `price_stats` 정상 응답
- `correlate(weather.avg_wind_ms, air_quality.pm10)` → `correlation: -0.9505, n: 28`
  — eval 기대값 `-0.95`와 일치하므로 데이터 경로가 온전하다는 증거
- SQL 가드 4종 실동작 확인:

| 입력 | 결과 |
|---|---|
| `DROP TABLE apt_trade` | `rejected: only SELECT / WITH queries are allowed` |
| `SELECT $$a'b$$ AS z ; CREATE TABLE evil ...` | `rejected: multiple statements are not allowed` |
| `SELECT * FROM read_csv('/etc/hosts')` | `rejected: file-access function is not allowed: read_csv` |
| `SELECT $$a--b$$ AS c` | 통과 — `a--b` 그대로 반환 (리터럴 보존) |

**웹 API** — FastAPI 실제 라우팅으로 `/api/health`, `/api/datasets`, `/api/datasets/{t}/schema`,
`/api/catalog`, `/api/eval`, `/api/traces`, `/`(SPA) 전부 확인.

### 4.3 검증하지 못한 것

**Ollama가 실행 중이 아니어서 다음 두 경로는 이 환경에서 검증할 수 없었다.**

- `uv run pubdata-agent "질문"` — 실제 툴콜 루프
- `uv run pubdata-eval` — 골든 eval 3축 채점

MCP 툴 독스트링을 한국어로 바꾼 것이 소형 모델(`qwen2.5:7b`)의 툴 선택에 어떤 영향을 주는지는
**실측되지 않았다.** 식별자를 영문으로 보존해 위험을 줄였고 MCP 계층까지는 전달 내용을 확인했지만,
모델의 실제 선택 정확도는 별개 문제다. Ollama를 띄울 수 있는 환경에서 `uv run pubdata-eval`을
한 번 돌려 4개 케이스가 모두 통과하는지 확인하는 것을 권한다. 회귀가 있다면 tool-trajectory 축이
먼저 깨질 것이다.

## 5. 후속 규약

재발 방지를 위해 규약을 두 곳에 명문화했다.

- `CLAUDE.md`의 Conventions 절 — 문체, 식별자 유지 원칙, 번역 금지 대상 목록, MCP 툴 독스트링 예외
- `AGENTS.md`의 Common Patterns 절 — 요약과 `CLAUDE.md` 참조

같은 작업에서 `AGENTS.md`의 부정확한 서술 하나도 고쳤다. `pubdata-eval`을 "CI 연동 대상"이라
적고 있었으나 실제로는 Ollama 의존 때문에 CI에서 제외되며, `tests/test_eval_contract.py`가
오프라인 대역으로 골든값을 고정한다.
