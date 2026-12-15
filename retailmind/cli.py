"""CLI entrypoints for RetailMind AI."""

from __future__ import annotations

import argparse
import json

from retailmind.agents.graph import run_analysis
from retailmind.config import HOST, PORT
from retailmind.db.connection import ensure_database, get_connection
from retailmind.sql.pipeline import answer_question


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="retailmind", description="RetailMind AI CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_serve = sub.add_parser("serve", help="Start the FastAPI dashboard")
    p_serve.add_argument("--host", default=HOST)
    p_serve.add_argument("--port", type=int, default=PORT)

    p_ask = sub.add_parser("ask", help="Ask a question (offline-capable)")
    p_ask.add_argument("question")
    p_ask.add_argument("--agents", action="store_true", default=True)
    p_ask.add_argument("--no-agents", action="store_true")
    p_ask.add_argument("--llm", action="store_true")

    p_prep = sub.add_parser("prepare-db", help="Decompress packaged SQLite database")
    p_prep.add_argument("--force", action="store_true")

    args = parser.parse_args(argv)

    if args.cmd == "prepare-db":
        path = ensure_database(force=args.force)
        print(path)
        return

    if args.cmd == "serve":
        import uvicorn

        ensure_database()
        uvicorn.run("retailmind.api.app:app", host=args.host, port=args.port, reload=False)
        return

    if args.cmd == "ask":
        ensure_database()
        use_agents = not args.no_agents
        with get_connection() as conn:
            if use_agents:
                out = run_analysis(conn, args.question, prefer_llm=args.llm)
            else:
                out = answer_question(conn, args.question, prefer_llm=args.llm)
        print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
