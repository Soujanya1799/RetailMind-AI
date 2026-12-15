# RetailMind
**A local retail analyst with inspectable SQL, multi-step investigations and model evaluation.**

RetailMind answers questions about 541,909 transactions from the UCI Online Retail dataset. It can compare two months, trace a change to individual markets or stock codes, reconcile the totals and export a management report. Use the rules engine on its own or add Qwen through Ollama.

[Quick start](#quick-start) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API.md) · [Deployment](docs/DEPLOYMENT.md) · [Demo](docs/DEMO.md) · [Verification](docs/VERIFICATION.md) · [Interview guide](docs/INTERVIEW.md) · [Model results](evidence/comparison.csv)

![RetailMind dashboard showing monthly gross sales and market rankings](docs/screens/overview.png)

## Quick start

Extract the complete archive. Use Python 3.12 with internet for initial package installation. On Windows double-click **StartOffline.cmd** for the model-free demo. Alternatively, from the project root in PowerShell:

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
~~~

On macOS or Linux:

~~~bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
~~~

Open [RetailMind](http://127.0.0.1:8765). The first run restores a read-only analytics database from the included compressed copy. Stop with Ctrl+C. For containers use `docker compose up --build` from the same directory.

**Optional AI on Windows.** Install and start Ollama. Use StartAI.cmd for Qwen 2.5 1.5B or Start7B.cmd for Qwen 2.5 7B. Start just one launcher. The model is downloaded on first use. The sidebar selector assumes the selected model is already installed. No cloud inference key is required.

## Try a three-turn analysis

1. Ask “Show the top 10 products by revenue”.
2. Follow with “Now show only Germany”.
3. Ask “Compare it with France”. The matching table keeps Germany's ranking and fetches the same French codes. POST means postage.

Open **EDA & investigations** to compare October and November 2011. Gross sales rose £354,517.03 (+30.7%). Sales invoice count rose from 2,040 to 2,769 while average order value fell from £566.17 to £545.14. Inspect the SQL and verification steps, then open **Reports** to reproduce the comparison.

[Sample PDF](examples/RetailMind.pdf) · [Editable PowerPoint](examples/RetailMind.pptx) · [Excel workbook](examples/RetailMind.xlsx)

## What the system does

| Workspace | Implementation | Boundary |
| --- | --- | --- |
| Overview and chat | Parameterised SQLite queries, structured model plans and browser-local context | Overview filters and chat scope are independent |
| Dataset SQL (V2) | Upload CSV / SQLite / XLSX → sandbox schema inspect → plan → parameterised SQL | Separate from UCI ledger; single-table aggregates; session TTL 1 hour |
| Auto dashboard (V2) | On sandbox upload, profile columns and render KPIs + charts automatically | Same `/dataset` session; Text-to-SQL unchanged; no manual widgets |
| Connections (V2) | Registry of SQLite files + MSSQL; schema inspect → plan → parameterised SQL | Secrets via `.env` / `password_env`; UCI + `/dataset` upload unchanged |
| Documents (V2) | Upload PDF/TXT/MD → local vector store → ask with citations | Separate from SQL analytics; offline extractive + optional Ollama |
| Memory (V2) | Embed past Q&A/SQL insights in local SQLite; retrieve on ask | Separate from browser follow-ups and Document RAG |
| MCP server (V2) | Local stdio MCP tools for schema, Text-to-SQL, RAG | Optional `mcp` SDK; HTTP UI paths unchanged |
| FastAPI (V2) | OpenAPI routes for health, ask/SQL, dataset, connections, RAG, memory | Parallel to `app.py` UI (ports 8766 / 8765) |
| Investigations | Sequential LangGraph supervisor, planning, sales, quality, attribution and critic steps | Two complete months, all markets, gross sales |
| File explorer | Browser-side CSV and first-sheet XLSX aggregation | No LLM access to uploaded files; no server SQL |
| Predictions | Time-based evaluation, segmentation, risk scoring, anomalies and basket pairs | Precomputed historical scenarios |
| Reports | PDF, PPTX and XLSX from the same snapshot | Qwen can rank verified findings. Templates supply the wording |
| Monitor | Timing, token usage, SQL outcomes, checks and benchmark results | Targeted checks cannot establish general factual accuracy |

## Version 2 — item 1: arbitrary dataset Text-to-SQL

Open [Dataset SQL](http://127.0.0.1:8765/dataset) after starting the app. This workspace is separate from UCI Overview and from the browser-only File explorer.

1. Upload a UTF-8 CSV, SQLite (`.sqlite` / `.db`) or first-sheet XLSX (optional; needs `openpyxl`), or click **Use sample.csv**.
2. Inspect the detected tables, column kinds and sample values.
3. Ask with **Offline rules** (default) or a local Qwen model. Example on `sample.csv`: `Top 5 Region by sum of Revenue`.
4. Expand **Inspect SQL** to see the compiled parameterised `SELECT` and the structured plan.

**Safety model (same as UCI):** the model or rules emit a JSON plan only. Python validates identifiers against the uploaded schema whitelist and compiles parameterised SQL. Raw model SQL is never executed. Sandbox databases are read-only and expire after one hour (max eight concurrent sessions, 10 MB / 50k rows / 100 columns).

**Offline limits:** rules match column names and low-cardinality filter values in the question. Supported metrics: `count`, `sum`, `avg`, `min`, `max`, `count_distinct`, with optional group-by, equality filter and top-N. No joins, unions, window functions, multi-table plans, comparisons or write statements. Ambiguous wording should name columns explicitly. XLSX requires `python -m pip install openpyxl` (also listed in `data-requirements.txt`).

**UCI path unchanged:** Overview, investigations, predictions and reports still use `retail.db` only.

## Version 2 — item 2: multiple database connections

Open [Connections](http://127.0.0.1:8765/connections) after starting the app. Register additional SQLite files or Microsoft SQL Server targets, inspect schema, and ask the same class of aggregate questions as Dataset SQL.

1. Built-in **UCI Online Retail** always maps to `retail.db`.
2. Copy `connections.example.json` → `connections.local.json` and set passwords only in `.env` (see `password_env`). Or use **Add connection** in the UI (optional persist of metadata; passwords stay in memory / env).
3. MSSQL: `pip install -r db-requirements.txt` (default `pymssql`; `pyodbc` optional). Optional local server: `docker compose -f compose.mssql.yaml up -d`.
4. Ask e.g. `Top 5 Country by sum of Quantity` on UCI, or column names from your selected schema. Expand **Inspect SQL**.

Details: [docs/V2_CONNECTIONS.md](docs/V2_CONNECTIONS.md). Dataset SQL file upload remains at `/dataset`.

## Version 2 — item 3: auto dashboard on upload

After a successful load on [Dataset SQL](http://127.0.0.1:8765/dataset), RetailMind profiles columns (numeric / date / categorical), infers KPI cards and charts, and renders them under **Auto dashboard** — no manual layout. Multi-table SQLite uploads can switch the profiled table. Ask questions on the same sandbox token as before.

Details: [docs/V2_AUTO_DASHBOARD.md](docs/V2_AUTO_DASHBOARD.md). Tests: `tests/test_auto_dashboard.py`.

## Version 2 — item 4: RAG over business documents

Open [Documents](http://127.0.0.1:8765/docs) after starting the app. Upload PDF, TXT or Markdown into a **local** vector store and ask questions with cited passages.

1. Click **Use sample policy** (or upload your own handbook / policy file).
2. Ask with **Offline extractive** (default) or a local Qwen model. Example: `What is the return window for electronics?`
3. Review numbered citations and excerpts under the answer.

**Defaults are free/local:** hashed TF-IDF embeddings in pure Python (no model download, no numpy required). Optional `sentence-transformers`, FAISS and `pypdf` are listed in `rag-requirements.txt`. Ollama generation falls back to extractive answers when unavailable. The store lives in `rag_store/` (gitignored) and never touches `retail.db`, Dataset SQL or Connections.

Details: [docs/V2_RAG.md](docs/V2_RAG.md). Tests: `tests/test_rag.py`.

## Version 2 — item 5: MCP server

Expose the same analytics capabilities to **Cursor** / Claude Desktop as local **stdio MCP tools** (schema / connections, Text-to-SQL on UCI or sandbox, RAG ingest summary + ask, health). The browser app keeps working on the usual ports and paths.

```bash
python -m pip install -r mcp-requirements.txt
python mcp_server.py
```

Add the server to Cursor MCP settings (absolute paths to the project venv and `mcp_server.py`). Full config and tool list: [docs/V2_MCP.md](docs/V2_MCP.md). Tests: `tests/test_mcp.py`.

## Version 2 — item 6: semantic long-term memory

Open [Memory](http://127.0.0.1:8765/memory) after asking a few Overview, Dataset SQL or Connections questions. Past answers are summarised into a **local SQLite** store with embeddings; new questions retrieve related insights (`recalled` on the response). List or clear memories from the UI.

**Defaults are free/local:** hashed TF-IDF embeddings (stdlib). Optional `sentence-transformers` via `memory-requirements.txt` (or the same packages as RAG). Store path: `memory_store/` (gitignored). Does not change Document RAG, MCP, Dataset SQL or Connections behaviour beyond attaching recalled memories to successful asks.

Details: [docs/V2_MEMORY.md](docs/V2_MEMORY.md). Tests: `tests/test_memory.py`.

## Version 2 — item 7: FastAPI OpenAPI backend

Run a parallel FastAPI process for interactive OpenAPI docs while the browser UI stays on `app.py`:

```bash
python -m pip install -r requirements.txt
python api.py
```

Open [http://127.0.0.1:8766/docs](http://127.0.0.1:8766/docs). Default API port is **8766** (`RETAIL_API_PORT`). UI remains [http://127.0.0.1:8765](http://127.0.0.1:8765). Document RAG on the API uses `/rag/*` so Swagger can own `/docs`.

Details: [docs/V2_FASTAPI.md](docs/V2_FASTAPI.md). Tests: `tests/test_api.py`.

## What the benchmark showed

| Method | Exact initial plans | Correct final answers | Median seconds |
| --- | ---: | ---: | ---: |
| Offline rules | N/A | 8/8 | 0.23 |
| Qwen 2.5 1.5B | 5/8 | 8/8 | 3.18 |
| Qwen 2.5 7B | 6/8 | 8/8 | 9.41 |

The same eight rule-covered questions ran on Linux CPU. Final scoring requires an exact plan and agreement with an independent Python aggregation. The larger model got one more initial plan right. Rules corrected three smaller-model plans and two larger-model plans. These results say little about open-ended questions. See [evaluation methodology](docs/FEATURES.md) and [interrupted attempts](evidence/attempts/).

For the sales forecast a four-week mean won validation but underestimated the held-out 13-week sales total by **40.8%**. The backtest and its limitations are visible alongside the projection.

## Verify and extend

Run these commands using the installed environment, with OLLAMA_MODEL unset.

~~~bash
python -m unittest discover -v
python benchmark.py
python evaluate.py offline
~~~

The 50-question benchmark and the eight-case comparison are separate. To rerun models, see [deployment and testing](docs/DEPLOYMENT.md). To retrain use the optional training-requirements.txt and train.py. The full training stack is unnecessary for viewing results.

| Location | Purpose |
| --- | --- |
| app.py, dashboard.py, analyst.py | HTTP UI server, KPIs and validated SQL |
| api.py, api-requirements.txt | V2 FastAPI OpenAPI backend (uvicorn, port 8766) |
| sandbox.py, web/dataset.* | V2 arbitrary-dataset load, schema inspect and Text-to-SQL |
| auto_dashboard.py | V2 upload profiling, KPI/chart inference for `/dataset` |
| connections.py, web/connections.* | V2 multi-DB registry (SQLite + MSSQL), schema inspect and Text-to-SQL |
| rag.py, web/docs.* | V2 document ingest, local vectors, ask with citations |
| mcp_tools.py, mcp_server.py | V2 MCP stdio tools for Cursor / Claude |
| team.py, conversation.py, eda.py | Investigation workflow, context and statistics |
| train.py, insights.py, snapshot.json | Training and saved predictions |
| reports.py, report_api.py | Report composition, preview and downloads |
| telemetry.py, evaluate.py | Monitoring and model evaluation |
| web/, tests/, docs/ | Browser UI, regression tests and guides |
| data/, evidence/, examples/ | Dataset, benchmark evidence and sample outputs |

## Scope and data

Local, single-user portfolio software. The HTTP server lacks authentication and tenant separation. Keep it on loopback. Browser chat storage and operational metrics are separate. Do not include personal data when recording demos.

D. Chen (2015), [Online Retail](https://doi.org/10.24432/C5BW33), UCI, CC BY 4.0. Coverage runs from 1 December 2010 to 9 December 2011. See [attribution and changes](NOTICE.md).

**Author:** Soujanya Kelaginamani · [GitHub](https://github.com/Soujanya1799)
