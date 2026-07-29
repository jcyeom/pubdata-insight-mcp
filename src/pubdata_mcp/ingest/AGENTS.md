<!-- Parent: ../AGENTS.md -->
<!-- Generated: 2026-07-20 | Updated: 2026-07-20 -->

# ingest

## Purpose
공공데이터 소스에서 행을 가져와 flat dict 스키마로 정규화하는 커넥터 계층. 각 커넥터는 `Connector`
ABC를 구현하고 자신의 테이블 메타데이터를 `Dataset`으로 선언합니다. `__init__.py`의 `CONNECTORS`
레지스트리가 **데이터셋 이름 → 커넥터 매핑의 단일 소스**이며, CLI·MCP 서버 툴·카탈로그·eval 시드가
모두 이 레지스트리를 참조합니다.

## Key Files

| File | Description |
|------|-------------|
| `__init__.py` | `CONNECTORS: dict[str, Connector]` 레지스트리 (`apt_trade`/`weather`/`air_quality`) + 공개 심볼 재수출 |
| `base.py` | `Dataset` 데이터클래스 (`name`, `title`, `description`, `columns: dict[str,str]`, `partition_col`) 와 `Connector` ABC (`dataset` 클래스 속성 + `fetch(**params) -> list[dict]`) |
| `apt_trade.py` | 국토교통부 아파트 매매 실거래가. **유일하게 실 API를 지원**하는 커넥터 (`RTMSDataSvcAptTradeDev`, XML 파싱). 키가 없으면 `_mock_rows`로 폴백 |
| `weather.py` | 일별 기상 관측 (기온·강수·풍속). 현재 **mock 전용** — `math.sin` 기반 28일 결정론적 시계열 |
| `air_quality.py` | 일별 대기질 (PM10·PM2.5·O3). 현재 **mock 전용** — weather와 **동일한 풍속 파형**을 쓰고 PM10을 풍속에 반비례시킴 |

## For AI Agents

### Working In This Directory
- **새 데이터셋 추가 = 커넥터 작성 + `__init__.py`의 `CONNECTORS`에 등록.** 등록하지 않으면 CLI
  `choices`, 카탈로그, `list_datasets` 툴 어디에도 나타나지 않습니다.
- `Dataset.columns`의 키 집합이 **곧 DuckDB 테이블 스키마**입니다 (`store.load_rows`가 이 키만
  INSERT). `fetch`가 반환하는 dict의 키를 `columns`와 반드시 일치시키세요. 컬럼 설명은
  `describe_schema` 툴을 통해 그대로 LLM에게 전달되므로 정확하게 쓰세요.
- `partition_col`은 idempotent 재적재의 기준입니다. 지역별로 나눠 적재하는 데이터셋이면
  `region_code`를 지정하세요. `None`이면 매 적재마다 테이블이 통째로 교체됩니다.
- **mock 데이터는 결정론적이어야 합니다.** `random`을 쓰지 마세요 — `eval/cases.py`의 기대 숫자
  (`166556`, `113092`, 상관계수 `-0.95`)가 이 mock 값에서 직접 유도됩니다. mock 생성식을 바꾸면
  eval 케이스의 기대값도 함께 갱신해야 합니다.
- **`weather`와 `air_quality`의 `(obs_date, region_code)` 공유 키는 계약입니다.** `correlate` 툴의
  조인이 여기에 의존합니다. 두 커넥터의 `DAYS = 28`과 `REGION_NAMES`도 정렬 상태를 유지하세요.
- `air_quality._mock_series`의 `wind` 식은 `weather._mock_series`의 것과 의도적으로 동일합니다.
  한쪽만 바꾸면 음의 상관관계 데모가 깨집니다.

### Testing Requirements
- `tests/test_pipeline.py` — mock 경로만 사용 (`monkeypatch`로 `data_go_kr_key=""` 강제).
  지역별 적재 idempotency, 가격 차등, 문서화된 컬럼 존재, weather↔air_quality 음의 상관을 검증.
- 실 API 경로(`_fetch_api`)는 자동 테스트가 없습니다. 수정 시 실제 키로 수동 확인이 필요합니다.
- 커넥터를 추가/변경하면 `uv run pubdata-eval`도 돌려 에이전트 궤적이 깨지지 않는지 확인하세요.

### Common Patterns
- 모듈 레벨에 `DATASET = Dataset(...)`을 선언하고 커넥터 클래스가 `dataset = DATASET`으로 참조.
- `fetch`는 `(region_code, deal_ym, **_)` 시그니처를 공통으로 받습니다 (`**_`로 여분 인자 흡수).
  `scripts_entry.ingest_main`이 모든 커넥터에 동일한 인자를 넘기기 때문입니다.
- XML 파싱은 `_text(node, tag, default)` 헬퍼로 None-safe하게 처리.
- 실 API 응답의 `resultCode`가 `00`/`000`이 아니면 `RuntimeError`를 던집니다.

## Dependencies

### Internal
- `..config` — `settings.data_go_kr_key` (mock/API 분기)
- 소비자: `..store` (Dataset), `..catalog`, `..scripts_entry`, `..eval.run`

### External
- `httpx` — data.go.kr HTTP 호출 (apt_trade만)
- `xml.etree.ElementTree`, `math` — 표준 라이브러리

<!-- MANUAL: -->
