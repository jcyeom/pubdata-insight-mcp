# 프론트엔드 세부 설계 & 모듈별 검증 설계

> 상태: **구현 완료**. 언어는 **TypeScript로 확정**되어 마이그레이션됨. 이 문서의 검증 케이스
> (C1-C5, W1-W9, A1-A4, AP1-2, Q1-7, K1-7, E1-6)는 `tests/test_catalog.py`, `tests/test_web_api.py`,
> `frontend/src/**/*.test.tsx`로 구현되어 통과한다(backend 38 pytest · frontend 26 vitest · tsc/build 클린).

## 0. 목적 / 범위

현재 `frontend/`는 순수 JS(JSX)이고 프론트 테스트가 없다. 이 문서는:

1. 프론트엔드를 **TypeScript로 확정**하고 세부 설계(타입 계약·컴포넌트 계약·마이그레이션 범위)를 확정한다.
2. 백엔드에 새로 추가된 모듈(`catalog.py`, 웹 엔드포인트)까지 포함해 **모듈별 검증 설계**(도구·전략·
   케이스)를 명세한다.

원칙은 기존 결정과 동일: **기능 우선 · 의존성 최소**. TS는 타입 안전만 얻고 런타임 의존성은 늘리지 않는다.

---

## 1. 언어 확정: TypeScript

### 1.1 근거
- API 응답(datasets/schema/trace/eval)은 필드가 많고 형태가 갈린다(예: schema는 `{columns}` 또는
  `{error}`, eval은 `available` 분기). **타입으로 계약을 고정**하면 뷰 렌더 시 오필드/오타를 컴파일
  타임에 잡는다.
- 백엔드 포트폴리오 맥락에서 **타입 규율**을 보여주는 이점.
- Vite는 esbuild로 `.ts/.tsx`를 추가 설정 없이 트랜스파일한다 → 런타임/번들 의존성 증가 없음.

### 1.2 마이그레이션 범위 (`.jsx`→`.tsx`, `.js`→`.ts`)

| 현재 | 변경 후 | 비고 |
|------|---------|------|
| `src/main.jsx` | `src/main.tsx` | `document.getElementById('root')!` non-null |
| `src/App.jsx` | `src/App.tsx` | 탭 id 유니온 타입화 |
| `src/api.js` | `src/api.ts` | 제네릭 `getJSON<T>` / `postJSON<TReq,TRes>` |
| `src/views/*.jsx` | `src/views/*.tsx` | props/state 타입 지정 |
| (신규) | `src/types.ts` | **API 응답 타입 단일 소스** |
| `index.html` | 그대로 | `src/main.tsx`로 스크립트 경로만 변경 |
| (신규) | `tsconfig.json`, `tsconfig.node.json` | 아래 1.3 |
| (신규) | `src/vite-env.d.ts` | `/// <reference types="vite/client" />` |

### 1.3 설정 변경
- **`package.json`** devDependencies 추가: `typescript`, `@types/react`, `@types/react-dom`.
  `build` 스크립트를 `tsc --noEmit && vite build`로 (타입 오류 시 빌드 실패 → CI 게이트).
- **`tsconfig.json`** (핵심): `strict: true`, `noUnusedLocals`, `noUnusedParameters`,
  `jsx: "react-jsx"`, `moduleResolution: "bundler"`, `target: "ES2020"`, `lib: ["ES2020","DOM"]`,
  `noEmit: true`.
- **`vite.config.js` → `vite.config.ts`** (선택): dev 프록시/outDir 동일, 타입만.

### 1.4 마이그레이션 검증(수용 기준)
- `npx tsc --noEmit` 무오류
- `npm run build` 성공 + 산출물 형태 동일(`dist/index.html`, `dist/assets/*`)
- 3개 탭 런타임 동작 회귀 없음

---

## 2. 타입 계약 (`src/types.ts`) — 백엔드 응답의 단일 소스

아래 인터페이스는 **백엔드 실제 반환 형태를 그대로 반영**한다(파일:함수 근거 명시). 백엔드가 바뀌면
여기부터 고친다.

```ts
// GET /api/health  ← web/app.py:health
export interface Health { status: string; model: string; ollama: string; }

// GET /api/datasets  ← catalog.py:list_datasets
export interface DatasetInfo {
  name: string; title: string; description: string; loaded: boolean;
}

// GET /api/datasets/{table}/schema  ← catalog.py:describe_schema
export interface SchemaColumn { name: string; type: string; description: string; }
export interface SchemaOk { table: string; columns: SchemaColumn[]; }
export interface ApiError { error: string; }
export type SchemaResponse = SchemaOk | ApiError;      // 판별: 'columns' in res

// GET /api/catalog  ← web/app.py:catalog_text
export interface CatalogText { text: string; }

// POST /api/ask  ← host/agent.py:run  (trace 항목은 agent.py의 entry dict)
export interface TraceEntry {
  step: number; tool: string; args: Record<string, unknown>;
  error: boolean; result_preview: string; elapsed_ms: number;
}
export interface AskResult {
  answer: string; model: string; tools: string[];
  steps: number; elapsed_ms: number; trace: TraceEntry[];
}

// GET /api/eval  ← web/app.py:eval_report (eval/run.py 리포트 스키마)
export interface EvalCase {
  id: string; passed: boolean;
  missing_values: string[]; missing_tools: string[]; had_error: boolean;
  tools_called: string[]; elapsed_ms: number | null; answer: string;
}
export interface EvalReport {
  available: true; model: string; passed: number; total: number; cases: EvalCase[];
}
export interface EvalUnavailable { available: false; }
export type EvalResponse = EvalReport | EvalUnavailable;   // 판별: res.available
```

**타입 판별 규칙(런타임 내로잉)**
- `SchemaResponse`: `"columns" in res` → `SchemaOk`, 아니면 `ApiError`.
- `EvalResponse`: `res.available === true` → `EvalReport`.

---

## 3. 컴포넌트 세부 설계 (계약)

각 컴포넌트를 **입력(props)·상태(state)·API·렌더 상태(로딩/에러/빈값/정상)** 계약으로 고정한다.

### 3.1 `api.ts` — fetch 래퍼
```ts
export function getJSON<T>(path: string): Promise<T>;
export function postJSON<TReq, TRes>(path: string, body: TReq): Promise<TRes>;
```
- 계약: `res.ok`가 아니면 `throw new Error("HTTP {status}: {detail}")`. detail은 JSON 본문 우선,
  실패 시 `statusText`.
- 경로는 항상 상대(`/api/...`) → dev 프록시(:5173→:8000)와 prod 정적 서빙에서 동일 코드.

### 3.2 `App.tsx` — 탭 셸
- 상태: `type TabId = "qa" | "catalog" | "eval"; const [tab, setTab] = useState<TabId>("qa")`.
- props 없음. `TABS: {id: TabId; label: string; Component: React.FC}[]`.
- 렌더: 헤더 + 탭 버튼(active 표시) + 활성 뷰. 라우터 없음(상태 기반).

### 3.3 `QaView.tsx` — 질의응답
- 상태: `question: string`, `loading: boolean`, `result: AskResult | null`, `error: string | null`.
- API: `postJSON<{question: string}, AskResult>("/api/ask", …)`.
- 렌더 상태:
  - 입력 폼(제출/예시 칩 클릭 → `ask`), `loading` 중 버튼 비활성 + 안내.
  - `error` → `.answer.error`.
  - `result` → 답변 + meta(model/steps/elapsed) + trace 카드(항목별 tool/args/preview/ms,
    `error` 시 `.err`), trace 비었으면 "no tool calls".
- 가드: 빈 질문/로딩 중 재요청 무시.

### 3.4 `CatalogView.tsx` — 데이터셋 카탈로그
- 상태: `datasets: DatasetInfo[] | null`, `error`, `selected: string | null`,
  `schema: SchemaResponse | null`, `schemaLoading`, `catalogText`, `showCatalog`.
- API: mount 시 `getJSON<DatasetInfo[]>("/api/datasets")` + `getJSON<CatalogText>("/api/catalog")`;
  카드 클릭 시 `getJSON<SchemaResponse>("/api/datasets/{name}/schema")`.
- 렌더: 카탈로그 텍스트 토글, 데이터셋 카드(title/name/loaded pill/description), 카드 클릭 →
  스키마 테이블 토글. 같은 카드 재클릭 시 닫힘. `ApiError`면 에러 텍스트.

### 3.5 `EvalView.tsx` — Eval 대시보드
- 상태: `report: EvalResponse | null`, `error`.
- API: mount 시 `getJSON<EvalResponse>("/api/eval")`.
- 렌더: `available:false` → 안내(`uv run pubdata-eval` 실행). `available:true` → 요약(model,
  passed/total) + 케이스 표(id/PASS·FAIL pill/tools/ms/notes). `notes(case)`는
  missing_values·missing_tools·had_error 조합 문자열.

---

## 4. 모듈별 검증 설계 (도구·전략·케이스)

> 이 섹션은 **설계만** 정의한다. 실제 코드는 후속 단계. 표의 "케이스"는 given→then 요약.

### 4.1 검증 도구 매핑
| 계층 | 도구 | 대상 |
|------|------|------|
| 프론트 유닛/컴포넌트 | Vitest + @testing-library/react + jsdom | api.ts, 각 View, App |
| 프론트 fetch 목킹 | `vi.stubGlobal("fetch", …)` 또는 MSW(선택) | api.ts, View 데이터 로딩 |
| 타입 검증 | `tsc --noEmit` | types.ts 계약, 전 컴포넌트 |
| 백엔드 유닛 | pytest | catalog.py |
| 백엔드 API | pytest + FastAPI TestClient | web/app.py 엔드포인트 |

프론트 도입 시 추가 devDeps: `vitest`, `@testing-library/react`, `@testing-library/jest-dom`,
`jsdom`. `package.json`에 `"test": "vitest run"`.

### 4.2 백엔드 모듈

**`catalog.py`** (유닛, mock 데이터 시드 후)
| # | given → then |
|---|---|
| C1 | 마트 비어있음 → `list_datasets()`가 3개 항목, 모두 `loaded=false` |
| C2 | apt_trade 시드됨 → 해당 항목 `loaded=true`, 나머지 false |
| C3 | `describe_schema("apt_trade")` → `columns`에 `price_manwon` 포함, 각 컬럼에 `description` 존재 |
| C4 | `describe_schema("nope")` → `{error: ...}` (list_datasets 안내 문구) |
| C5 | `catalog_text()` → `"# pubdata catalog"` 시작 + 3개 데이터셋 헤더 포함 |

**`web/app.py` 엔드포인트** (TestClient)
| # | given → then |
|---|---|
| W1 | 시드 후 `GET /api/datasets` → 200, 길이 3, name 집합 일치 |
| W2 | `GET /api/datasets/apt_trade/schema` → 200, `columns[].name`에 스키마 컬럼 |
| W3 | `GET /api/datasets/unknown/schema` → 200 + `{error}` (404 아님, 프론트가 메시지 표시) |
| W4 | `GET /api/catalog` → 200, `text`에 카탈로그 마크다운 |
| W5 | 리포트 파일 없음 → `GET /api/eval` → `{available: false}` |
| W6 | 유효 `eval_report.json` 존재 → `{available:true, passed, total, cases[]}` 스프레드 |
| W7 | 깨진 JSON 파일 → `{available:false}` (예외 삼킴, 500 아님) |
| W8 | 라우팅 우선순위: dist mount 상태에서도 `GET /api/datasets`가 정적 파일이 아닌 JSON 반환 |
| W9 | (dist 존재) `GET /` → SPA `index.html`(`<div id="root">`); (dist 없음) → 빌드 안내 HTML |

> W1~W7은 Ollama 불필요(카탈로그/eval은 에이전트 미사용). `/api/ask`는 Ollama 의존이라 유닛 대상
> 제외(에이전트 로직은 기존 `host` 경계에서 별도 검증).

### 4.3 프론트 모듈

**`api.ts`**
| # | given → then |
|---|---|
| A1 | fetch가 `ok:true, json:{x:1}` → `getJSON` 파싱 결과 반환 |
| A2 | fetch가 `ok:false, status:500, json:{error}` → `Error("HTTP 500: …")` throw |
| A3 | fetch가 `ok:false` + json 파싱 실패 → statusText로 메시지 구성 |
| A4 | `postJSON` → method POST, `Content-Type: application/json`, body 직렬화 확인 |

**`App.tsx`**
| # | given → then |
|---|---|
| AP1 | 초기 렌더 → 질의응답 탭 active, QaView 표시 |
| AP2 | "데이터셋 카탈로그" 클릭 → active 이동, CatalogView 마운트 |

**`QaView.tsx`** (postJSON 목킹)
| # | given → then |
|---|---|
| Q1 | 빈 입력 제출 → fetch 미호출 |
| Q2 | 예시 칩 클릭 → 해당 질문으로 `/api/ask` 호출, 입력값 채워짐 |
| Q3 | 응답 성공 → 답변·meta·trace 카드 렌더(카드 수 = trace 길이) |
| Q4 | trace 항목 `error:true` → 해당 카드에 `.err` 클래스 |
| Q5 | 응답 `trace:[]` → "no tool calls" 표시 |
| Q6 | postJSON reject → `.answer.error`에 오류 메시지 |
| Q7 | 요청 진행 중 → 버튼 disabled, 로딩 안내 표시 |

**`CatalogView.tsx`** (getJSON 목킹)
| # | given → then |
|---|---|
| K1 | datasets 로딩 전 → "불러오는 중…" |
| K2 | datasets 로드 → 카드 3개, loaded pill(on/off) 정확 |
| K3 | 카드 클릭 → 해당 스키마 fetch, 컬럼 테이블(행 수 = columns 길이) |
| K4 | 같은 카드 재클릭 → 스키마 닫힘(선택 해제) |
| K5 | 스키마 응답이 `{error}` → 에러 텍스트, 테이블 미표시 |
| K6 | 카탈로그 텍스트 토글 → `<pre>` 노출/숨김 |
| K7 | `/api/datasets` reject → 에러 배너 |

**`EvalView.tsx`** (getJSON 목킹)
| # | given → then |
|---|---|
| E1 | 로딩 전 → "불러오는 중…" |
| E2 | `available:false` → 안내 문구 + `<code>uv run pubdata-eval</code>` |
| E3 | `available:true` → 요약 `passed/total`, 케이스 행 수 = cases 길이 |
| E4 | passed 케이스 → `.pill.on`(PASS); 실패 → `.pill.off`(FAIL) |
| E5 | `notes()`: missing_values+missing_tools+had_error 조합 문자열 정확 |
| E6 | fetch reject → 에러 배너 |

### 4.4 커버리지 목표 / 게이트
- 백엔드 신규 모듈(catalog.py, 새 엔드포인트) **라인 커버리지 ≥ 90%**.
- 프론트 각 View의 4개 렌더 상태(로딩/에러/빈값/정상)를 **최소 1케이스씩** 커버.
- CI 게이트: `tsc --noEmit` + `vitest run` + `pytest` 모두 통과.

---

## 5. 후속 구현 순서(권장)
1. TS 마이그레이션(1.2~1.3) → `tsc --noEmit`·`build` 회귀 확인.
2. `types.ts` 도입 후 각 View를 타입에 맞춰 정리.
3. 백엔드 검증(4.2) pytest 추가 — Ollama 불필요분부터.
4. 프론트 Vitest 도입 후 4.3 케이스 구현.
5. CI에 3개 게이트 연결.
