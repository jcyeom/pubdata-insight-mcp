<!-- Parent: ../AGENTS.md -->
<!-- Generated: 2026-07-20 | Updated: 2026-07-20 -->

# frontend

## Purpose
Vite + React SPA. 탭 3개(질의응답 / 데이터셋 카탈로그 / Eval)로 백엔드 API를 소비합니다. 설계 원칙은
**기능 우선 · 의존성 최소** — 라우터도 UI 킷도 상태관리 라이브러리도 없이 React + Vite만 씁니다.
빌드 산출물 `dist/`는 FastAPI가 통합 서빙하므로 프로덕션은 단일 포트(`:8000`)로 동작합니다.

## Key Files

| File | Description |
|------|-------------|
| `package.json` | 런타임 의존성은 `react`/`react-dom` **뿐**. 스크립트: `dev`, `build`(`tsc --noEmit && vite build`), `preview`, `typecheck`, `test`(vitest) |
| `index.html` | Vite 진입 HTML. `lang="ko"`, `/src/main.jsx` 로드 |
| `vite.config.js` | 현재 실제로 사용되는 설정. dev 서버 `:5173`, `/api` → `http://localhost:8000` 프록시, `outDir: dist` |
| `vite.config.ts` | 위와 동일 + `test`(jsdom, `./src/test/setup.ts`) 블록. TS 마이그레이션용으로 추가됨 |
| `tsconfig.json` | strict TS 설정. `include: ["src"]`, `noEmit`, `jsx: react-jsx`, `noUnusedLocals/Parameters` |
| `tsconfig.node.json` | `vite.config.ts`용 composite 프로젝트 설정 |
| `package-lock.json` | npm 잠금 파일. Docker가 `npm ci`로 사용 |

## Subdirectories

| Directory | Purpose |
|-----------|---------|
| `src/` | 애플리케이션 소스 (see `src/AGENTS.md`) |
| `dist/` | Vite 빌드 산출물. **gitignore** — 직접 편집 금지, `npm run build`로만 생성 |

## For AI Agents

### Working In This Directory

**⚠ 현재 상태 주의 — 진행 중인 TS 마이그레이션의 중간 지점입니다:**
- `vite.config.js`와 `vite.config.ts`가 **둘 다 존재**합니다. Vite는 `.js`를 먼저 해석하므로
  현재 유효한 것은 `vite.config.js`이고, `.ts` 쪽의 `test` 설정은 적용되지 않습니다.
  설정을 바꿀 때는 어느 파일이 실제로 읽히는지 확인하고, 가능하면 하나로 정리하세요.
- `package.json`의 `test` 스크립트는 `vitest`를 부르지만 **테스트 파일이 하나도 없고**
  `vite.config.ts`가 참조하는 `src/test/setup.ts`도 **존재하지 않습니다**. vitest를 실제로
  활성화하려면 setup 파일 생성 + 설정 일원화가 먼저 필요합니다.
- `build`가 `tsc --noEmit`을 돌리지만 소스는 아직 `.jsx`/`.js`라 실질적으로 `src/types.ts`만
  타입체크됩니다. 계획된 전체 마이그레이션 범위는 `docs/frontend-design.md`를 참고하세요.

- **API 호출은 반드시 상대경로 `/api/*`**를 씁니다. 절대 URL이나 `VITE_API_BASE` 같은 환경변수를
  도입하지 마세요 — dev에서는 Vite 프록시가, 프로덕션에서는 동일 오리진 서빙이 이를 처리합니다.
- **의존성을 늘리지 마세요.** 라우터·UI 킷·상태관리·차트 라이브러리 추가는 이 프로젝트의 명시적
  설계 결정에 반합니다. 필요한 것은 React 기본 기능으로 구현하세요.
- `dist/`는 백엔드 `settings.frontend_dist`가 가리키는 경로입니다. 빌드 후 `pubdata-web`을
  재시작해야 SPA가 마운트됩니다 (mount는 서버 기동 시 1회 판정).

### Testing Requirements
```bash
cd frontend
npm install            # 최초 1회
npm run dev            # :5173, /api는 :8000 백엔드로 프록시 (백엔드도 함께 띄울 것)
npm run build          # 타입체크 + dist 생성
npm run typecheck      # 타입체크만
```
- 백엔드 없이 dev 서버만 띄우면 모든 API 호출이 실패합니다. `uv run pubdata-web`을 병행하세요.
- 통합 확인: `npm run build` → 백엔드 재시작 → `http://localhost:8000`.

### Common Patterns
- ESM (`"type": "module"`), 확장자 포함 임포트 (`./App.jsx`, `../api.js`).
- 한국어 UI 문자열. 스타일은 단일 `src/styles.css`.

## Dependencies

### Internal
- `src/pubdata_mcp/web/app.py` — 소비하는 API의 정의처이자 `dist/`의 서빙 주체
- `docs/frontend-design.md` — TS 마이그레이션 목표 설계

### External
- `react` / `react-dom` 18 (런타임 전부)
- dev: `vite` 5, `@vitejs/plugin-react`, `typescript` 5, `vitest` 2, `@testing-library/*`, `jsdom`

<!-- MANUAL: -->
