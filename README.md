# datai — Privacy-First Autonomous BI, Data Cleaning & MCP Engine

<p align="left">
  <img src="app-react/public/datai-icon.svg" alt="datai Logo" width="56" />
</p>

**datai** is a privacy-first, autonomous Business Intelligence and spreadsheet-cleaning platform that turns raw, messy Excel and CSV workbooks into live interactive analytics, versioned DuckDB tables, and generative UI dashboards—while keeping sensitive PII protected behind a zero-copy **Privacy Airlock** for both internal AI copilots and external MCP agents.

---

## Core Capabilities

- **Privacy Airlock Mode (`engine/masker/`, `engine/rehydrator/`):** Zero-copy DuckDB masked views (`__airlock_<table>`) and a cross-table `MaskVault` ensure external MCP agents and the 50-row AI feeder only ever see deterministic masked tokens (`Entity_001`, format-preserving IDs, `user_xxx@masked.local`, shifted dates). AI-generated SQL is AST-rehydrated via `sqlglot` before executing locally, so your browser renders **real** numbers without exposing raw PII.
- **Verified Cross-Table Join Links (`>= 50%` Overlap):** Automatically detects exact and fuzzy-similar join keys across sheets (e.g., `institution_name` ↔ `instituition_name`) only when normalized value overlap is `>= 50%`, with an editable, scrollable Join & Airlock Links panel (`+ Add Link`, Edit, Remove) that keeps masked tokens consistent across joined tables.
- **Smart Sheet Inspector & Matrix Decomposer:** Excel-faithful grid preview (`openpyxl`) with automatic header detection, multi-table/multi-statement unpivoting, and chunked ingestion (`engine/sanitizer/`).
- **Enterprise Data Quality Quarantine (`__is_valid_audit`):** Flags incomplete or corrupt rows instead of silently discarding them, with an in-browser Quarantine & Repair editor to fix cells on the fly.
- **Git-Style In-Memory Versioning (`engine/versioning.py`):** Preserves an immutable `v0` (`raw_df`) snapshot and tracks edits (`deduplicate`, `sql_transform`, `repair_cells`, `update_validation`) as replayable commits (`c1`, `c2`, …) with non-destructive `Set as Main` checkout in the `Edits (N)` timeline.
- **In-Memory Analytical SQL (`engine/duckdb/`):** Sub-millisecond DuckDB queries with parameterized `__filtered_clean_data` CTE slicing, global filter bars, click-to-cross-filter, `[Chart | Table]` toggles, and widget CSV export.
- **Generative UI (`dashboard.json`) & AI Analyst:** Converts natural language prompts into Pydantic-validated JSON widget blueprints (KPI cards, bar/line/pie/area charts, data tables) using a 50-row schema sampler (`engine/feeder/`).
- **MCP Hub & Live Push (`engine/mcp_hub.py`):** Exposes Streamable HTTP `/mcp`, SSE, and WebSocket live dashboard updates with 8 tools (`get_table_schema`, `execute_duckdb_sql`, `push_dashboard_update`, `deduplicate_table`, `clean_table_with_sql`, `materialize_table`, `get_table_history`, `checkout_table_version`).
- **Unified & Airlock Bundle Export:** Export selected tables as a single `.xlsx` workbook (separate sheets) or `.csv`/`.zip` bundle across `Clean HEAD`, `All Rows HEAD`, or `Original v0` scopes—plus a portable Airlock bundle (`masked_workbook.xlsx` + `mask.config.json`).

---

## Tech Stack

- **Backend:** Python >= 3.12, FastAPI, Uvicorn, DuckDB, Pandas, OpenPyXL, Pydantic, `sqlglot`
- **Frontend:** React 19, TypeScript, Vite 8, Tailwind CSS v4, Recharts, Lucide Icons
- **AI & MCP:** Google Gemini / Groq / OpenAI-compatible APIs + Model Context Protocol (MCP)
- **Package Managers:** `uv` (Python), `pnpm` (Frontend)

---

## Getting Started

### 1. Prerequisites
- Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)
- Node.js 20+ and `pnpm` (for frontend development/builds)

### 2. Setup Python Environment
```bash
uv venv
.venv\Scripts\activate   # Windows
# source .venv/bin/activate  # macOS / Linux

uv pip install -r requirements.txt
```

### 3. Configure API Keys
Copy `.env.example` to `.env` and add your API key (Gemini, Groq, NVIDIA, or OpenRouter):
```bash
cp .env.example .env
```

### 4. Build Frontend & Run Application
```bash
pnpm --dir app-react install
pnpm --dir app-react build
python main.py
```
The unified FastAPI server serves the React SPA and API at `http://127.0.0.1:8000` (for frontend hot-reload during development, also run `pnpm --dir app-react dev` at `http://localhost:5173`).

### 5. Run Tests
```bash
.venv\Scripts\python.exe -m unittest discover -s tests -q
```

---

## Project Structure

```text
datai/
├── app-react/               # React 19 + TypeScript + Vite + Tailwind v4 SPA
│   ├── public/              # Static assets (datai-icon.svg, favicon.svg)
│   └── src/
│       ├── components/      # TopNavbar, Charts, RichCards, FilterBar, Modals, AiAnalystPanel
│       ├── views/           # DashboardView, DataView, QuarantineView, EditorView
│       ├── hooks/           # WebSocket & state hooks
│       └── services/        # Typed REST API client
├── engine/                  # Core Python analytical & AI engine
│   ├── sanitizer/           # Header detector, chunker, validator, sheet_inspector
│   ├── duckdb/              # In-memory DuckDB session & parameterized executor
│   ├── editor/              # Live data quarantine & repair logic
│   ├── feeder/              # 50-row schema sampler for AI context minimization
│   ├── config/              # AI prompts, JSON schemas, and LLM client
│   ├── mcp_hub.py           # MCP server (/mcp, SSE) & WebSocket broadcaster
│   ├── registry.py          # Typed in-memory tool registry
│   └── versioning.py        # Immutable v0 + commit log replay engine
├── tests/                   # Python unittest suite
├── .knowledge/              # Persistent architecture, handoff, and feature docs
├── server.py                # FastAPI REST & WebSocket server
├── main.py                  # Unified application launcher
├── pyproject.toml           # Python project metadata
└── requirements.txt         # Pinned Python dependencies
```

---

## Future Scope: Autonomous MCP Output & Write-Back

Currently, external MCP agents can inspect masked schemas, run exploratory DuckDB queries, clean/deduplicate tables, materialize golden master tables, and push live dashboards. The next major evolution connects **MCP outbound connectors** so `datai` can write the final verified output directly to external systems:

- **Direct Spreadsheet & Document Sync:** Push materialized master tables and executive summaries from `datai` directly to **Google Sheets**, **Google Docs**, **Google Slides**, or local/cloud **Excel** targets via MCP tool bridges.
- **Warehouse & Database Write-Back:** Streamline cleaned, deduplicated, and version-approved tables (`HEAD`) into **PostgreSQL**, **BigQuery**, or **Snowflake** via parameterized MCP sink connectors.
- **Airlock-Safe Output Delivery:** When Privacy Airlock is active, external MCP agents orchestrate transformations using masked tokens while the local `datai` runtime rehydrates and writes the **real** verified output only to user-authorized destinations—with full audit logs in the `Edits (N)` timeline.
