# Version 2 · Item 3 — Auto dashboard on upload

## Goal

When a user loads CSV, SQLite or XLSX into the `/dataset` sandbox, RetailMind immediately profiles columns and renders an auto-generated dashboard (KPIs + charts). No manual widget layout. Text-to-SQL on the same session keeps working.

## How it works

1. **Load** — same sandbox path as item 1 (`sandbox.py` → temp SQLite).
2. **Profile** — `auto_dashboard.py` assigns each column a role:
   - **numeric** — sums / means for KPIs and chart measures
   - **date** — ISO `YYYY-MM-DD` / `YYYY-MM` (and date-like names) for time series
   - **categorical** — other text with usable distinct counts for rankings
3. **Infer** — KPIs (row count, numeric sum/mean, categorical distincts) and up to four charts (line for date+metric, bars for category+metric or counts).
4. **Render** — `/dataset` shows section **3. Auto dashboard** after upload. Multi-table SQLite uploads can switch table via the selector (`POST /sandbox/dashboard`).

Load responses include a `dashboard` object. `GET /sandbox?token=…` also returns the current dashboard.

## Demo

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

1. Open http://127.0.0.1:8765/dataset
2. Click **Use sample.csv**
3. Confirm KPI cards (rows, Revenue sum/mean, Region distincts) and charts (Revenue over Month, Top Region by Revenue)
4. Ask `Top 5 Region by sum of Revenue` — Text-to-SQL still works; expand **Inspect SQL**

Tests: `OLLAMA_MODEL= python -m unittest tests.test_auto_dashboard tests.test_sandbox -v`

## Limits

| Topic | Limit |
| --- | --- |
| KPIs | At most 8 cards |
| Charts | At most 4 (120 time points / 12 rank bars) |
| Roles | Heuristic from samples, SQL types and column names |
| Layout | Fixed auto layout only — no drag-and-drop widgets |
| Scope | Sandbox uploads only; UCI Overview dashboard unchanged |

## Out of scope

RAG, MCP, conversational memory on sandbox sessions, EDA/predictions/reports on uploads, and later V2 roadmap items.
