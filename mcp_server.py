#!/usr/bin/env python3
"""RetailMind local MCP server (stdio).

Exposes analytics tools for Cursor / Claude Desktop without changing the HTTP UI.

Install (optional but recommended):
    python -m pip install -r mcp-requirements.txt

Run:
    python mcp_server.py

Cursor MCP config example is in docs/V2_MCP.md.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import mcp_tools


def _desc(name: str) -> str:
    for item in mcp_tools.TOOL_DEFS:
        if item["name"] == name:
            return item["description"]
    return name


def _build_fastmcp():
    """Official MCP Python SDK (FastMCP) entry when `mcp` is installed."""
    from mcp.server.fastmcp import FastMCP

    server = FastMCP(
        mcp_tools.SERVER_NAME,
        instructions=(
            "RetailMind local analytics MCP. Use list_connections / inspect_schema / "
            "ask_sql for Text-to-SQL (UCI, registered DBs, or sandbox). Use sandbox_load "
            "before sandbox ask_sql. Use rag_ingest / rag_ask / rag_summary for business "
            "documents. Prefer health first. Numbers come from validated parameterised "
            "SQL or cited document passages — never invent ledger totals."
        ),
    )

    @server.tool(name="health", description=_desc("health"))
    def health() -> str:
        return mcp_tools.health({})

    @server.tool(name="list_connections", description=_desc("list_connections"))
    def list_connections() -> str:
        return mcp_tools.list_connections_tool({})

    @server.tool(name="inspect_schema", description=_desc("inspect_schema"))
    def inspect_schema(connection_id: str = "", sandbox_token: str = "") -> str:
        return mcp_tools.inspect_schema_tool(
            {"connection_id": connection_id, "sandbox_token": sandbox_token}
        )

    @server.tool(name="ask_sql", description=_desc("ask_sql"))
    def ask_sql(
        question: str,
        connection_id: str = "",
        sandbox_token: str = "",
    ) -> str:
        return mcp_tools.ask_sql(
            {
                "question": question,
                "connection_id": connection_id,
                "sandbox_token": sandbox_token,
            }
        )

    @server.tool(name="sandbox_load", description=_desc("sandbox_load"))
    def sandbox_load(path: str = "sample.csv") -> str:
        return mcp_tools.sandbox_load({"path": path})

    @server.tool(name="rag_ingest", description=_desc("rag_ingest"))
    def rag_ingest(path: str = "", text: str = "", filename: str = "notes.md") -> str:
        args: dict[str, Any] = {"filename": filename}
        if path:
            args["path"] = path
        if text:
            args["text"] = text
        return mcp_tools.rag_ingest(args)

    @server.tool(name="rag_ask", description=_desc("rag_ask"))
    def rag_ask(question: str, top_k: int = 5) -> str:
        return mcp_tools.rag_ask({"question": question, "top_k": top_k})

    @server.tool(name="rag_summary", description=_desc("rag_summary"))
    def rag_summary() -> str:
        return mcp_tools.rag_summary({})

    return server


def _run_stdio_jsonrpc() -> None:
    """Minimal MCP-compatible stdio JSON-RPC loop when the SDK is unavailable.

    Speaks initialize / tools/list / tools/call / notifications/initialized so
    Cursor or Claude Desktop can still attach. Prefer installing mcp-requirements.txt.
    """
    # Line-delimited JSON-RPC (one message per line) — common for simple demos.
    # Also accept Content-Length framed messages used by some MCP clients.
    def read_message() -> dict[str, Any] | None:
        header = b""
        while True:
            line = sys.stdin.buffer.readline()
            if not line:
                return None
            if line in (b"\r\n", b"\n") and header:
                break
            if b":" not in line and not header:
                # Naked JSON line mode
                try:
                    return json.loads(line.decode("utf-8"))
                except json.JSONDecodeError:
                    continue
            header += line
        length = 0
        for raw in header.split(b"\n"):
            if raw.lower().startswith(b"content-length:"):
                length = int(raw.split(b":", 1)[1].strip())
        body = sys.stdin.buffer.read(length)
        return json.loads(body.decode("utf-8"))

    def write_message(payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        sys.stdout.buffer.write(
            f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw
        )
        sys.stdout.buffer.flush()

    def reply(req_id: Any, result: Any) -> None:
        write_message({"jsonrpc": "2.0", "id": req_id, "result": result})

    def fail(req_id: Any, code: int, message: str) -> None:
        write_message(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": code, "message": message},
            }
        )

    while True:
        msg = read_message()
        if msg is None:
            break
        method = msg.get("method")
        req_id = msg.get("id")
        params = msg.get("params") or {}
        if method == "initialize":
            reply(
                req_id,
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {
                        "name": mcp_tools.SERVER_NAME,
                        "version": mcp_tools.SERVER_VERSION,
                    },
                },
            )
        elif method == "notifications/initialized" or method == "initialized":
            continue
        elif method == "ping":
            reply(req_id, {})
        elif method == "tools/list":
            reply(req_id, {"tools": mcp_tools.TOOL_DEFS})
        elif method == "tools/call":
            name = params.get("name") or ""
            arguments = params.get("arguments") or {}
            text = mcp_tools.call_tool(name, arguments)
            # Surface handler errors as isError when ok is false.
            try:
                parsed = json.loads(text)
                is_error = isinstance(parsed, dict) and parsed.get("ok") is False
            except json.JSONDecodeError:
                is_error = False
            reply(
                req_id,
                {
                    "content": [{"type": "text", "text": text}],
                    "isError": is_error,
                },
            )
        elif req_id is not None:
            fail(req_id, -32601, f"Method not found: {method}")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    transport = "stdio"
    if "--transport" in argv:
        i = argv.index("--transport")
        if i + 1 < len(argv):
            transport = argv[i + 1]
    force_fallback = "--fallback" in argv or os_getenv_fallback()

    if transport != "stdio":
        print(
            "Only stdio transport is supported in this portfolio build.",
            file=sys.stderr,
        )
        return 2

    if not force_fallback:
        try:
            server = _build_fastmcp()
        except ImportError:
            print(
                "mcp package not installed; using built-in stdio JSON-RPC fallback. "
                "Install with: python -m pip install -r mcp-requirements.txt",
                file=sys.stderr,
            )
            _run_stdio_jsonrpc()
            return 0
        server.run(transport="stdio")
        return 0

    _run_stdio_jsonrpc()
    return 0


def os_getenv_fallback() -> bool:
    import os

    return os.getenv("RETAIL_MCP_FALLBACK", "").strip() in {"1", "true", "yes"}


if __name__ == "__main__":
    raise SystemExit(main())
