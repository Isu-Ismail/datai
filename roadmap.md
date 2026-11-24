# datai - Phased Implementation Roadmap

This document serves as the master tracking checklist for the `datai` project. As each atomic phase is implemented, audited, and verified, it will be checked off here.

---

## 📌 Phase 1: Engine Foundation & Tool Registry
- [x] **1.1 Project Scaffold:** Directory hierarchy, `uv` environment, `.env.example`, SVG logo, and `__init__.py` files.
- [x] **1.2 In-Memory Tool Registry:** A unified, typed tool dispatcher (`engine/registry.py`) allowing Streamlit buttons to invoke engine functions with arguments and defaults without separate API servers.

---

## 📌 Phase 2: Sanitization & Smart Chunking Engine
- [x] **2.1 Header Auto-Detector (`engine/sanitizer/header.py`):**
  - Scans first rows to locate the true header row offset.
  - Strips special characters, converts spaces to underscores, normalizes to lowercase.
  - Caches schema signature to `<filename>.structure.json`.
- [x] **2.2 Large File Chunking (`engine/sanitizer/chunker.py`):**
  - Chunked ingestion (e.g., 10,000 rows/chunk) for RAM optimization.
  - Attaches verified headers from Chunk 0 to all subsequent chunks.
- [x] **2.3 Quality Flagging (`engine/sanitizer/validator.py`):**
  - Inserts `__is_valid_audit` column at index 0 (`1` = clean, `0` = quarantined).
  - Handles rogue data types using `pd.to_numeric(errors='coerce')` without crashing.

---

## 📌 Phase 3: Analytical SQL Engine (DuckDB)
- [x] **3.1 In-Memory Session Manager (`engine/duckdb/session.py`):**
  - Registers sanitized DataFrames or chunked tables directly into DuckDB.
- [x] **3.2 Query Executor (`engine/duckdb/executor.py`):**
  - Automatically appends `WHERE __is_valid_audit = 1` for all analytical queries.
  - Aggregations and grouping for KPI metrics, bar charts, line graphs, and pie charts.

---

## 📌 Phase 4: AI Context Feeder & JSON Specification
- [x] **4.1 50-Row Sample Feeder (`engine/feeder/sampler.py`):**
  - Samples top 50 clean rows to keep prompt payload minimal and protect memory.
- [x] **4.2 AI Prompt & JSON Blueprint Schema (`engine/config/prompts.py`):**
  - System prompt enforcing structured JSON for `dashboard.json`.
  - Maps natural language questions to DuckDB SQL queries and component types (`metric`, `bar_chart`, `line_chart`, `pie_chart`).
- [x] **4.3 Direct API Client (`engine/config/ai_client.py`):**
  - Direct connection to Gemini / Groq using official SDKs with structured JSON output.

---

## 📌 Phase 5: Streamlit Generative UI & Live Editor
- [x] **5.1 Streamlit Shell & Sidebar (`app/app.py`, `app/ui/sidebar.py`):**
  - File uploader, header row override control, dataset summary, and export button.
- [x] **5.2 Dynamic Component Renderers (`app/components/`):**
  - `cards.py`: `st.metric` (simple) and delta metrics.
  - `charts.py`: Plotly X-Y line charts, vertical bar charts, and donut/pie charts.
- [x] **5.3 Live Quarantine Data Editor (`app/components/quarantine.py`):**
  - `st.data_editor` tab displaying all rows where `__is_valid_audit = 0`.
  - Live in-browser cell editing + "Apply Fixes" button that flips flag back to `1`.
- [x] **5.4 Clean Export Generator (`app/components/exporter.py`):**
  - Drops `__is_valid_audit` column and exports pure cleaned CSV/Excel.

---

## 📌 Phase 6: Adversarial Self-Testing & Verification
- [ ] **6.1 Edge-Case Stress Testing:**
  - Empty files, files with no headers, 100% null columns, rogue strings in numeric fields.
- [ ] **6.2 Memory & Performance Benchmark:**
  - Verify sub-second query latency and RAM footprint under 200 MB.
- [ ] **6.3 Final Polish & Pitch Preparation:**
  - 2-minute demo flow and judge talking points.
