# Architecture

A single Python process serves the web UI. The optional language model proposes structured parameters. Python validates fields, compiles parameterised SQL and computes every reported number. SQL uses a read-only database connection. The browser sends the previous plan for supported follow-ups.

~~~mermaid
flowchart TD
  UI["Browser"] -->|Retail question| API["Python HTTP server"]
  UI -->|CSV or XLSX| Local["Browser only File explorer"]
  UI -->|Dataset SQL upload| SandboxAPI["/sandbox load ask"]
  UI -->|Connections| ConnAPI["/connections ask"]
  UI -->|Documents| RagAPI["/docs ingest ask"]
  UI -->|Memory| MemUI["/memory list clear"]
  API --> Context["Validate chat context"]
  Context -->|Single report| Plan["Plan and validate"]
  Context -->|Two months| Team["Investigation supervisor"]
  Plan <-->|Optional JSON| Model["Local Ollama"]
  Team <-->|Bounded choices| Model
  Plan --> SQL["SQL compiler"]
  Team --> Queries["Ledger and group queries"]
  Queries --> DB[("Read-only retail.db")]
  SQL --> DB
  SandboxAPI --> SandPlan["Schema plan validate"]
  SandPlan --> SandSQL["Parameterised SELECT"]
  SandSQL --> SandDB[("Temp sandbox DB")]
  ConnAPI --> ConnReg["Connection registry"]
  ConnReg --> ConnSQL["Dialect parameterised SELECT"]
  ConnSQL --> ConnDB[("SQLite files / MSSQL")]
  RagAPI --> RagStore["Chunk embed retrieve"]
  RagStore --> Vectors[("Local rag_store vectors")]
  RagStore <-->|Optional answer| Model
  API --> MemStore["Semantic memory embed retrieve"]
  SandboxAPI --> MemStore
  ConnAPI --> MemStore
  MemStore --> MemDB[("memory_store SQLite")]
  MemUI --> MemStore
  Cursor["Cursor / Claude MCP"] -->|stdio| Mcp["mcp_server.py"]
  Mcp --> ConnReg
  Mcp --> SandPlan
  Mcp --> RagStore
  API --> Logs[("monitor.sqlite")]
  API --> Reports["Report builder"]
  Reports --> Snapshot["Historical snapshot"]
  Reports --> DB
~~~

Version 2 Dataset SQL (`sandbox.py`, `/dataset`) reuses the plan → validate → parameterised SQL pattern on an uploaded schema. It does not modify `retail.db`. See [V2_DATASET_SQL.md](V2_DATASET_SQL.md).

Version 2 FastAPI (`api.py`, default port 8766) exposes the same analytics modules through OpenAPI while `app.py` keeps serving the browser UI on 8765. See [V2_FASTAPI.md](V2_FASTAPI.md).

Version 2 semantic memory (`memory.py`, `/memory`) stores compact insights from successful Q&A/SQL answers with local embeddings and retrieves them on later asks. Separate from Document RAG and Phase 7 browser follow-up plans. See [V2_MEMORY.md](V2_MEMORY.md).

Version 2 Connections (`connections.py`, `/connections`) registers SQLite and MSSQL targets with secrets via `.env` / `password_env`. See [V2_CONNECTIONS.md](V2_CONNECTIONS.md).

Version 2 Auto dashboard (`auto_dashboard.py`) profiles sandbox tables after upload and returns KPIs/charts with `/sandbox/load` and `/sandbox/dashboard`. See [V2_AUTO_DASHBOARD.md](V2_AUTO_DASHBOARD.md).

Version 2 Document RAG (`rag.py`, `/docs`) ingests PDF/TXT/MD into a local vector store and answers with citations. It does not query `retail.db` or sandbox SQL. See [V2_RAG.md](V2_RAG.md).

Version 2 MCP (`mcp_tools.py`, `mcp_server.py`) exposes the same connection / sandbox / RAG handlers over stdio for Cursor and Claude Desktop. HTTP routes and UI paths are unchanged. See [V2_MCP.md](V2_MCP.md).

## Investigation path

~~~mermaid
flowchart TD
  Plan["Parse months and breakdown"] --> Data["Audit missing fields"]
  Data --> Totals["Compute monthly totals"]
  Totals --> Select{"Requested dimension"}
  Select -->|Country| C["Country contributions"]
  Select -->|Product| P["Stock code contributions"]
  Select -->|Both| B["Country then stock code"]
  C --> Check{"Reconciles to pence?"}
  P --> Check
  B --> Check
  Check -->|Yes| Report["Rank verified facts"]
  Check -->|No| Stop["Withhold report"]
~~~

The supervisor consumes a bounded task queue. The two model-assisted steps choose a breakdown and a lead finding. Deterministic specialists handle SQL, statistics, reconciliation and charts. A standard Python path runs the same workflow if LangGraph is unavailable. Serialisation protects process-wide model selection and limits competing inference requests.

## Data lifecycle

- bootstrap.py checks the uncompressed archive digest on first restore. Existing databases are left untouched. prepare.py is an optional UCI rebuild. Back up an existing database before running it.
- The dashboard caches a small number of aggregates. Restart after dataset changes. Model snapshots are refreshed only by running train.py.
- Browser storage holds 10 threads of up to 30 summaries. The optional report appendix sends one selected thread to the local process. Preview data expires after 15 minutes or earlier eviction.
- The last 1,000 request counters and timings persist separately. Logs exclude SQL text and user questions. Benchmark files contain the fixed evaluation prompts.
