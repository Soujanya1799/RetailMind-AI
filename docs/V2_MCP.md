# RetailMind | Version 2 • MCP server (item 5)

Expose RetailMind analytics tools to **Cursor** or **Claude Desktop** through a local **stdio MCP server**. The browser UI and HTTP routes (`/`, `/dataset`, `/connections`, `/docs`, …) stay unchanged.

## Tools

| Tool | Purpose |
| --- | --- |
| `health` | Ledger/snapshot presence, connection count, RAG store summary, sandbox sessions |
| `list_connections` | Builtin UCI + registered SQLite/MSSQL connections (no passwords) |
| `inspect_schema` | Tables/columns for `connection_id` (default `uci`) or `sandbox_token` |
| `ask_sql` | Text-to-SQL on a connection or sandbox session (plan → validate → parameterised SELECT) |
| `sandbox_load` | Load project-relative CSV/SQLite/XLSX (default `sample.csv`); returns token |
| `rag_ingest` | Ingest a project path or inline text; returns ingest **summary** only |
| `rag_ask` | Ask over ingested documents with citations |
| `rag_summary` | Document/chunk counts and per-document metadata |

Safety matches the HTTP paths: identifiers come from schema whitelists; raw model SQL is never executed; RAG text is never compiled as SQL.

## Install and run

From the project root (Python 3.12):

```bash
python -m pip install -r requirements.txt
python -m pip install -r mcp-requirements.txt   # official MCP SDK
python bootstrap.py                             # restore retail.db if needed
python mcp_server.py                            # stdio — started by the MCP host
```

Without the SDK, `mcp_server.py` still speaks a Content-Length JSON-RPC fallback (`RETAIL_MCP_FALLBACK=1` forces it). Prefer the official package for Cursor.

Smoke the handlers without an MCP host:

```bash
OLLAMA_MODEL= RETAIL_RAG_FORCE_HASH=1 python -m unittest tests.test_mcp -v
```

## Connect from Cursor

1. Install dependencies as above.
2. Open **Cursor Settings → MCP** (or edit your MCP config JSON).
3. Add a server entry that launches this repo’s `mcp_server.py` with the project venv:

```json
{
  "mcpServers": {
    "retailmind": {
      "command": "/absolute/path/to/RetailMind-AI/.venv/bin/python",
      "args": ["/absolute/path/to/RetailMind-AI/mcp_server.py"],
      "env": {
        "OLLAMA_MODEL": "",
        "RETAIL_RAG_FORCE_HASH": "1"
      }
    }
  }
}
```

On Windows use `.venv\\Scripts\\python.exe` and backslash paths (or forward slashes).

4. Reload MCP / restart Cursor. Confirm tools such as `health` and `list_connections` appear.
5. Example agent flow:
   - `health`
   - `list_connections` → `inspect_schema` with `connection_id: "uci"`
   - `ask_sql` with `question: "Top 3 Country by sum of Quantity"`
   - `sandbox_load` → `ask_sql` with the returned `sandbox_token`
   - `rag_ingest` with `path: "examples/return_policy.md"` → `rag_ask`

## Connect from Claude Desktop

Add the same `mcpServers.retailmind` block to Claude’s config (`claude_desktop_config.json`). Restart Claude Desktop after saving.

## Relationship to the web app

| Surface | Process | Notes |
| --- | --- | --- |
| Browser UI | `python app.py` on `:8765` | Unchanged by this item |
| MCP tools | `python mcp_server.py` (stdio child of Cursor) | Same Python modules (`connections`, `sandbox`, `rag`) |

You do **not** need `app.py` running for MCP Text-to-SQL / RAG tools. Sandbox sessions and the RAG store are process-local to the MCP server (separate from a concurrent `app.py` unless they share `RETAIL_RAG_DIR`).

## Tests

```bash
OLLAMA_MODEL= RETAIL_RAG_FORCE_HASH=1 python -m unittest tests.test_mcp -v
```

Handler tests do not require the `mcp` package. With the SDK installed, an optional import check covers FastMCP construction.

## Out of scope (this item)

HITL approval flows, authentication and Kannada localisation. FastAPI OpenAPI is a separate process — see [V2_FASTAPI.md](V2_FASTAPI.md).
