# datai - Design System & UI Engineering Guidelines (design.md)

This document establishes the strict visual hierarchy, typography standards, button geometry, interaction constraints, and component rules for the **datai** application.

---

## 1. Visual Identity & Color Tokens

Derived directly from the official brand vector logo (`assets/datai_logo.svg`):

```css
:root {
  /* Brand Primaries */
  --brand-cyan: #00D2FF;        /* Primary accent & highlight */
  --brand-blue: #3A7BD5;        /* Primary action & brand baseline */
  --brand-mint: #00F5D4;        /* AI indicator & positive delta */
  
  /* Neutrals & Dark Contrast */
  --surface-canvas: #F8FAFC;    /* Canvas background (Slate 50) */
  --surface-card: #FFFFFF;      /* Card & component background */
  --surface-muted: #F1F5F9;     /* Input fill & table alternate (Slate 100) */
  --border-subtle: #E2E8F0;     /* Default component border (Slate 200) */
  --border-focus: #00D2FF;      /* Focused input / active border */
  
  /* Typography */
  --text-primary: #0F172A;      /* Heavy headings & primary copy (Slate 900) */
  --text-secondary: #475569;    /* Subheadings & card labels (Slate 600) */
  --text-muted: #94A3B8;        /* Captions & helper text (Slate 400) */
  
  /* Status Colors */
  --status-success: #10B981;    /* Clean records / verified */
  --status-warning: #F59E0B;    /* Quarantined records (__is_valid_audit = 0) */
  --status-error: #EF4444;      /* Missing keys / critical failure */
}
```

---

## 2. Component Geometry & Uniformity Rules

### Rule A: Button Uniformity
- **Height & Padding:** All action buttons must maintain an identical height (`38px` to `42px`) and standard horizontal padding (`16px`).
- **Border Radius:** Fixed at `6px` (never pill-shaped, never sharp 0px).
- **Variants:**
  - **Primary Action:** Solid background (`#3A7BD5`), white text.
  - **Secondary / Utility Action:** Transparent background with subtle border (`1px solid #E2E8F0`), text `#0F172A`.
- **Full-Width in Containers:** Within sidebar panels or form dialogs, buttons span 100% width for clean vertical stacking.

### Rule B: Input & Search Bar Alignment
- **Fixed Height:** Text search bars, numeric inputs, and dropdown selectors must share an identical height (`40px`).
- **Outline & Border:** `1px solid #E2E8F0`. On focus, transition border color to `#00D2FF` with zero layout shift.
- **Consistent Alignment:** Labels are positioned directly above inputs with a uniform `4px` bottom margin.

### Rule C: Typography Hierarchy
- **Primary Page Header:** `24px` | Font Weight: `700` | Color: `#0F172A`.
- **Section / Card Header:** `18px` | Font Weight: `600` | Color: `#0F172A`.
- **KPI Metric Value:** `28px` to `32px` | Font Weight: `700` | Color: `#0F172A`.
- **KPI Metric Label:** `13px` | Font Weight: `600` | Color: `#475569` | Uppercase tracking (`0.5px`).
- **Body Text:** `14px` | Font Weight: `400` | Line Height: `1.5` | Color: `#0F172A`.
- **Captions & Metadata:** `12px` | Font Weight: `400` | Color: `#94A3B8`.

---

## 3. Interaction & Animation Directives

> [!IMPORTANT]
> **NO Flashing, Zooming, or Bouncing Transitions:**
> - Disorienting CSS transform zooms (`scale(1.05)`), pulse jumps, bounce effects, and page-wide transitions are strictly prohibited.
> - **Permitted Hover State:** Subdued, instant color change only:
>   - Button hover: Background shifts 5% darker (e.g., `#3A7BD5` -> `#2C66B8`).
>   - Secondary button hover: Border shifts from `#E2E8F0` to `#00D2FF`, background shifts to `#F8FAFC`.
>   - Table row hover: Background tint shifts to `#F8FAFC`.

---

## 4. Copywriting & Action Naming Standards

> [!IMPORTANT]
> **NO Wordy Conjunctions:**
> - Buttons and action triggers must be **terse, imperative, and single-purpose**.
> - **Prohibited:** `"Save & Accept"`, `"Click here to upload file"`, `"Download clean dataset now"`, `"Run query and view output"`.
> - **Approved Canonical Actions:**
>   - `Save` (replaces "Save & Accept" or "Save Changes")
>   - `Apply` (for filter or config updates)
>   - `Upload` (for data ingestion)
>   - `Export` (for CSV/Excel download)
>   - `Reset` (for resetting session/tables)
>   - `Query` (for triggering SQL/copilot execution)

---

## 5. Strict Iconography Rule (NO Raw Emojis)

> [!CAUTION]
> **Zero Raw Unicode Emojis in Production UI:**
> - Never use raw emoji characters (e.g. 🤖, 📊, 🛠️, 💡, 📥, 🚀, ❌, ✅, ⚠️) in headers, buttons, tabs, or metric cards.
> - **Standard:** Use Streamlit's native Google Material Icons (`:material/<icon_name>:`) or clean inline vector SVGs.

### Canonical Material Icons Mapping for datai:

| Feature / Location | Prohibited Emoji | **Approved Material Symbol** |
| :--- | :--- | :--- |
| **Tab 1: Dashboard** | `📊 Dashboard` | `:material/dashboard: Dashboard` |
| **Tab 2: Quarantine**| `🛠️ Data Quarantine` | `:material/build: Quarantine` |
| **Tab 3: AI Copilot** | `💬 AI Copilot` | `:material/smart_toy: Copilot` |
| **Tab 4: Schema** | `🔍 Schema` | `:material/table_chart: Schema` |
| **Export Button** | `📥 Download` | `icon=":material/download:"` |
| **Save / Fix Button**| `💾 Save` | `icon=":material/save:"` |
| **Apply Filter** | `⚡ Apply` | `icon=":material/check:"` |
| **Reset Session** | `🔄 Reset` | `icon=":material/refresh:"` |
| **Success Banner** | `✅ Clean` | `:material/check_circle: Verified` |
| **Warning Banner** | `⚠️ Quarantined` | `:material/warning: Review Required` |

---

## 6. Layout Grid Discipline
- **Streamlit Layout:** Always `st.set_page_config(layout="wide", initial_sidebar_state="expanded")`.
- **Card Spacing:** Horizontal grids must use equal-width columns (`st.columns([1, 1, 1])`).
- **Sidebar Organization:** Cleanly separated with subtle dividers (`st.divider()`). Never more than 5 distinct control groups.
