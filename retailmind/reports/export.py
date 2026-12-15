"""Export analysis results to HTML / CSV / Excel."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from retailmind.config import EXPORT_DIR


def _ensure_export_dir() -> Path:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    return EXPORT_DIR


def export_csv(rows: Any, name: str = "result") -> Path:
    path = _ensure_export_dir() / f"{name}.csv"
    if isinstance(rows, dict):
        # flatten first list value
        for v in rows.values():
            if isinstance(v, list):
                rows = v
                break
        else:
            rows = [rows]
    df = pd.DataFrame(rows or [])
    df.to_csv(path, index=False)
    return path


def export_excel(rows: Any, name: str = "result") -> Path:
    path = _ensure_export_dir() / f"{name}.xlsx"
    if isinstance(rows, dict):
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            for sheet, data in rows.items():
                pd.DataFrame(data or []).to_excel(writer, sheet_name=str(sheet)[:31], index=False)
        return path
    pd.DataFrame(rows or []).to_excel(path, index=False)
    return path


def export_html_report(analysis: dict[str, Any], name: str | None = None) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    name = name or f"retailmind-report-{stamp}"
    path = _ensure_export_dir() / f"{name}.html"
    report = analysis.get("report") or {}
    findings = analysis.get("findings") or report.get("findings") or []
    plan = analysis.get("plan") or {}
    summary = report.get("executive_summary") or ""
    result = analysis.get("result") or {}
    rows_preview = result.get("rows")
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <title>RetailMind AI Report</title>
  <style>
    body {{ font-family: Georgia, 'Times New Roman', serif; margin: 2rem; color: #1a1a1a; background: #faf8f5; }}
    h1 {{ font-size: 1.8rem; letter-spacing: -0.02em; }}
    .meta {{ color: #555; margin-bottom: 1.5rem; }}
    .card {{ background: white; border: 1px solid #e5e0d8; padding: 1rem 1.25rem; margin: 1rem 0; }}
    ul {{ line-height: 1.5; }}
    pre {{ background: #f0ebe3; padding: 0.75rem; overflow: auto; font-size: 0.85rem; }}
    table {{ border-collapse: collapse; width: 100%; font-size: 0.9rem; }}
    th, td {{ border: 1px solid #ddd; padding: 0.4rem 0.6rem; text-align: left; }}
    th {{ background: #f5f1ea; }}
  </style>
</head>
<body>
  <h1>RetailMind AI — Analysis Report</h1>
  <p class="meta">Generated {stamp} (UTC) · Intent: {plan.get('intent', 'n/a')}</p>
  <div class="card">
    <h2>Question</h2>
    <p>{analysis.get('question', '')}</p>
  </div>
  <div class="card">
    <h2>Executive summary</h2>
    <p>{summary}</p>
  </div>
  <div class="card">
    <h2>Findings</h2>
    <ul>{''.join(f'<li>{f}</li>' for f in findings)}</ul>
  </div>
  <div class="card">
    <h2>Plan</h2>
    <pre>{json.dumps(plan, indent=2)}</pre>
  </div>
  <div class="card">
    <h2>Result preview</h2>
    <pre>{json.dumps(rows_preview, indent=2, default=str)[:8000]}</pre>
  </div>
</body>
</html>
"""
    path.write_text(html, encoding="utf-8")
    return path


def dataframe_from_sql_export(conn, built_sql: str, params: list[Any], path: Path) -> Path:
    df = pd.read_sql_query(built_sql, conn, params=params)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, quoting=csv.QUOTE_MINIMAL)
    return path
