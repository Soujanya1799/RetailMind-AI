"""FastAPI entrypoint for RetailMind AI."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.requests import Request

from retailmind import __version__
from retailmind.agents.graph import run_analysis
from retailmind.analytics.anomaly import detect_sales_anomalies
from retailmind.analytics.eda import data_quality_report, profile_dataset
from retailmind.analytics.forecast import forecast_sales
from retailmind.analytics.viz import chart_for_result
from retailmind.config import HOST, PORT
from retailmind.db.connection import ensure_database, get_connection
from retailmind.db.schema import inspect_schema
from retailmind.llm.ollama_client import llm_available
from retailmind.reports.export import export_csv, export_html_report
from retailmind.sql.pipeline import answer_question
from retailmind.sql.rule_planner import SHORTCUTS

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = Jinja2Templates(directory=str(ROOT / "dashboard" / "templates"))
STATIC = ROOT / "dashboard" / "static"

app = FastAPI(
    title="RetailMind AI",
    description="Autonomous Multi-Agent Data Analytics Platform",
    version=__version__,
)
if STATIC.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


class AskRequest(BaseModel):
    question: str = Field(..., min_length=3)
    prefer_llm: bool = False
    use_agents: bool = True
    shortcut: str | None = None


@app.on_event("startup")
def _startup() -> None:
    ensure_database()


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    return TEMPLATES.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "version": __version__,
            "llm_available": llm_available(),
            "shortcuts": list(SHORTCUTS.keys()),
        },
    )


@app.get("/api/health")
def health() -> dict[str, Any]:
    db = ensure_database()
    return {
        "status": "ok",
        "version": __version__,
        "database": str(db),
        "llm_available": llm_available(),
    }


@app.get("/api/schema")
def schema() -> dict[str, Any]:
    with get_connection() as conn:
        return inspect_schema(conn)


@app.get("/api/quality")
def quality() -> dict[str, Any]:
    with get_connection() as conn:
        return data_quality_report(conn)


@app.get("/api/eda")
def eda() -> dict[str, Any]:
    with get_connection() as conn:
        return profile_dataset(conn)


@app.get("/api/forecast")
def forecast(country: str | None = None, horizon: int = Query(3, ge=1, le=12)) -> dict[str, Any]:
    with get_connection() as conn:
        return forecast_sales(conn, horizon=horizon, country=country)


@app.get("/api/anomalies")
def anomalies(country: str | None = None) -> dict[str, Any]:
    with get_connection() as conn:
        return detect_sales_anomalies(conn, country=country)


@app.get("/api/shortcuts")
def shortcuts() -> dict[str, Any]:
    return {k: v.to_dict() for k, v in SHORTCUTS.items()}


@app.post("/api/ask")
def ask(body: AskRequest) -> dict[str, Any]:
    question = body.question.strip()
    with get_connection() as conn:
        if body.use_agents:
            analysis = run_analysis(conn, question, prefer_llm=body.prefer_llm)
            result = analysis.get("result") or {}
            chart = analysis.get("chart") or chart_for_result(
                analysis.get("plan") or {}, result.get("rows")
            )
            return {**analysis, "chart": chart}
        # Lightweight SQL-only path
        payload = answer_question(
            conn,
            question,
            prefer_llm=body.prefer_llm,
            shortcut=body.shortcut,
        )
        payload["chart"] = chart_for_result(payload.get("plan") or {}, payload.get("rows"))
        payload["engine"] = "sql_pipeline"
        return payload


@app.post("/api/export/html")
def export_html(body: AskRequest) -> dict[str, Any]:
    with get_connection() as conn:
        analysis = run_analysis(conn, body.question, prefer_llm=body.prefer_llm)
        path = export_html_report(analysis)
    return {"path": str(path), "summary": (analysis.get("report") or {}).get("executive_summary")}


@app.post("/api/export/csv")
def export_csv_endpoint(body: AskRequest) -> StreamingResponse:
    with get_connection() as conn:
        payload = answer_question(conn, body.question, prefer_llm=False, shortcut=body.shortcut)
    rows = payload.get("rows")
    if isinstance(rows, dict):
        # pick products or countries
        rows = rows.get("products") or rows.get("countries") or []
    buffer = io.StringIO()
    if not rows:
        buffer.write("message\nNo rows\n")
    else:
        writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=retailmind.csv"},
    )


def main() -> None:
    import uvicorn

    ensure_database()
    uvicorn.run("retailmind.api.app:app", host=HOST, port=PORT, reload=False)


if __name__ == "__main__":
    main()
