"""V2 item 7 — FastAPI OpenAPI backend alongside the stdlib UI server.

Exposes health, ask/SQL, dataset (sandbox), connections, RAG and memory as
documented JSON routes. The browser UI continues to run via ``app.py`` on port
8765; this process defaults to 8766. HITL, auth and Kannada are out of scope.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from threading import Lock
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)

import bootstrap
import connections
import memory
import rag
import sandbox
import telemetry as monitor
from dashboard import MODELS, markets, overview

API_VERSION = "2.7.0"
query_lock = Lock()
DEFAULT_MODEL = os.getenv("OLLAMA_MODEL", "")

TAGS_METADATA = [
    {"name": "health", "description": "Readiness of ledger, snapshot and homepage."},
    {"name": "ask", "description": "UCI text-to-SQL / analysis (plan → validate → SQL)."},
    {"name": "dataset", "description": "Arbitrary upload sandbox (Dataset SQL)."},
    {"name": "connections", "description": "Multi-DB registry (SQLite + MSSQL)."},
    {"name": "rag", "description": "Local document ingest and cited answers."},
    {"name": "memory", "description": "Semantic long-term memory store."},
]


def _ensure_cwd() -> None:
    os.chdir(ROOT)
    bootstrap.restore(ROOT)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    _ensure_cwd()
    yield


app = FastAPI(
    title="RetailMind API",
    description=(
        "OpenAPI surface for RetailMind V2 analytics. Numbers come from "
        "parameterised SQL compiled after plan validation — never from raw "
        "model SQL. Document RAG and semantic memory are separate local stores. "
        "Keep the UI on `python app.py` (port 8765); run this API with uvicorn "
        "(default port 8766). Trusted local use only — no authentication."
    ),
    version=API_VERSION,
    openapi_tags=TAGS_METADATA,
    lifespan=_lifespan,
    contact={"name": "RetailMind", "url": "https://github.com/Soujanya1799/RetailMind-AI"},
    license_info={"name": "See repository NOTICE.md"},
)


# ----- request bodies (OpenAPI) -------------------------------------------------


class AskBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    q: str = Field(..., min_length=1, max_length=400, description="Natural-language question.")
    model: str = Field("", description="Empty string for offline rules, or a local Qwen tag.")


class ChatBody(AskBody):
    memory: dict[str, Any] = Field(default_factory=dict, description="Prior-turn compact plan.")


class OverviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: str = Field(..., examples=["2011-11-01"])
    end: str = Field(..., examples=["2011-11-30"])
    country: str = Field("", description="Empty for all markets.")


class SandboxLoadBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = "upload.csv"
    content_b64: str | None = None
    csv_text: str | None = None
    path: str | None = Field(None, description="Project-relative path for local demos/tests.")


class SandboxTokenBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str
    model: str = ""
    q: str | None = Field(None, max_length=400)
    table: str | None = None


class ConnectionAddBody(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    name: str = ""
    driver: str = "sqlite"
    persist: bool = False


class ConnectionIdBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    persist: bool = False
    password: str | None = None
    q: str | None = Field(None, max_length=400)
    model: str = ""


class RagIngestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = "upload.txt"
    content_b64: str | None = None
    text: str | None = None
    path: str | None = None


class RagAskBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    q: str = Field(..., min_length=1, max_length=400)
    model: str = ""
    top_k: int | None = Field(None, ge=1, le=20)


class RagDropBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    all: bool = False


class MemorySearchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    q: str = Field(..., min_length=1)
    top_k: int | None = Field(None, ge=1, le=50)


class MemoryDropBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    all: bool = False


class MemoryRememberBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    q: str = Field(..., min_length=1, description="Question or cue.")
    insight: str = Field(..., min_length=1)
    source: str = "manual"
    title: str = ""
    scope: str = ""
    preview: str = ""


# ----- helpers ------------------------------------------------------------------


def _check_model(model: str) -> None:
    if model not in MODELS:
        raise HTTPException(status_code=400, detail="Unsupported model")


@contextmanager
def _ollama_model(model: str):
    _check_model(model)
    old = os.environ.get("OLLAMA_MODEL")
    os.environ["OLLAMA_MODEL"] = model
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("OLLAMA_MODEL", None)
        else:
            os.environ["OLLAMA_MODEL"] = old


def _ok(data: Any) -> JSONResponse:
    return JSONResponse(content=data)


def _err(exc: Exception, status: int = 200) -> JSONResponse:
    """Match stdlib app.py: many domain errors still return JSON with error key."""
    monitor.fail(exc)
    return JSONResponse(content={"error": str(exc)}, status_code=status)


def _analyse(q: str) -> dict[str, Any]:
    from app import analyse

    return analyse(q)


# ----- health / config ----------------------------------------------------------


@app.get("/health", tags=["health"], summary="Application readiness")
def health():
    _ensure_cwd()
    try:
        with monitor.closing(sqlite3.connect("file:retail.db?mode=ro", uri=True)) as db:
            ready = (
                db.execute("SELECT 1 FROM lines LIMIT 1").fetchone()
                and Path("snapshot.json").is_file()
                and Path("web/index.html").is_file()
            )
    except sqlite3.Error:
        ready = False
    if not ready:
        raise HTTPException(status_code=503, detail="Application data unavailable")
    listing = connections.list_connections()
    try:
        rag_info = rag.status()
    except Exception as e:  # pragma: no cover
        rag_info = {"error": str(e)}
    try:
        mem_info = memory.status()
    except Exception as e:  # pragma: no cover
        mem_info = {"error": str(e)}
    with sandbox._lock:
        sandbox._purge_expired()
        sessions = len(sandbox._sessions)
    return {
        "status": "ok",
        "api": "fastapi",
        "version": API_VERSION,
        "ui_note": "Browser UI remains on app.py (default :8765).",
        "connections": len(listing.get("connections") or []),
        "sandbox_sessions": sessions,
        "rag": {
            "documents": rag_info.get("documents"),
            "chunks": rag_info.get("chunks"),
            "embedder": rag_info.get("embedder"),
            "vector_backend": rag_info.get("vector_backend"),
        },
        "memory": {
            "memories": mem_info.get("memories"),
            "embedder": mem_info.get("embedder"),
        },
    }


@app.get("/config", tags=["health"], summary="Markets and default model")
def config():
    _ensure_cwd()
    return {"markets": markets(), "model": DEFAULT_MODEL or os.getenv("OLLAMA_MODEL", "")}


# ----- ask / SQL (UCI) ----------------------------------------------------------


@app.post("/ask", tags=["ask"], summary="Standalone UCI analysis")
def ask_route(body: AskBody):
    with monitor.request("/api/ask"):
        try:
            with query_lock, _ollama_model(body.model):
                result = _analyse(body.q)
                result = memory.enrich_result(body.q, result, source="uci_ask")
            if isinstance(result, dict) and result.get("error"):
                monitor.fail(Exception(result["error"]))
            else:
                monitor.check_result(result)
            return _ok(result)
        except HTTPException:
            raise
        except Exception as e:
            return _err(e)


@app.post("/chat", tags=["ask"], summary="UCI chat with compact turn memory")
def chat_route(body: ChatBody):
    from conversation import respond

    with monitor.request("/api/chat"):
        try:
            with query_lock, _ollama_model(body.model):
                try:
                    result = respond(body.q, body.memory or {}, _analyse)
                except Exception as ask_exc:
                    result = {"error": str(ask_exc)}
                result = memory.enrich_result(body.q, result, source="uci_chat")
            if isinstance(result, dict) and result.get("error"):
                monitor.fail(Exception(result["error"]))
            else:
                monitor.check_result(result)
            return _ok(result)
        except HTTPException:
            raise
        except Exception as e:
            return _err(e)


@app.post("/overview", tags=["ask"], summary="Filtered UCI overview aggregates")
def overview_route(body: OverviewBody):
    with monitor.request("/api/overview"):
        try:
            return _ok(overview(body.start, body.end, body.country))
        except Exception as e:
            return _err(e)


# ----- dataset (sandbox) --------------------------------------------------------


@app.get("/sandbox", tags=["dataset"], summary="Sandbox session metadata")
def sandbox_get(token: str = Query(..., min_length=1)):
    try:
        return _ok(sandbox.get_session(token))
    except Exception as e:
        return _err(e)


@app.post("/sandbox/load", tags=["dataset"], summary="Load CSV/SQLite/XLSX sandbox")
def sandbox_load(body: SandboxLoadBody):
    with monitor.request("/api/sandbox/load"):
        try:
            with query_lock:
                if body.path:
                    result = sandbox.load_path(body.path)
                elif body.content_b64 is not None:
                    result = sandbox.load_b64(body.filename or "upload.csv", body.content_b64)
                elif body.csv_text is not None:
                    result = sandbox.load_bytes(
                        body.filename or "upload.csv",
                        str(body.csv_text).encode("utf-8"),
                    )
                else:
                    raise ValueError("Provide content_b64, csv_text or path.")
            return _ok(result)
        except Exception as e:
            return _err(e)


@app.post("/sandbox/ask", tags=["dataset"], summary="Text-to-SQL on sandbox schema")
def sandbox_ask(body: SandboxTokenBody):
    if not body.q or not str(body.q).strip():
        raise HTTPException(status_code=400, detail="q is required")
    with monitor.request("/api/sandbox/ask"):
        try:
            with query_lock, _ollama_model(body.model):
                result = sandbox.ask(body.token, body.q)
                result = memory.enrich_result(body.q, result, source="sandbox")
            return _ok(result)
        except HTTPException:
            raise
        except Exception as e:
            return _err(e)


@app.post("/sandbox/dashboard", tags=["dataset"], summary="Rebuild auto dashboard")
def sandbox_dashboard(body: SandboxTokenBody):
    with monitor.request("/api/sandbox/dashboard"):
        try:
            with query_lock:
                result = sandbox.dashboard_for(body.token, body.table)
            return _ok(result)
        except Exception as e:
            return _err(e)


@app.post("/sandbox/drop", tags=["dataset"], summary="Drop sandbox session")
def sandbox_drop(body: SandboxTokenBody):
    with monitor.request("/api/sandbox/drop"):
        try:
            with query_lock:
                result = sandbox.drop_session(body.token)
            return _ok(result)
        except Exception as e:
            return _err(e)


# ----- connections --------------------------------------------------------------


@app.get("/connections/list", tags=["connections"], summary="List connections")
def connections_list():
    try:
        return _ok(connections.list_connections())
    except Exception as e:
        return _err(e)


@app.get("/connections/{connection_id}/schema", tags=["connections"], summary="Inspect schema")
def connections_schema(connection_id: str):
    try:
        return _ok(connections.inspect_schema(connection_id))
    except Exception as e:
        return _err(e)


@app.get("/connections/{connection_id}/test", tags=["connections"], summary="Probe connectivity")
def connections_test(connection_id: str):
    try:
        return _ok(connections.test_connection(connection_id))
    except Exception as e:
        return _err(e)


@app.post("/connections/add", tags=["connections"], summary="Register a connection")
def connections_add(body: ConnectionAddBody):
    with monitor.request("/api/connections/add"):
        try:
            payload = body.model_dump()
            persist = bool(payload.pop("persist", False))
            with query_lock:
                result = connections.add_connection(payload, persist=persist)
            return _ok(result)
        except Exception as e:
            return _err(e)


@app.post("/connections/remove", tags=["connections"], summary="Remove a connection")
def connections_remove(body: ConnectionIdBody):
    with monitor.request("/api/connections/remove"):
        try:
            with query_lock:
                result = connections.remove_connection(body.id, persist=body.persist)
            return _ok(result)
        except Exception as e:
            return _err(e)


@app.post("/connections/password", tags=["connections"], summary="Set in-memory MSSQL password")
def connections_password(body: ConnectionIdBody):
    with monitor.request("/api/connections/password"):
        try:
            with query_lock:
                result = connections.set_session_password(body.id, body.password or "")
            return _ok(result)
        except Exception as e:
            return _err(e)


@app.post("/connections/ask", tags=["connections"], summary="Text-to-SQL on a connection")
def connections_ask(body: ConnectionIdBody):
    if not body.q or not str(body.q).strip():
        raise HTTPException(status_code=400, detail="q is required")
    with monitor.request("/api/connections/ask"):
        try:
            with query_lock, _ollama_model(body.model):
                result = connections.ask(body.id, body.q)
                result = memory.enrich_result(body.q, result, source="connections")
            return _ok(result)
        except HTTPException:
            raise
        except Exception as e:
            return _err(e)


# ----- RAG (paths under /rag to leave FastAPI /docs for Swagger) ----------------


@app.get("/rag/list", tags=["rag"], summary="List ingested documents")
def rag_list():
    try:
        return _ok(rag.list_documents())
    except Exception as e:
        return _err(e)


@app.post("/rag/ingest", tags=["rag"], summary="Ingest a document")
def rag_ingest(body: RagIngestBody):
    with monitor.request("/api/rag/ingest"):
        try:
            with query_lock:
                if body.path:
                    result = rag.ingest_path(body.path)
                elif body.content_b64 is not None:
                    result = rag.ingest_b64(body.filename or "upload.txt", body.content_b64)
                elif body.text is not None:
                    result = rag.ingest_text(body.filename or "notes.md", str(body.text))
                else:
                    raise ValueError("Provide content_b64, text or path.")
            return _ok(result)
        except Exception as e:
            return _err(e)


@app.post("/rag/ask", tags=["rag"], summary="Ask over documents with citations")
def rag_ask(body: RagAskBody):
    with monitor.request("/api/rag/ask"):
        try:
            with query_lock, _ollama_model(body.model):
                result = rag.ask(body.q, top_k=body.top_k)
            return _ok(result)
        except HTTPException:
            raise
        except Exception as e:
            return _err(e)


@app.post("/rag/drop", tags=["rag"], summary="Drop one document or clear store")
def rag_drop(body: RagDropBody):
    with monitor.request("/api/rag/drop"):
        try:
            with query_lock:
                if body.all:
                    result = rag.reset_store()
                else:
                    result = rag.drop_document(body.id or "")
            return _ok(result)
        except Exception as e:
            return _err(e)


# ----- memory -------------------------------------------------------------------


@app.get("/memory/list", tags=["memory"], summary="List semantic memories")
def memory_list():
    try:
        return _ok(memory.list_memories())
    except Exception as e:
        return _err(e)


@app.post("/memory/search", tags=["memory"], summary="Retrieve related memories")
def memory_search(body: MemorySearchBody):
    with monitor.request("/api/memory/search"):
        try:
            with query_lock:
                result = memory.retrieve(body.q, top_k=body.top_k)
            return _ok(result)
        except Exception as e:
            return _err(e)


@app.post("/memory/drop", tags=["memory"], summary="Drop one memory or clear all")
def memory_drop(body: MemoryDropBody):
    with monitor.request("/api/memory/drop"):
        try:
            with query_lock:
                if body.all:
                    result = memory.clear_all()
                else:
                    result = memory.drop_memory(body.id or "")
            return _ok(result)
        except Exception as e:
            return _err(e)


@app.post("/memory/clear", tags=["memory"], summary="Clear the memory store")
def memory_clear():
    with monitor.request("/api/memory/clear"):
        try:
            with query_lock:
                result = memory.clear_all()
            return _ok(result)
        except Exception as e:
            return _err(e)


@app.post("/memory/remember", tags=["memory"], summary="Manually store an insight")
def memory_remember(body: MemoryRememberBody):
    with monitor.request("/api/memory/remember"):
        try:
            with query_lock:
                result = memory.remember(
                    body.q,
                    body.insight,
                    source=body.source,
                    title=body.title,
                    scope=body.scope,
                    preview=body.preview,
                )
            return _ok(result)
        except Exception as e:
            return _err(e)


# ----- entrypoint ---------------------------------------------------------------


def main() -> None:
    import uvicorn

    _ensure_cwd()
    host = os.getenv("RETAIL_API_BIND", os.getenv("RETAIL_BIND", "127.0.0.1"))
    port = int(os.getenv("RETAIL_API_PORT", "8766"))
    print(
        f"RetailMind FastAPI on {host}:{port} — OpenAPI UI http://127.0.0.1:{port}/docs",
        flush=True,
    )
    uvicorn.run("api:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
