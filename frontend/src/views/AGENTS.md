<!-- Parent: ../AGENTS.md -->
<!-- Generated: 2026-07-20 | Updated: 2026-07-20 -->

# views

## Purpose
탭별 최상위 뷰 컴포넌트. `App.jsx`의 `TABS` 배열이 각 파일의 default export를 직접 렌더링합니다.
각 뷰는 props 없이 자체적으로 데이터를 페칭하고 로딩·에러·빈 상태를 스스로 처리하는 독립 단위입니다.

## Key Files

| File | Description |
|------|-------------|
| `QaView.jsx` | 질의응답 탭. 질문 입력 폼 + `EXAMPLES` 2개 예시 버튼 → `POST /api/ask` → 답변과 툴 호출 트레이스(툴명·인자·결과·소요시간) 표시 |
| `CatalogView.jsx` | 카탈로그 탭. `GET /api/datasets` 목록 + 항목 클릭 시 `GET /api/datasets/{name}/schema` 아코디언 토글, `GET /api/catalog` 원문 텍스트 접기/펼치기 |
| `EvalView.jsx` | Eval 탭. `GET /api/eval` → `available:false`면 `uv run pubdata-eval` 안내, 아니면 `passed/total`과 케이스별 결과 표(`notes()`가 missing values/tools/에러를 한 줄로 합침) |

## For AI Agents

### Working In This Directory
- **뷰는 props를 받지 않습니다.** `App.jsx`가 `<Active />`로 인자 없이 렌더링하므로 새 뷰도
  자급자족 구조를 유지하세요.
- 데이터 페칭은 `../api.js`의 `getJSON`/`postJSON`만 사용합니다. `fetch` 직접 호출 금지.
- 백엔드가 에러를 HTTP 상태가 아닌 **페이로드 필드**로 돌려주는 경우를 반드시 분기하세요:
  - `CatalogView`: 스키마 응답이 `{columns}` 또는 `{error}`
  - `EvalView`: `{available:false}` — 이걸 에러로 취급하지 말고 안내 문구를 띄우는 정상 경로입니다
- `QaView`의 `ask()`는 `loading` 중 재진입을 막고(`if (!query || loading) return`), 예시 버튼과
  폼 제출이 같은 함수를 공유합니다. 이 가드를 제거하지 마세요 — 에이전트 실행은 수 초가 걸립니다.
- `CatalogView.openSchema`는 같은 항목을 다시 클릭하면 닫히는 토글입니다. 스키마는 열 때마다
  재요청합니다(캐시 없음) — 데이터셋 적재 상태가 바뀔 수 있으므로 의도된 동작입니다.
- 에러는 `setError(String(e))` 후 `<div className="answer error">`로 표시하는 것이 관례입니다.
- 새 클래스명을 만들기 전에 `../styles.css`의 기존 클래스(`.answer`, `.error`, `.meta`, `.trace`,
  `.tab`, `.ask-form`, `.eval-table`)를 먼저 확인하세요.
- 응답 필드를 읽을 때는 `../types.ts`의 해당 타입을 근거로 삼으세요. 타입에 없는 필드를 추측해서
  읽지 마세요 — 백엔드에 실제로 없을 수 있습니다.

### Testing Requirements
- 자동 테스트 없음. `npm run build` + 백엔드 실행 상태에서 세 탭을 모두 눌러 확인하세요.
- `QaView`는 **Ollama가 떠 있어야** 동작합니다. `CatalogView`/`EvalView`는 백엔드만 있으면 됩니다
  (Eval은 `pubdata-eval`을 한 번 돌려야 리포트가 생깁니다).

### Common Patterns
- `useEffect(() => { getJSON(path).then(setState).catch(e => setError(String(e))) }, [])`로 초기 로드.
- 부수적 데이터(예: `CatalogView`의 카탈로그 원문)는 `.catch(() => {})`로 실패를 삼켜 주 화면을
  막지 않습니다.
- 조기 반환 순서: `error` → `!data`(로딩) → 정상 렌더.

## Dependencies

### Internal
- `../api.js` — `getJSON` / `postJSON`
- `../types.ts` — 응답 형태의 근거
- `../styles.css` — 클래스명
- `../App.jsx` — 이 뷰들의 유일한 소비자

### External
- `react` (`useState`, `useEffect`)

<!-- MANUAL: -->
