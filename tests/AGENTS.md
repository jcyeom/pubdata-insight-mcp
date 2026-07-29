<!-- Parent: ../AGENTS.md -->
<!-- Generated: 2026-07-20 | Updated: 2026-07-20 -->

# tests

## Purpose
pytest 스위트. **Ollama와 네트워크 없이 전부 통과**하도록 설계된 것이 핵심 성질입니다. LLM에 의존하는
품질 검증은 여기가 아니라 `pubdata-eval`이 담당하고, 이 스위트는 SQL 가드·적재 파이프라인·관측성·
eval 채점 로직 같은 결정론적 부분만 다룹니다.

## Key Files

| File | Description |
|------|-------------|
| `test_safe_sql.py` | read-only SQL 가드. LIMIT 부착/래핑, WITH 허용, 금칙문 7종 파라미터화 거부, 스택 쿼리 거부, `EXPLAIN` 거부, 빈 쿼리 거부 |
| `test_pipeline.py` | ingest → store → query 전 구간. 지역별 적재 idempotency(재적재 후 4행 유지), 지역 간 가격 차등, 문서화된 컬럼 존재, weather↔air_quality 음의 상관(n=56, corr < -0.8) |
| `test_observability_eval.py` | 트레이스 기록/조회 왕복(최신순), 파일 부재 처리, `_norm` 콤마 무시, `_score`의 pass·값누락·툴에러·`allow_error` 분기 |

## For AI Agents

### Working In This Directory
- **테스트는 네트워크와 LLM에 의존하면 안 됩니다.** 새 테스트가 Ollama나 data.go.kr을 필요로 한다면
  잘못된 위치입니다 — eval 하네스로 옮기세요.
- 격리는 `monkeypatch.setattr(settings, ...)` 패턴으로 합니다. `settings`가 모듈 싱글턴이라
  fixture에서 필드를 덮어쓰면 전 계층이 그 값을 봅니다:
  ```python
  monkeypatch.setattr(settings, "duckdb_path", tmp_path / "test.duckdb")
  monkeypatch.setattr(settings, "data_go_kr_key", "")  # mock 경로 강제
  ```
  실제 `data/pubdata.duckdb`를 건드리는 테스트를 절대 쓰지 마세요.
- **기대 숫자는 mock 커넥터의 결정론성에 의존합니다** (예: 지역당 2개 단지 × 2개 지역 = 4행,
  28일 × 2지역 = 56행). `ingest/`의 mock 생성식을 바꾸면 여기 상수도 갱신해야 합니다.
- `sanitize()`를 거쳐 쿼리를 실행하는 것이 관례입니다 (`run_query(sanitize(sql, 10), 10)`) —
  프로덕션 경로와 동일한 흐름을 검증하기 위함입니다.
- 상관계수처럼 부동소수 결과는 정확값 대신 부등식으로 검증하세요 (`assert corr < -0.8`).

### Testing Requirements
```bash
uv run pytest                                                   # 전체
uv run pytest tests/test_safe_sql.py                            # 파일 단위
uv run pytest tests/test_safe_sql.py::test_stacked_statements_rejected  # 단일
```
- `pyproject.toml`이 `asyncio_mode = "auto"`를 설정하므로 `async def` 테스트에 데코레이터가 불필요합니다.
- `testpaths = ["tests"]` — 테스트는 반드시 이 디렉터리에 둡니다.
- 현재 `web/`(FastAPI 엔드포인트)와 `host/`(에이전트 루프)에는 커버리지가 없습니다. 웹 엔드포인트는
  `fastapi.testclient.TestClient`로 추가할 수 있습니다 (`/api/ask`는 Ollama 의존이라 제외).

### Common Patterns
- fixture는 `tmp_path` + `monkeypatch`를 받아 임시 경로를 주입하고 그 경로를 반환합니다.
- 여러 입력에 같은 기대를 적용할 때는 `@pytest.mark.parametrize` (금칙문 목록 참고).
- 예외 검증은 `with pytest.raises(UnsafeSQLError):`.

## Dependencies

### Internal
- `pubdata_mcp.server.safe_sql`, `pubdata_mcp.store`, `pubdata_mcp.ingest`,
  `pubdata_mcp.observability`, `pubdata_mcp.eval.run`, `pubdata_mcp.config`

### External
- `pytest>=8`, `pytest-asyncio>=0.23` (`uv sync --extra dev`로 설치)

<!-- MANUAL: -->
