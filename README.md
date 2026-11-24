# datai - Autonomous BI & Generative Data Engine

![datai Logo](assets/datai_logo.svg)

**datai** is an intelligent, autonomous Business Intelligence dashboard that bridges raw, messy spreadsheets with live interactive analytics and generative UI components.

---

## ⚡ Core Value Proposition
- **Automated Ingestion & Header Detection:** Dynamically detects header offsets, strips invalid characters, and normalizes columns.
- **Enterprise Data Quality Quarantine (`__is_valid_audit`):** Flags incomplete or corrupt rows instead of silently discarding them; provides an in-browser live-editor to repair data on the fly.
- **In-Memory Analytical SQL (DuckDB):** Sub-millisecond queries executed on sanitized tables with zero external database servers.
- **Generative UI (`dashboard.json`):** Converts natural language prompts into structured JSON widget definitions (KPI cards, bar charts, line graphs, pie charts) and SQL queries.
- **Instant Template Reusability:** When a new dataset with an identical schema is loaded, `datai` re-evaluates all queries instantly without re-prompting the AI.

---

## 🏗️ Tech Stack
- **Language:** Python >= 3.12
- **Data Engine:** DuckDB, Pandas, OpenPyXL
- **Visualization & UI:** Streamlit, Plotly Express
- **AI Copilot:** Google Gemini 2.0 / Groq / OpenAI-compatible APIs (Pydantic-validated JSON)
- **Package & Runtime Manager:** `uv`

---

## 🚀 Getting Started

### 1. Prerequisites
- Python 3.12 or newer installed
- `uv` installed (`pip install uv` or official standalone binary)

### 2. Setup Environment
```bash
cd datai
uv venv
.venv\Scripts\activate   # Windows
# source .venv/bin/activate  # macOS / Linux

uv pip install -r requirements.txt
```

### 3. Configure API Keys
Copy `.env.example` to `.env` and insert your free keys (Groq, Gemini, NVIDIA, or OpenRouter):
```bash
cp .env.example .env
```

### 4. Run Application
```bash
python main.py
```
Or directly via Streamlit:
```bash
streamlit run app/app.py
```

---

## 📐 Project Structure
```text
datai/
├── assets/                  # Logos and static media
├── app/                     # Streamlit frontend & UI modules
│   ├── components/          # Reusable widget renderers (cards, charts, editor)
│   ├── ui/                  # Layout, headers, banners, theme configs
│   └── app.py               # Main dashboard orchestrator
├── engine/                  # Core domain logic
│   ├── sanitizer/           # Automated header detection & data cleaning
│   ├── duckdb/              # In-memory SQL execution & query helpers
│   ├── editor/              # Live data quarantine and correction logic
│   ├── feeder/              # Context feeder & 50-row schema sampler
│   └── config/              # AI system prompts & JSON schemas
├── .knowledge/              # Persistent project memory and architecture
├── main.py                  # Single-command application launcher
└── requirements.txt         # Pinned production dependencies
```
