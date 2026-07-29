<!-- Parent: ../AGENTS.md -->
<!-- Generated: 2026-07-20 | Updated: 2026-07-20 -->

# frontend/src

## Purpose
SPA 소스. 앱 셸(`App.jsx`)이 탭 상태만 들고 활성 뷰를 렌더링하고, 각 뷰가 자신의 데이터 페칭과
로딩·에러 상태를 스스로 관리합니다. 전역 상태나 컨텍스트가 없는 것이 의도된 구조입니다.

## Key Files

| File | Description |
|------|-------------|
| `main.jsx` | React 진입점. `StrictMode`로 `App`을 `#root`에 마운트하고 `styles.css` 로드 |
| `App.jsx` | 앱 셸. `TABS` 배열(`qa`/`catalog`/`eval` + label + Component)과 `useState` 탭 전환, 헤더·탭 네비게이션 |
| `api.js` | `getJSON(path)` / `postJSON(path, body)` fetch 래퍼. 공통 `handle()`이 `!res.ok`일 때 본문을 읽어 `HTTP {status}: {detail}` 에러를 던짐 |
| `types.ts` | **API 응답 타입의 단일 소스.** 각 타입에 대응 백엔드 위치를 주석으로 명시. 유니온 분기용 `isSchemaOk` 타입가드 포함 |
| `styles.css` | 전체 스타일 (285줄). `color-scheme: light dark`, CSS 변수(`--accent`/`--muted`/`--border`/`--err`), `max-width: 860px` 중앙 정렬 |
| `vite-env.d.ts` | `vite/client` 타입 참조 |

## Subdirectories

| Directory | Purpose |
|-----------|---------|
| `views/` | 탭별 뷰 컴포넌트 (see `views/AGENTS.md`) |

## For AI Agents

### Working In This Directory
- **`types.ts`가 백엔드 계약의 단일 소스입니다.** 백엔드 응답 형태가 바뀌면 **여기를 먼저** 고치고
  뷰를 맞추세요. 각 타입 위 주석(`← catalog.py:list_datasets` 등)이 대응 위치를 가리키니
  유지하세요. 대응 백엔드는:
  - `Health` ← `web/app.py:health`
  - `DatasetInfo` ← `catalog.py:list_datasets`
  - `SchemaColumn`/`SchemaOk`/`ApiError` ← `catalog.py:describe_schema`
  - `TraceEntry`/`AskResult` ← `host/agent.py:run`
  - `EvalCase`/`EvalReport` ← `eval/run.py` 리포트 스키마
- 백엔드가 **에러를 페이로드 안의 필드로 표현**하므로(`{error}`, `{available:false}`) 유니온 타입과
  타입가드로 분기하세요. `isSchemaOk` 패턴을 따라가면 됩니다.
- 모든 네트워크 호출은 `api.js`를 경유합니다. 뷰에서 `fetch`를 직접 부르지 마세요 — 에러 정규화가
  한 곳에 모여 있어야 합니다.
- 경로는 항상 상대경로 `/api/...` (dev 프록시 + 프로덕션 동일 오리진 서빙 양쪽에서 동작).
- 탭을 추가하려면 `views/`에 컴포넌트를 만들고 `App.jsx`의 `TABS` 배열에 한 줄 추가하면 끝입니다.
  `App.jsx`에 뷰별 로직을 넣지 마세요.
- 스타일은 `styles.css` 한 파일에만 추가합니다. CSS-in-JS나 CSS 모듈을 도입하지 마세요.
  기존 CSS 변수와 클래스(`.answer`, `.meta`, `.trace`, `.error`)를 재사용하세요.
- `App.jsx`의 `TABS.find(...)`에는 폴백이 없습니다 — `tab` 상태에 `TABS`에 없는 id를 넣으면
  런타임에 터집니다.

### Testing Requirements
- 현재 자동 테스트가 없습니다 (`vitest`는 설치돼 있으나 테스트 파일과 setup 파일 부재 —
  상위 `../AGENTS.md`의 상태 주의 참고).
- 검증은 `npm run build`(타입체크 포함) + 백엔드를 띄운 상태의 수동 확인입니다.
- 테스트를 도입한다면 `docs/frontend-design.md`의 모듈별 검증 설계를 출발점으로 삼으세요.

### Common Patterns
- 뷰마다 `useState`로 `data | null`, `error | null`, `loading`을 들고
  `if (error) ... if (!data) 로딩...` 순서로 조기 반환.
- 확장자를 포함해 임포트 (`./App.jsx`, `../api.js`).
- UI 문자열은 한국어, 로딩 표시는 `불러오는 중…`으로 통일.

## Dependencies

### Internal
- `src/pubdata_mcp/web/app.py` — 소비하는 API 엔드포인트 정의처

### External
- `react` 18 (hooks만 사용)

<!-- MANUAL: -->
