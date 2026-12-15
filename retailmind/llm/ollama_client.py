"""Optional Ollama client. Core demo must work when this is unavailable."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from retailmind.config import OLLAMA_BASE_URL, OLLAMA_MODEL, USE_LLM
from retailmind.db.schema import SCHEMA_DESCRIPTION

_PLAN_SCHEMA_HINT = """
Return ONLY a JSON object with keys:
intent (one of: top_products, top_countries, top_customers, sales_summary, sales_by_month,
period_comparison, inactive_customers, returns_summary, order_count, eda_overview,
forecast_sales, anomaly_sales, unknown),
metric (sales|quantity|orders|customers|avg_order_value),
country (string|null), countries (array), product_query (string|null),
date: {start, end} as YYYY-MM-DD or null,
compare_date: {start, end} or null,
limit (1-100), as_of (YYYY-MM-DD|null), inactive_days (int),
include_returns (bool), notes (string), confidence (0-1).
Do not invent SQL. Do not include markdown fences.
"""


def llm_available() -> bool:
    if USE_LLM == "never":
        return False
    try:
        with httpx.Client(base_url=OLLAMA_BASE_URL, timeout=2.0) as client:
            r = client.get("/api/tags")
            if r.status_code != 200:
                return False
            if USE_LLM == "always":
                return True
            names = [m.get("name", "") for m in r.json().get("models", [])]
            return any(OLLAMA_MODEL.split(":")[0] in n for n in names) or bool(names)
    except Exception:
        return False


def _extract_json(text: str) -> dict[str, Any] | None:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", text)
        if not m:
            return None
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            return None


def plan_with_llm(question: str) -> dict[str, Any] | None:
    """Ask Ollama for a structured plan. Returns None on any failure."""
    if USE_LLM == "never":
        return None
    cols = ", ".join(c["name"] for c in SCHEMA_DESCRIPTION["columns"])
    prompt = (
        f"You are a retail analytics query planner for SQLite table `lines` "
        f"with columns: {cols}.\n"
        f"{_PLAN_SCHEMA_HINT}\n"
        f"User question: {question}\n"
    )
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.1},
    }
    try:
        with httpx.Client(base_url=OLLAMA_BASE_URL, timeout=60.0) as client:
            r = client.post("/api/generate", json=payload)
            r.raise_for_status()
            data = r.json()
            return _extract_json(data.get("response", ""))
    except Exception:
        return None
