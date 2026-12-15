# RetailMind | Version 2 • FastAPI backend (item 7)

Parallel **FastAPI** process with generated **OpenAPI** docs for the key analytics routes. The existing stdlib HTTP server (`app.py`) continues to serve the browser UI on port **8765**. This API defaults to port **8766**.

## Why a second process

- `app.py` already uses `/docs` for the Documents (RAG) HTML page.
- FastAPI’s interactive Swagger UI also wants `/docs`.
- Keeping servers separate avoids path clashes and leaves the Phase 1–10 UI untouched.

RAG HTTP paths on the FastAPI process are therefore under `/rag/*` (not `/docs/*`). Dataset, connections, ask and memory paths mirror the UI server.

## Install and run

From the project root (Python 3.12):

```bash
python -m pip install -r requirements.txt   # includes api-requirements.txt
python bootstrap.py                         # restore retail.db if needed
python api.py                               # or: python -m uvicorn api:app --host 127.0.0.1 --port 8766
```

OpenAPI UI: [http://127.0.0.1:8766/docs](http://127.0.0.1:8766/docs) · ReDoc: [http://127.0.0.1:8766/redoc](http://127.0.0.1:8766/redoc) · schema: `/openapi.json`.

Environment:

| Variable | Default | Meaning |
| --- | --- | --- |
| `RETAIL_API_BIND` | `127.0.0.1` (falls back to `RETAIL_BIND`) | Bind address |
| `RETAIL_API_PORT` | `8766` | API port |
| `OLLAMA_MODEL` | empty | Default offline rules |

Keep the UI available separately with `python app.py` when you need the dashboard.

## Route groups

| Tag | Paths | Same logic as |
| --- | --- | --- |
| health | `GET /health`, `GET /config` | `app.py` readiness + markets |
| ask | `POST /ask`, `/chat`, `/overview` | UCI analysis / chat / overview |
| dataset | `GET /sandbox`, `POST /sandbox/load\|ask\|dashboard\|drop` | Dataset SQL sandbox |
| connections | `GET /connections/list\|{id}/schema\|{id}/test`, `POST /connections/*` | Multi-DB registry |
| rag | `GET /rag/list`, `POST /rag/ingest\|ask\|drop` | Document RAG (`/docs/*` on UI server) |
| memory | `GET /memory/list`, `POST /memory/search\|drop\|clear\|remember` | Semantic memory |

Safety is unchanged: plans are validated; only parameterised `SELECT`s run; RAG text is never executed as SQL; connection passwords are never returned.

## Tests

```bash
OLLAMA_MODEL= RETAIL_RAG_FORCE_HASH=1 RETAIL_MEMORY_FORCE_HASH=1 \
  python -m unittest tests.test_api -v
```

## Out of scope

HITL approval flows, authentication / multi-tenant hardening, and Kannada localisation. MCP stdio (`mcp_server.py`) and the `app.py` UI paths are unchanged.
