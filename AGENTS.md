# Repository Agent Rules (`AGENTS.md`)

## 1. File Size & Modularity Cap (Max 500 Lines — Frontend & Backend)
- **No new or edited source file may exceed 500 lines** (applies to both Python backend and React/TypeScript frontend).
- **Edit-Time Modularization Rule**: Do **not** refactor unrelated oversized legacy files preemptively; however, **whenever any task requires editing a file (frontend or backend) that already exceeds 500 lines (or would exceed 500 lines after the edit), modularize that file into focused `< 500`-line modules as part of that edit**.
- For large React views or components, create a dedicated feature folder (e.g. `app-react/src/views/<feature>/`) containing:
  - `<Feature>View.tsx`: Lightweight parent orchestrator (< 250 lines).
  - `components/`: Small, focused, single-responsibility sub-components (< 250 lines each).
- For API clients, place domain modules under `app-react/src/services/api/` and re-export them from `app-react/src/services/api.ts`.
- For Python backend modules (such as `routes/` and `engine/mcp/`), group routes, tools, and helpers by domain into focused files under 500 lines.

## 2. Security & Access Control
- Enforce authentication, token scopes (`read_only` vs `read_write`), and profile member roles (`owner` / `editor` vs `viewer`) on the backend.
- When `DATAI_REQUIRE_LOGIN=true` (default when `DATAI_AUTH_ENABLED=true`), require login across the UI, `/api/*` (except `/api/health`, `/api/auth/status`, `/api/auth/login`, `/api/auth/logout`), and `/ws`. When `DATAI_REQUIRE_LOGIN=false`, `In-Memory (Temporary)` (`memory`) remains usable without login while persistent profiles and `/mcp*` remain gated.
