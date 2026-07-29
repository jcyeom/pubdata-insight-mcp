<!-- Parent: ../AGENTS.md -->
<!-- Generated: 2026-07-20 | Updated: 2026-07-20 -->

# src

## Purpose
Python 소스 루트. hatchling이 `[tool.hatch.build.targets.wheel]`의 `packages = ["src/pubdata_mcp"]`
설정으로 여기서 패키지를 빌드합니다. 이 디렉터리 자체에는 파일이 없고 단일 패키지만 담는 컨테이너입니다.

## Subdirectories

| Directory | Purpose |
|-----------|---------|
| `pubdata_mcp/` | 애플리케이션 패키지 전체 (see `pubdata_mcp/AGENTS.md`) |

## For AI Agents

### Working In This Directory
- src-layout입니다. 새 최상위 패키지를 추가하면 `pyproject.toml`의 `packages` 목록도 갱신해야
  wheel에 포함됩니다.
- 임포트는 항상 `pubdata_mcp.*` 절대 경로 또는 패키지 내 상대 임포트(`..config`)를 씁니다.

### Testing Requirements
`uv run pytest` (저장소 루트에서). `testpaths=["tests"]`라 테스트는 `tests/`에만 둡니다.

<!-- MANUAL: -->
