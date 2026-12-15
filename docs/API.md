# Local API

Base URL `http://127.0.0.1:8765`. POST requests require `Content-Type: application/json`. Use a JSON object unless otherwise specified. Requests are synchronous. The API is intended for trusted local use. No authentication is provided.

For IDE agents, the optional **stdio MCP server** (`python mcp_server.py`) exposes equivalent tools (`list_connections`, `inspect_schema`, `ask_sql`, `sandbox_load`, `rag_*`, `health`) without changing these HTTP routes. See [V2_MCP.md](V2_MCP.md).

For a machine-readable OpenAPI surface, run the parallel **FastAPI** process (`python api.py`, default `http://127.0.0.1:8766`) and open `/docs`. RAG routes there are `/rag/*` so Swagger can own `/docs`. See [V2_FASTAPI.md](V2_FASTAPI.md). The routes below remain the UI server (`app.py` on port 8765).

## GET routes

| Route | Response |
| --- | --- |
| /health | 200 and {"status":"ok"} when the ledger, snapshot and homepage exist. 503 otherwise. Model availability is separate. |
| /config | markets array and default model |
| /snapshot.json | Precomputed weekly series, risk, segments, flags and item pairs |
| /metrics | Latest 1,000 local events, benchmark cases and resource readings |
| /, /dataset, /connections, /docs, /memory, /research, /predictions, /reports, /monitor | Browser pages |
| /sandbox?token=… | Active sandbox session metadata, schema and current auto dashboard |
| /connections/list | Registered connections (no passwords) |
| /connections/{id}/schema | Schema inspect for a connection |
| /connections/{id}/test | Connectivity probe |
| /docs/list | Ingested documents and RAG store status |
| /memory/list | Semantic long-term memories and store status |

## POST requests

| Path | Example body | Result |
| --- | --- | --- |
| /overview | {"start":"2011-11-01","end":"2011-11-30","country":"France"} | Inclusive date range. Use an empty country for all markets. Returns totals, series, stock codes and market rows. |
| /ask | {"q":"Monthly orders in Germany","model":""} | Standalone analysis with columns, notes and SQL where applicable |
| /chat | {"q":"Top 10 products by revenue","model":"","memory":{}} | Answer and compact memory for the next turn |
| / | "Run EDA" | Research interface using the launcher's default model |
| /sandbox/load | {"filename":"sample.csv","content_b64":"…"} | Create sandbox DB; returns token + schema + `dashboard` (KPIs/charts). Also accepts `csv_text` or project-relative `path` for local demos/tests. |
| /sandbox/ask | {"token":"…","q":"Top 5 Region by sum of Revenue","model":""} | Plan → validate → parameterised SQL on the uploaded schema |
| /sandbox/dashboard | {"token":"…","table":"data"} | Rebuild auto dashboard for the session; optional `table` for multi-table uploads |
| /sandbox/drop | {"token":"…"} | Delete the sandbox session and temp database |
| /connections/add | {"id":"demo","name":"Demo","driver":"sqlite","path":"…","persist":false} | Register SQLite or MSSQL (`password` is memory-only; use `password_env` for `.env`) |
| /connections/remove | {"id":"demo","persist":true} | Remove a non-builtin connection |
| /connections/password | {"id":"mssql_local","password":"…"} | Set in-memory MSSQL password (never written to disk) |
| /connections/ask | {"id":"uci","q":"Top 5 Country by sum of Quantity","model":""} | Plan → validate → parameterised SQL on the selected connection |
| /docs/ingest | {"filename":"policy.md","content_b64":"…"} | Add a document to the local vector store. Also accepts `text` or project-relative `path`. |
| /docs/ask | {"q":"What is the return window for electronics?","model":""} | Retrieve top chunks and answer with citations (`mode` extractive or ollama). |
| /docs/drop | {"id":"…"} or {"all":true} | Remove one document or clear the store |
| /memory/search | {"q":"Germany orders early on"} | Ranked recalled insights with scores |
| /memory/drop | {"id":"…"} or {"all":true} | Remove one memory or clear the store |
| /memory/clear | {"all":true} | Empty the semantic memory store |
| /memory/remember | {"q":"…","insight":"…","source":"manual"} | Manual insert (tests / tooling) |
| /report | {"a":"2011-10","b":"2011-11","market":"","template":"management","ai":false} | Preview, sheet list, page descriptions and a temporary ticket |
| /report | {"ticket":"replace-with-preview-ticket","ext":"pdf"} | Binary attachment. Also accepts pptx, xlsx and zip. |

Model values are an empty string for rules, qwen2.5:1.5b or qwen2.5:7b. Queries must be 1–400 characters. Retail requests are capped at 12,288 bytes. Sandbox uploads may be larger (base64 of files up to 10 MB). Document uploads may be larger (base64 of files up to 5 MB). Check for an error field even when HTTP status is 200. A clarify field indicates a follow-up is required. Report failures return HTTP 400. Preview tickets expire after 15 minutes or eviction from a six-entry cache. Sandbox sessions expire after one hour. Document RAG persists under `rag_store/` until dropped and never executes SQL. Semantic memory persists under `memory_store/` until cleared. Successful `/chat`, `/ask`, `/sandbox/ask` and `/connections/ask` responses may include `recalled` memories and `memory_stored`.

## Reproduce a two-turn request

Run in a second Python process while the app is running.

~~~python
import json
from urllib.request import Request, urlopen

def post(path, payload):
    request = Request("http://127.0.0.1:8765" + path,
                      data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=180) as response:
        obj = json.load(response)
    if "error" in obj:
        raise ValueError(obj["error"])
    return obj

first = post("/chat", {"model": "", "q": "Top 5 products in Germany by sales"})
second = post("/chat", {"model": "", "q": "Compare it with France",
                         "memory": first["memory"]})
print(second["aligned"])  # code, Germany, France, France minus Germany
~~~

The Overview **File explorer** stays browser-only and does not call these routes. **Dataset SQL** (`/dataset`) uses `/sandbox/*` and never writes to `retail.db`. **Connections** (`/connections`) uses `/connections/*` against the local registry; passwords are not returned by the API. The optional chat appendix is sent only when selected in Reports.

## Sandbox example

~~~python
import json
from urllib.request import Request, urlopen

def post(path, payload):
    request = Request("http://127.0.0.1:8765" + path,
                      data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=60) as response:
        obj = json.load(response)
    if "error" in obj:
        raise ValueError(obj["error"])
    return obj

session = post("/sandbox/load", {"path": "sample.csv"})
answer = post("/sandbox/ask", {
    "token": session["token"],
    "model": "",
    "q": "Top 5 Region by sum of Revenue",
})
print(answer["rows"], answer["sql"])
~~~
