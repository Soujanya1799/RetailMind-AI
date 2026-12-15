# Version 2 · Item 1 — Arbitrary dataset Text-to-SQL

## Goal

Let users load an arbitrary tabular dataset into an analysis sandbox and ask natural-language aggregate questions without writing SQL, while keeping the existing UCI Online Retail path intact.

## How it works

1. **Load** CSV, SQLite (`.sqlite` / `.db`) or optional XLSX into a temporary SQLite file (`sandbox.py`).
2. **Inspect** tables, column kinds (number/text), samples and low-cardinality values.
3. **Plan** with offline rules (default) or local Ollama/Qwen using a JSON schema constrained to the uploaded columns.
4. **Validate** plan fields against the schema whitelist.
5. **Compile** a parameterised `SELECT` aggregate only (`COUNT` / `SUM` / `AVG` / `MIN` / `MAX` / `COUNT DISTINCT`), then execute read-only.

UI entry: `/dataset` (**Dataset SQL** in the nav). API: `/sandbox/load`, `/sandbox/ask`, `/sandbox/drop`, `GET /sandbox?token=…`.

## Offline rule path

Works with `OLLAMA_MODEL` unset or the UI set to **Offline rules**. The parser looks for top-N, metric keywords, column names and equality filters from inspected distinct values. Prefer questions that name columns, for example `Top 5 Region by sum of Revenue`.

## Limits

| Topic | Limit |
| --- | --- |
| Size | 10 MB, 50,000 rows, 100 columns, 20 tables (SQLite) |
| Sessions | 8 concurrent; TTL 1 hour; temp files removed on drop/expiry |
| SQL shape | Single-table aggregates; no joins, unions, DDL/DML, windows |
| Metrics | count, sum, avg, min, max, count_distinct |
| Filters | One equality filter |
| XLSX | Optional; requires `openpyxl` |
| Isolation | Never writes to `retail.db`; File explorer remains browser-only |

## Demo

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
# optional XLSX:
# .venv/bin/python -m pip install openpyxl
.venv/bin/python app.py
```

Open http://127.0.0.1:8765/dataset → **Use sample.csv** → ask `Top 5 Region by sum of Revenue` → **Inspect SQL**.

Tests: `OLLAMA_MODEL= python -m unittest tests.test_sandbox -v`

## Out of scope (later V2 items)

Multi-table joins, conversational memory on sandbox sessions, EDA/predictions/reports on uploads, and later V2 roadmap items beyond this change. Auto dashboard on the same upload path is item 3 — see [V2_AUTO_DASHBOARD.md](V2_AUTO_DASHBOARD.md).
