"""RetailMind MCP tool handlers (stdlib-testable; no MCP SDK required).

These wrap existing analytics modules without changing HTTP routes or UI paths.
Agents call them through mcp_server.py (stdio). Raw model SQL is never executed.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable

import bootstrap
import connections
import rag
import sandbox

ROOT = Path(__file__).resolve().parent
SERVER_NAME = "retailmind"
SERVER_VERSION = "2.5.0"

TOOL_DEFS: list[dict[str, Any]] = [
    {
        "name": "health",
        "description": (
            "RetailMind MCP health: ledger/snapshot presence, connection count, "
            "RAG store summary, and sandbox session count."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "list_connections",
        "description": (
            "List registered database connections (builtin UCI plus any local "
            "SQLite/MSSQL entries). Passwords are never returned."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "inspect_schema",
        "description": (
            "Inspect tables/columns for a connection id (default uci) or an "
            "active sandbox session token from sandbox_load."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "connection_id": {
                    "type": "string",
                    "description": "Connection id from list_connections (e.g. uci).",
                },
                "sandbox_token": {
                    "type": "string",
                    "description": "Sandbox session token from sandbox_load.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "ask_sql",
        "description": (
            "Text-to-SQL on a connection (UCI or registered DB) or a sandbox "
            "session. Offline rules or Ollama emit a JSON plan; Python validates "
            "and compiles parameterised SELECT only."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {
                    "type": "string",
                    "description": "Aggregate question, e.g. Top 5 Country by sum of Quantity.",
                },
                "connection_id": {
                    "type": "string",
                    "description": "Connection id (default uci when no sandbox_token).",
                },
                "sandbox_token": {
                    "type": "string",
                    "description": "Sandbox token; when set, connection_id is ignored.",
                },
            },
            "required": ["question"],
            "additionalProperties": False,
        },
    },
    {
        "name": "sandbox_load",
        "description": (
            "Load a project-relative CSV/SQLite/XLSX into a temporary sandbox "
            "session (same as /dataset). Returns token + schema summary."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Project-relative path (default sample.csv).",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "rag_ingest",
        "description": (
            "Ingest a business document into the local RAG store. Prefer a "
            "project path (e.g. examples/return_policy.md) or inline text. "
            "Returns an ingest summary (not full document body)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Project-relative or absolute path to a document.",
                },
                "text": {
                    "type": "string",
                    "description": "Inline document text when path is omitted.",
                },
                "filename": {
                    "type": "string",
                    "description": "Filename for inline text (default notes.md).",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "rag_ask",
        "description": (
            "Ask a question over ingested business documents with citations. "
            "Separate from SQL analytics — retrieved text is never executed."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "Document question."},
                "top_k": {
                    "type": "integer",
                    "description": "Number of passages to retrieve (default 5).",
                },
            },
            "required": ["question"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rag_summary",
        "description": (
            "Summarise the local RAG store: document count, chunk count, "
            "embedder, and per-document metadata (no full text)."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


def _error(message: str) -> str:
    return _json({"ok": False, "error": str(message)})


def _ok(data: Any) -> str:
    if isinstance(data, dict):
        out = dict(data)
        out.setdefault("ok", True)
        return _json(out)
    return _json({"ok": True, "result": data})


def _schema_summary(schema: dict) -> dict[str, Any]:
    tables = []
    for table in schema.get("tables") or []:
        tables.append(
            {
                "name": table.get("name"),
                "row_count": table.get("row_count"),
                "columns": [
                    {"name": c.get("name"), "kind": c.get("kind"), "type": c.get("type")}
                    for c in (table.get("columns") or [])
                ],
            }
        )
    return {"tables": tables, "table_count": len(tables)}


def ensure_ledger() -> Path:
    """Restore packaged retail.db when missing (same as app startup)."""
    return bootstrap.restore(ROOT)


def health(_: dict[str, Any] | None = None) -> str:
    ensure_ledger()
    ledger = ROOT / "retail.db"
    snapshot = ROOT / "snapshot.json"
    homepage = ROOT / "web" / "index.html"
    listing = connections.list_connections()
    try:
        rag_info = rag.status()
    except Exception as e:  # pragma: no cover - defensive
        rag_info = {"error": str(e)}
    with sandbox._lock:
        sandbox._purge_expired()
        sessions = len(sandbox._sessions)
    return _ok(
        {
            "status": "ok" if ledger.is_file() and snapshot.is_file() and homepage.is_file() else "degraded",
            "server": SERVER_NAME,
            "version": SERVER_VERSION,
            "ledger": ledger.is_file(),
            "snapshot": snapshot.is_file(),
            "homepage": homepage.is_file(),
            "connections": len(listing.get("connections") or []),
            "sandbox_sessions": sessions,
            "rag": {
                "documents": rag_info.get("documents"),
                "chunks": rag_info.get("chunks"),
                "embedder": rag_info.get("embedder"),
                "vector_backend": rag_info.get("vector_backend"),
            },
            "note": (
                "MCP tools wrap the same plan→validate→parameterised SQL and local "
                "RAG paths as the HTTP UI. Existing /dataset, /connections and /docs "
                "routes are unchanged."
            ),
        }
    )


def list_connections_tool(_: dict[str, Any] | None = None) -> str:
    ensure_ledger()
    return _ok(connections.list_connections())


def inspect_schema_tool(args: dict[str, Any] | None = None) -> str:
    args = args or {}
    token = (args.get("sandbox_token") or "").strip()
    connection_id = (args.get("connection_id") or "").strip()
    if token and connection_id:
        raise ValueError("Pass either connection_id or sandbox_token, not both.")
    if token:
        session = sandbox.get_session(token)
        return _ok(
            {
                "source": "sandbox",
                "token": token,
                "filename": session.get("filename"),
                "schema": _schema_summary(session["schema"]),
            }
        )
    ensure_ledger()
    cid = connection_id or "uci"
    info = connections.inspect_schema(cid)
    return _ok(
        {
            "source": "connection",
            "id": info["id"],
            "name": info["name"],
            "driver": info["driver"],
            "readonly": info.get("readonly", True),
            "schema": _schema_summary(info["schema"]),
        }
    )


def ask_sql(args: dict[str, Any] | None = None) -> str:
    args = args or {}
    question = args.get("question")
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question is required.")
    token = (args.get("sandbox_token") or "").strip()
    connection_id = (args.get("connection_id") or "").strip()
    if token and connection_id:
        raise ValueError("Pass either connection_id or sandbox_token, not both.")
    if token:
        result = sandbox.ask(token, question.strip())
        return _ok(
            {
                "source": "sandbox",
                "token": token,
                "title": result.get("title"),
                "note": result.get("note"),
                "rows": result.get("rows"),
                "sql": result.get("sql"),
                "plan": result.get("plan"),
                "mode": result.get("mode"),
            }
        )
    ensure_ledger()
    cid = connection_id or "uci"
    result = connections.ask(cid, question.strip())
    return _ok(
        {
            "source": "connection",
            "connection_id": cid,
            "title": result.get("title"),
            "note": result.get("note"),
            "rows": result.get("rows"),
            "sql": result.get("sql"),
            "plan": result.get("plan"),
            "mode": result.get("mode"),
        }
    )


def sandbox_load(args: dict[str, Any] | None = None) -> str:
    args = args or {}
    path = (args.get("path") or "sample.csv").strip() or "sample.csv"
    session = sandbox.load_path(path)
    return _ok(
        {
            "token": session["token"],
            "filename": session.get("filename"),
            "schema": _schema_summary(session["schema"]),
            "dashboard_kpis": len((session.get("dashboard") or {}).get("kpis") or []),
            "help": session.get("help"),
        }
    )


def rag_ingest(args: dict[str, Any] | None = None) -> str:
    args = args or {}
    path = (args.get("path") or "").strip()
    text = args.get("text")
    filename = (args.get("filename") or "notes.md").strip() or "notes.md"
    if path and text:
        raise ValueError("Pass either path or text, not both.")
    if path:
        # Prefer project-relative paths for demos; absolute paths allowed for local ops.
        p = Path(path)
        if not p.is_absolute():
            p = (ROOT / p).resolve()
            try:
                p.relative_to(ROOT)
            except ValueError as e:
                raise ValueError("Relative path must stay inside the project directory.") from e
        else:
            p = p.resolve()
        info = rag.ingest_path(p)
    elif isinstance(text, str) and text.strip():
        info = rag.ingest_text(filename, text)
    else:
        raise ValueError("Provide path or non-empty text.")
    doc = info.get("document") or {}
    return _ok(
        {
            "document": {
                "id": doc.get("id"),
                "filename": doc.get("filename"),
                "chunks": doc.get("chunks"),
                "chars": doc.get("chars"),
                "bytes": doc.get("bytes"),
                "preview": doc.get("preview"),
            },
            "embedder": info.get("embedder"),
            "vector_backend": info.get("vector_backend"),
            "store": info.get("store"),
            "note": "Ingest summary only — full document text is not returned.",
        }
    )


def rag_ask(args: dict[str, Any] | None = None) -> str:
    args = args or {}
    question = args.get("question")
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question is required.")
    top_k = args.get("top_k")
    kwargs: dict[str, Any] = {}
    if top_k is not None and top_k != "":
        kwargs["top_k"] = int(top_k)
    result = rag.ask(question.strip(), **kwargs)
    citations = [
        {
            "n": c.get("n"),
            "filename": c.get("filename"),
            "doc_id": c.get("doc_id"),
            "score": c.get("score"),
            "excerpt": c.get("excerpt"),
        }
        for c in (result.get("citations") or [])
    ]
    return _ok(
        {
            "answer": result.get("answer"),
            "mode": result.get("mode"),
            "citations": citations,
            "embedder": result.get("embedder"),
            "vector_backend": result.get("vector_backend"),
            "note": result.get("note"),
        }
    )


def rag_summary(_: dict[str, Any] | None = None) -> str:
    listing = rag.list_documents()
    docs = listing.get("documents") or []
    # list_documents replaces "documents" int with a list; rebuild a compact summary.
    compact = [
        {
            "id": d.get("id"),
            "filename": d.get("filename"),
            "chunks": d.get("chunks"),
            "chars": d.get("chars"),
            "preview": d.get("preview"),
        }
        for d in docs
        if isinstance(d, dict)
    ]
    return _ok(
        {
            "documents": len(compact),
            "chunks": listing.get("chunks"),
            "embedder": listing.get("embedder"),
            "vector_backend": listing.get("vector_backend"),
            "store_dir": listing.get("store_dir"),
            "items": compact,
            "note": listing.get("note"),
        }
    )


HANDLERS: dict[str, Callable[[dict[str, Any] | None], str]] = {
    "health": health,
    "list_connections": list_connections_tool,
    "inspect_schema": inspect_schema_tool,
    "ask_sql": ask_sql,
    "sandbox_load": sandbox_load,
    "rag_ingest": rag_ingest,
    "rag_ask": rag_ask,
    "rag_summary": rag_summary,
}


def call_tool(name: str, arguments: dict[str, Any] | None = None) -> str:
    """Dispatch a tool by name. Always returns a JSON string (ok or error)."""
    handler = HANDLERS.get(name)
    if handler is None:
        return _error(f"Unknown tool '{name}'.")
    try:
        return handler(arguments or {})
    except Exception as e:
        return _error(str(e))


def tool_names() -> list[str]:
    return [t["name"] for t in TOOL_DEFS]
