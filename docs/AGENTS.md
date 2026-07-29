<!-- Parent: ../AGENTS.md -->
<!-- Generated: 2026-07-20 | Updated: 2026-07-20 -->

# docs

## Purpose
설계 문서 보관소. 코드에 아직 반영되지 않았거나, 코드만 봐서는 드러나지 않는 **의사결정의 근거**를
담습니다. 사용자용 안내는 루트 `README.md`, 에이전트용 작업 지침은 각 디렉터리의 `AGENTS.md`가
담당하므로 여기는 그 둘에 속하지 않는 설계 논의 전용입니다.

## Key Files

| File | Description |
|------|-------------|
| `frontend-design.md` | 프론트엔드 세부 설계 & 모듈별 검증 설계. TypeScript 확정 근거, `.jsx`→`.tsx` 마이그레이션 범위 표, tsconfig 구성, 모듈별 테스트 전략·케이스를 정의 |

## For AI Agents

### Working In This Directory
- **`frontend-design.md`는 "설계 문서(구현 전)" 상태입니다.** 실제 `frontend/`는 아직 `.jsx`이고
  마이그레이션이 부분적으로만 진행됐습니다 (`types.ts`, `tsconfig.json`, `vite.config.ts`는 존재하지만
  뷰 컴포넌트는 여전히 JSX). 이 문서를 현재 구현 상태의 설명으로 읽지 마세요 — **목표 상태**입니다.
- 문서와 코드가 어긋나면 어느 쪽이 최신 의도인지 먼저 확인하고, 구현을 진행했다면 문서 상단의
  상태 표시("설계 문서 (구현 전)")도 함께 갱신하세요.
- 새 설계 문서를 추가하면 이 표에 한 줄 추가하세요.
- 구현이 끝나 더 이상 유효하지 않은 설계 문서는 방치하지 말고 상태를 갱신하거나 제거하세요 —
  낡은 설계 문서는 에이전트를 잘못된 방향으로 이끕니다.

### Common Patterns
- 한국어 서술, 문서 상단에 `> 상태:` 블록으로 구현 여부를 명시.
- 마이그레이션/변경 범위는 `| 현재 | 변경 후 | 비고 |` 표로 정리.

## Dependencies

### Internal
- `frontend/` — `frontend-design.md`가 기술하는 대상 (see `../frontend/AGENTS.md`)

<!-- MANUAL: -->
