# RetailMind | Version 2 • FastAPI OpenAPI backend (item 7)

Run `python api.py` (dependencies via `api-requirements.txt`, included from `requirements.txt`). Interactive Swagger at `:8766/docs`; UI stays on `app.py` `:8765`. Exposes health, ask/chat/overview, sandbox dataset, connections, `/rag/*` and memory. HITL, auth and Kannada are out of scope. Details: [V2_FASTAPI.md](V2_FASTAPI.md). Tests: `tests/test_api.py`.

# RetailMind | Version 2 • Semantic long-term memory (item 6)

Open `/memory`. Successful Overview, Dataset SQL and Connections answers are summarised into a local SQLite store with embeddings (hash TF-IDF by default; optional sentence-transformers). New asks retrieve related memories (`recalled`) and list/clear from the UI. Separate from Phase 7 browser follow-ups and Document RAG. Details: [V2_MEMORY.md](V2_MEMORY.md). Tests: `tests/test_memory.py`.

# RetailMind | Version 2 • MCP server (item 5)

Run `python mcp_server.py` (after `pip install -r mcp-requirements.txt`) and point Cursor or Claude Desktop at it via stdio MCP config. Tools wrap connections schema/list, Text-to-SQL (UCI or sandbox), RAG ingest summary / ask, and health. HTTP UI routes stay unchanged. Details: [V2_MCP.md](V2_MCP.md). Tests: `tests/test_mcp.py`.

# RetailMind | Version 2 • Document RAG (item 4)

Open `/docs`. Upload PDF, TXT or Markdown into a local vector store and ask questions with citations. Defaults use hashed TF-IDF embeddings (stdlib); optional sentence-transformers, FAISS and pypdf are in `rag-requirements.txt`. Offline extractive answers work without Ollama; Qwen generation falls back when the model is unreachable. Separate from UCI SQL, `/dataset` and `/connections`. Limits: 5 MB, 24 documents, 2,500 chunks. Details: [V2_RAG.md](V2_RAG.md). Tests: `tests/test_rag.py`.

# RetailMind | Version 2 • Dataset SQL (item 1)

Open `/dataset`. Upload CSV, SQLite or optional XLSX into a temporary sandbox, inspect the schema, then ask aggregate questions. Offline rules work without Ollama. Plans compile to parameterised SELECT only against the uploaded whitelist. Limits: 10 MB, 50k rows, 100 columns, one-hour session TTL, single-table aggregates (no joins). UCI Overview and `retail.db` are unchanged. Browser File explorer remains separate and client-side. Details: [V2_DATASET_SQL.md](V2_DATASET_SQL.md). Tests: `tests/test_sandbox.py`.

### Multiple database connections (V2 item 2)

Open `/connections`. Select the built-in UCI SQLite ledger or register additional SQLite files and MSSQL servers. Schema inspect and Text-to-SQL reuse the sandbox planner with dialect-aware compilation. Secrets use `.env` / `password_env` (and optional in-memory session passwords); `connections.local.json` is gitignored. Optional Docker SQL Server: `compose.mssql.yaml`. Details: [V2_CONNECTIONS.md](V2_CONNECTIONS.md). Tests: `tests/test_connections.py`.

### Auto dashboard on upload (V2 item 3)

Open `/dataset` and load CSV, SQLite or XLSX (or **Use sample.csv**). The response includes an auto dashboard: column roles, KPI cards and Plotly charts (time series and rankings) with no manual widget layout. Switching table on multi-table SQLite rebuilds the dashboard via `/sandbox/dashboard`. Text-to-SQL ask on the same token is unchanged. Details: [V2_AUTO_DASHBOARD.md](V2_AUTO_DASHBOARD.md). Tests: `tests/test_auto_dashboard.py`.

# RetailMind | Phase 9 • Monitoring and model evaluation

Extract the entire archive to a writable folder, then run StartOffline.cmd or one AI launcher. Open http://127.0.0.1:8765/monitor. The first launch requires internet to install dependencies including psutil. For an existing environment, use python -m pip install -r report-requirements.txt. No hosted monitoring service or API key is needed.

## Demo
Open Monitor in one tab and Overview in another. Ask “Monthly orders in Germany”, then “Compare sales in October and November 2011”. Ask “Show sales in May” to see clarification handling. Return to Monitor, select Chat and refresh. Use the Model evaluation tab to compare first plans and final results. CSV exports the selected request window or benchmark rows. Run python -m unittest with OLLAMA_MODEL unset.

## What is measured
- Local POST requests only, including time waiting for the single-model lock. The browser-only file explorer, static prediction page and CLI tools do not generate server requests for each interaction. The chart uses completion order. The table shows at most 40 operations. Percentiles use nearest rank.
- SQL success counts SELECT calls on the instrumented ledger connections that returned a cursor. It does not check subsequent row iteration, query meaning or answer accuracy. Agent timings include failed steps and some nested operations. Correction counts reflect explicitly marked planner routes.
- Model tokens come from Ollama prompt_eval_count and eval_count. Cached inputs can reduce reported prompt counts. A model call error may trigger successful offline recovery. An unavailable model may report zero tokens.
- Checks validate explicit qualifiers on model-only plans, arithmetic in matched country comparisons and reconciliation of monthly totals. An invalid plan can be retried. A passed check does not guarantee factual accuracy, and other outputs may be unchecked.
- CPU and RAM are current host readings, not an estimate for individual requests. Python RSS excludes the separate Ollama process. Data refreshes every five seconds while the local activity tab is visible.
- monitor.sqlite retains the latest 1,000 operations. It stores counters, timestamps, predefined routes, step names, exception classes and model names. It excludes user prompts, SQL text, report bodies, answers and uploaded files. Stop the server and remove monitor.sqlite to reset these counters. Browser chat storage is separate.

## Reproduce the benchmark
On Windows, install both Qwen models first and launch EvaluateModels.cmd. Or run the following with Ollama available for the AI cases.

    python evaluate.py offline
    python evaluate.py qwen2.5:1.5b
    python evaluate.py qwen2.5:7b

Each command replaces the corresponding eval_*.json. Reload the evaluation tab afterwards. Save copies before running if you want to retain the shipped results. The same eight cases are used for all methods. Python groups the raw ledger independently to construct the reference answers. Raw correctness compares seven plan fields, and final correctness also requires equality of all ordered result rows. The eight questions all have rule coverage. Do not extrapolate to open-ended workloads. Runs include model load time. The two models use the app's standard CPU configurations, with different context limits. The initial overlapping attempts are retained in attempts/ for transparency. The 7B runner was killed twice during those attempts. The dashboard shows the subsequent sequential measurements. Earlier 50-question results are Phase 2 only.
# RetailMind | Phase 8 • Report builder
Extract the entire archive into a writable folder. Install Python 3.11 or 3.12 with PATH enabled. Double-click StartOffline.cmd for reporting without a model or use Start7B.cmd with Ollama installed. The first launch requires internet to install reportlab, python-pptx and XlsxWriter. Subsequent exports work locally. Only run one launcher at a time. For manual setup run python -m pip install -r report-requirements.txt and python app.py. Optional AI orchestration dependencies are in requirements.txt.

## Demo
Open http://127.0.0.1:8765/reports and select two complete months. The default October to November 2011 report is included in examples. Management review adds all-market historical modelling through 4 December 2011. The sales brief and individual markets omit those model sections. Update preview, then download individual formats or the bundle. All formats use the same calculations. A preview expires after 15 minutes or six newer previews.

Optional Qwen ranking selects a lead from computed findings. The narrative and recommendations are templates. Only verified aggregate facts are passed to Ollama. Offline fallback uses the larger absolute contribution to gross sales change. Volume effect equals the change in invoice count times the earlier average value. Basket effect is the remainder. Market changes reconcile to the same total. Daily rows only include active days. Model results have a separate scope, not the month or market filter.

The optional appendix uses saved retail threads on the same browser and origin. Refresh Reports after chatting. Only the selected thread is passed to the local server when previewed. The server holds the preview temporarily in memory. Excel includes saved messages, not all underlying results. PDF and slides include shortened excerpts from the last three exchanges. Use English for PDF exports because the standard fonts have limited character coverage. Check the appendix before distribution.

Run python -m unittest with OLLAMA_MODEL unset. Phase 8 included 41 checks. Linux CPU and Chromium were used for verification. Windows launchers require local verification. For prior features see below.
# RetailMind | Phase 7 • Conversational memory
Extract the whole ZIP into a writable directory. Use Python 3.11 or 3.12 on PATH. StartOffline.cmd installs the report packages on first launch. Open http://127.0.0.1:8765 and choose Expand in Ask RetailMind. For Qwen, start Ollama and use Start7B.cmd or StartAI.cmd instead. Use one launcher at a time.

## Demo
1. Show the top 10 products by revenue
2. Now show only Germany
3. Reload the same address, then type “Compare it with France”
4. Only Germny → confirm Germany. Then try In November → 2011.
5. Top 5 → Now units → All markets → All dates.

Enter each question separately. Review the green context strip and expand How this was calculated. Comparison rows follow the first market's ranking. The second market is queried without a rank limit to avoid dropping valid matches. Its missing groups are displayed as zero when that market has sales. The delta is second minus first. The view and export are capped at 100 matched rows. The original market stays active. POST is a postage code. Use a fresh chat for a new analysis.

## Persistence and recovery
threads.js keeps up to ten retail threads with 30 question and response summaries each in localStorage, including query details and the active plan. Clear resets one thread, Delete removes it. Saved data is local to the browser profile and exact origin. It is readable by other users of that profile. Use one tab at a time. Private browsing, clearing site data or changing the port can remove access to history. CSV and Excel conversations remain temporary and separate.

conversation.py validates the last successful plan, applies recognised follow-ups and rebuilds SQL. Full new questions replace context. EDA, forecasts and investigation reports reset it. Supported edits include market, year, month and year, rank limit, and explicit metric switches such as Now orders. Missing rank counts or years trigger a clarification. Country spelling suggestions require confirmation. Unsupported queries can fail or be misunderstood. Check the scope. The model receives the current query for new analyses, not the saved transcript. A busy SQLite read is retried once. When Ollama is unreachable, supported questions can use the rule parser. Other failures preserve context. Overview filters are independent.

Run python -m unittest with OLLAMA_MODEL unset. Phase 7 included 37 checks. See screens/conversation.png for an offline example.
# RetailMind | Phase 6 • Predictive analytics

Extract the full folder. On Windows with Python 3.11 or 3.12 on PATH, double-click StartOffline.cmd and open http://127.0.0.1:8765/predictions. All six views run without API keys, Ollama or model training. The existing AI launchers also work. In Overview, try Forecast sales, Show inactivity risk or Show unusual invoices. These shortcuts read the snapshot directly. Each view has its own CSV. The overview filters and uploaded files do not feed these models.

## Demo and interpretation
1. Choose Sales forecast → Backtest. The validation winner missed the late-year surge. Compare the selected method to the other rows. The orange line is estimated, not observed. Annual seasonality cannot be established from one year.
2. Select Product demand and switch stock codes. Different winners are expected. TreeSHAP shows signed contributions to the first projected XGBoost week only. It does not explain a different winning model.
3. Inspect Segments and adjust the Inactivity risk threshold. The threshold only changes what is displayed. Review purchase cadence before taking action. The model estimates absence, not permanent loss.
4. Review Anomalies against invoices before marking any errors. Use Basket pairs to propose a bundle for testing. Association does not demonstrate incremental sales.

## Model card
All markets, 52 full Monday–Sunday weeks, 6 December 2010 through 4 December 2011. Gross lines have positive quantity and price, excluding C invoices. Repeats and postage are retained in totals. No net revenue or refund adjustment. The historical 13-week projection ends 4 March 2012. Only the held-out weeks have measured forecast errors.

Weekly models use 26 weeks for fitting, the next 13 for selection by mean absolute error and the last 13 for evaluation after refitting on 39. Final projections refit on 52. Compare last value, trailing four-week mean, nonseasonal damped Holt, ARIMA(1,1,0) and recursive XGBoost with lag 1, 2, 4 and mean 4, 8. The five product codes are selected by line count during training only, among codes starting with digits. Recorded units are a proxy for demand. Stockouts are unobserved. One test window gives limited evidence.

Customer models use known IDs with purchases in the preceding 90 days, log-transformed days since last purchase, invoice frequency and spend. K-means uses four clusters after standardisation. Scores use monthly snapshots from April to September 2011, select on October by Brier score, test on November, then refit through November. The same customer can appear across months. IDs are never predictors. Labels are no qualifying invoice in the following 30 days. ROC AUC assesses ranking only. Base rate, logistic regression and random forest are compared.

Isolation Forest scores invoice quantities, gross amount and line counts in log space with 1% contamination. There are no ground truth anomaly labels. Association rules count distinct items per basket, not units. Neither is a validated prediction of fraud or customer response.

## Optional rebuild
Stop the app. From this directory in PowerShell using Python 3.12 run

    py -3.12 -m venv .train
    .\.train\Scripts\python.exe -m pip install -r training-requirements.txt
    .\.train\Scripts\python.exe train.py
    .\.train\Scripts\python.exe -m unittest

The script writes snapshot.json only after successful training. Reload the server and browser. Tested with Linux CPU XGBoost 3.4.1 (xgboost-cpu). The Windows requirements use the standard xgboost package with CPU execution. Model weights are not distributed. Run tests with OLLAMA_MODEL unset. 28 tests cover the bundled build. No model is sent to an external service.

# RetailMind | Phase 5 • Interactive dashboard
Extract the complete ZIP to a writable folder. Use Python 3.11 or 3.12 on PATH. StartOffline.cmd runs without a model after package installation. For local AI install Ollama for Windows, start it and run Start7B.cmd or StartAI.cmd. See Windows below. Open http://127.0.0.1:8765. Run one launcher at a time. Local demo only.

## Five-minute demo
1. Overview starts with 12 calendar months ending 30 November 2011. Extend the end date to 9 December to include partial December. Filters update the KPI cards, trend and ranking when you click Apply. Days or months without sales are omitted. Gross sales include postage, unknown customers and repeated lines. Orders count distinct invoice IDs. Product order counts overlap.
2. Select November 2011 and France. Choose Stock codes. Code 23084 should lead at £2,737.12. Try the PNG chart and CSV table downloads. The metric selector changes only the trend. The table ranks by gross sales.
3. In the sidebar choose the October–November comparison. Expand How this was calculated after completion. The sidebar uses the UCI database and remembers supported filters. Selecting a model applies to subsequent sidebar questions only. Download the model via its launcher first. The separate EDA page uses the launcher's original setting. Some reports are deterministic. The comparison can fall back to rules when Ollama is unavailable.
4. Switch to File explorer. Choose sample.csv, group by Region and sum Revenue. South totals 3,400 and North totals 2,300. Choose Month for an automatic line plot. Categories default to bars. The file sidebar supports top N groups, summary and missing counts via local rules. Uploads never replace the database or enter an LLM prompt. Reload to clear file data from the page.
5. EDA & investigations opens the prior retail analysis workspace.

## File limits
Use trusted UTF-8 CSV or first-sheet XLSX with a single unique nonblank header row. Maximum 10 MB, 50,000 data rows, 100 columns. Use plain numeric cells and ISO dates (YYYY-MM-DD or YYYY-MM). A numeric measure requires every nonblank cell to parse as a number. XLSX formulas use stored results when present and are not recalculated. Blank numeric entries are omitted except for row counts. Charts show up to 120 chronological or 15 ranked categories. The CSV includes all groups. The file explorer does not support general text-to-SQL, workbook joins or arbitrary statistical tests. File chats are temporary.

## Project files
dashboard.py aggregates the UCI data via SQLite. index.html, style.css and main.js implement the dashboard. Bundled browser libraries include Plotly basic, ExcelJS and Papa Parse with licenses in licenses/. research.html retains the earlier workspace. Run python -m unittest with OLLAMA_MODEL unset for 23 tests. Older results CSVs are historical Phase 2 benchmarks.

## Explore data
The research page uses the bundled UCI dataset. Click Explore data or submit Run EDA. Switch between Distribution, Quality, Outliers, Relationships and Customer test. Inspect analysis SQL and download the full JSON to reproduce results. The first run scans the ledger. Later requests reuse statistics until the database timestamp changes.

- Quality uses all original rows. A repeat matches all eight source fields. Flags overlap and no duplicate is removed.
- Sales distributions use positive quantity and price, excluding C invoices. Unit prices retain decimals. Rounding to pence can produce zero-value lines. Histograms include lower boundaries. Standard deviations use n−1. Quartiles interpolate on (n−1)p. Tukey fences use 1.5 IQR.
- Pearson correlations and country shares describe gross lines. Bulk purchases and mathematical dependence of line value on quantity and unit price affect correlations.
- Customer test compares mean total gross spending over the observation period for identified UK versus other single-country buyers. Each buyer is counted once. Null distribution uses 999 seeded random allocations preserving group sizes, with a plus-one correction. Exchangeability is an assumption. Missing IDs, observation periods, wholesale buyers and country mix limit interpretation. This is exploratory.
- Python computes all metrics. Qwen optionally selects which verified observation to show first. No model is needed for EDA. The dashboard is specific to this dataset and does not import arbitrary files.

## Phase 3 demonstration
Click Investigate sales. Open Agent activity to see executed steps, elapsed time and data quality. Switch from Countries to Stock codes. Inspect SQL displays the queries and bound dates. Export downloads the selected breakdown including both months and changes in GBP.

- What drove the change in sales from October to November 2011?
- Compare sales in June and September 2011 by country
- Compare sales in December 2010 and January 2011 by product

Use two full English month names, one shared year or two explicit years. The earlier month is always the baseline. Coverage ends at November 2011 for comparisons. December 2011 is incomplete. Comparisons cover all countries and only gross sales. No country filters or profit calculations on this route. Missing customer IDs do not prevent gross sales analysis. Changes measure contributions, not causal effects.

## Phase 3 design
team.py runs a sequential conditional LangGraph. A supervisor dispatches specialists from a validated task list. The planner checks Qwen's proposed breakdown against explicit question terms. A quality check counts missing values on raw lines. The ledger computes independent monthly totals and invoice counts. Country and product specialists run only when requested, defaulting to both. The critic rejects discrepancies using integer pence. The report step lets Qwen prioritise computed findings without inventing values. Chart and CSV rendering happen in index.html.

One shared Qwen model makes two constrained choices. The other steps are deterministic Python and SQL. If the model is unavailable during a comparison, the dashboard identifies rule-based decisions. The model-free launcher works without LangGraph. See screens/dashboard.png for the tested live example. Run python -m unittest with OLLAMA_MODEL unset for all 23 checks. Phase 2 CSVs in evidence/ below are historical, not a Phase 3 benchmark.

## Windows
For 16 GB systems Start7B.cmd selects qwen2.5:7b with 4096 context tokens on CPU. The first download is about 4.7 GB. Use StartAI.cmd for the smaller 1.5B model and 2048 tokens. Use only one launcher at a time. The instructions below refer to the smaller model.
- For the full AI workflow install Ollama for Windows from https://ollama.com/download/windows and launch Ollama. Double-click StartAI.cmd. First use downloads Qwen 2.5 1.5B (~986 MB) if missing and installs LangGraph in .venv. No API key. The model is not bundled.
- For the quick version double-click StartOffline.cmd. The launcher installs reporting dependencies on first use. This path uses rules and makes no model calls.
- On a laptop with 8 GB RAM close extra tabs. The AI version requests CPU inference with four threads, 2,048 context tokens, up to 160 output tokens and two minutes of model retention. The server queues requests one at a time. If memory is tight, stop the app and run ollama stop qwen2.5:1.5b before using offline mode.

## Phase 2 regression benchmark from PowerShell
After the AI launcher has installed dependencies, stop the app and run

    Remove-Item Env:OLLAMA_MODEL -ErrorAction SilentlyContinue
    .\.venv\Scripts\python.exe -m unittest
    .\.venv\Scripts\python.exe benchmark.py
    $env:OLLAMA_MODEL="qwen2.5:1.5b"
    .\.venv\Scripts\python.exe benchmark.py

The benchmark replaces the corresponding results CSV. It independently aggregates raw lines in Python and checks the final SQL totals and plan fields. It uses 5 metrics across 8 markets and 2 months. These are structured checks, not a representative sample of all user questions. Time includes query planning and SQL, excluding reference preparation and browser rendering. Each CSV includes per-question routing and timings.

## Single-question pipeline
app.py serves the dashboard and five fixed reports. For other questions analyst.py runs schema inspection, planning, SQL compilation and execution via LangGraph or standard Python. The model predicts a constrained JSON plan. Only known metrics, groups and validated parameters reach SQL. A deterministic parser checks recognised phrasing. If the model disagrees, the rule plan wins and the dashboard reports a correction. Otherwise an invalid model-only plan gets one retry. Inspect SQL shows the final plan, query and parameters. CSV includes all result rows.

The planner asks for missing years and ranking counts. It can still misinterpret unsupported wording or ignore filters, especially outside the rule grammar. Review the displayed scope. The five fixed shortcuts use fixed SQL and bypass the model. The three additional examples use the dynamic pipeline. No automatic correction of database outages or data quality issues.
## Try these questions
- Top 10 customers who spent over £5000 and were inactive for 3 months
- Top 5 products in France in November 2011 by sales
- Monthly orders in Germany
- Unique customers by country in 2011
- Top 8 countries by cancellations
- Units sold in Spain in 2011-05

## Walkthrough

Choose one metric and at most one grouping, one country and one calendar month or year. Top N is 1–100. Inactivity and minimum spend apply to lifetime customer sales only. Inactive for 3 months means no qualifying purchases on or after 9 September 2011 through 9 December 2011. Gross spending ignores cancellations so it may overstate retained revenue. Stock codes include postage. Unique customer and invoice counts should not be added across groups. This original planner supports single-table requests. Offline matching supports limited wording.
## Data and reproduction
D. Chen (2015), Online Retail, UCI Machine Learning Repository, https://doi.org/10.24432/C5BW33 under https://creativecommons.org/licenses/by/4.0/ . Converted workbook to SQLite, preserved all lines and added rounded line totals in pence. Gross sales include positive-price positive-quantity non-C lines including postage. Cancellation value is separate. Missing customer IDs retained. There are 5,268 repeated rows beyond first occurrences. Without a unique line ID we cannot assume these are errors.

To rebuild, stop the app and run `py -m pip install pandas openpyxl` then `py prepare.py`. This replaces retail.db. Original ZIP SHA256 f5385cbb54bbebf7196389109c6b0621faab0c304e3702548165e71c84aede8b. For GitHub omit retail.db and retail.zip and keep this attribution and rebuild instructions.

## Historical Phase 2 CPU benchmark on Linux, Ollama 0.6.8, Qwen 2.5 1.5B, LangGraph 1.3.3

- live • 50/50 final results matched. Mean 2.767 s, median 2.494 s, maximum 11.767 s. Ollama / LangGraph (46), Ollama + rule correction / LangGraph (4)
- offline • 50/50 final results matched. Mean 0.161 s, median 0.151 s, maximum 0.332 s. Offline rules / LangGraph (50)
