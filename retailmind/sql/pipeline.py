"""End-to-end question → plan → SQL → answer pipeline."""

from __future__ import annotations

import sqlite3
from typing import Any

import pandas as pd

from retailmind.sql.builder import build_comparison_queries, build_sql
from retailmind.sql.executor import rows_to_records, run_query
from retailmind.sql.models import QueryPlan
from retailmind.sql.rule_planner import SHORTCUTS, plan_from_question
from retailmind.sql.validator import validate_plan


def _try_llm_plan(question: str) -> QueryPlan | None:
    try:
        from retailmind.llm.ollama_client import llm_available, plan_with_llm

        if not llm_available():
            return None
        raw = plan_with_llm(question)
        if not raw:
            return None
        plan = validate_plan(raw)
        plan.source = "llm"
        return plan
    except Exception:
        return None


def create_plan(question: str, prefer_llm: bool = True) -> QueryPlan:
    if prefer_llm:
        llm_plan = _try_llm_plan(question)
        if llm_plan and llm_plan.intent != "unknown":
            return llm_plan
    return validate_plan(plan_from_question(question))


def _summarise(plan: QueryPlan, df: pd.DataFrame, extra: dict[str, Any] | None = None) -> str:
    extra = extra or {}
    if plan.intent == "period_comparison":
        a = extra.get("period_a", {})
        b = extra.get("period_b", {})
        sa = float(a.get("sales_gbp") or 0)
        sb = float(b.get("sales_gbp") or 0)
        delta = sb - sa
        pct = (delta / sa * 100.0) if sa else 0.0
        return (
            f"Sales moved from £{sa:,.2f} ({plan.date.start}–{plan.date.end}) "
            f"to £{sb:,.2f} ({plan.compare_date.start if plan.compare_date else '?'}–"
            f"{plan.compare_date.end if plan.compare_date else '?'}), "
            f"a change of £{delta:,.2f} ({pct:+.1f}%)."
        )
    if df.empty:
        return "No rows matched the filters for this question."
    if plan.intent == "inactive_customers":
        n = len(df)
        top = df.iloc[0]
        return (
            f"Found {n} inactive customers (showing top {min(n, plan.limit)}). "
            f"Most inactive in view: customer {int(top['CustomerID'])} "
            f"({int(top['days_inactive'])} days, lifetime £{float(top['lifetime_sales']):,.2f})."
        )
    if plan.intent in {"top_products", "top_countries", "top_customers"}:
        col = df.columns[0]
        val = df.iloc[0].get("metric_value", df.iloc[0].iloc[-1])
        return f"Top result: {df.iloc[0][col]} with metric value {float(val):,.2f}."
    if "sales_gbp" in df.columns:
        return f"Total sales £{float(df.iloc[0]['sales_gbp']):,.2f} across the selected filters."
    return f"Returned {len(df)} row(s)."


def execute_plan(conn: sqlite3.Connection, plan: QueryPlan) -> dict[str, Any]:
    """Run a validated plan and return a structured result payload."""
    plan = validate_plan(plan)
    result: dict[str, Any] = {
        "plan": plan.to_dict(),
        "sql": [],
        "rows": [],
        "summary": "",
        "meta": {},
    }

    if plan.intent in {"eda_overview", "forecast_sales", "anomaly_sales"}:
        # Handled by analytics modules; SQL path returns monthly sales backbone
        backbone = plan.model_copy(deep=True)
        backbone.intent = "sales_by_month"
        built = build_sql(backbone)
        df = run_query(conn, built)
        result["sql"].append({"label": built.label, "sql": built.sql, "params": built.params})
        result["rows"] = rows_to_records(df)
        result["summary"] = "Analytics intent deferred to specialised modules; monthly backbone attached."
        result["meta"]["analytics_intent"] = plan.intent
        return result

    if plan.intent == "period_comparison":
        q_a, q_b = build_comparison_queries(plan)
        df_a = run_query(conn, q_a)
        df_b = run_query(conn, q_b)
        result["sql"].append({"label": q_a.label, "sql": q_a.sql, "params": q_a.params})
        result["sql"].append({"label": q_b.label, "sql": q_b.sql, "params": q_b.params})
        a = rows_to_records(df_a)[0] if not df_a.empty else {}
        b = rows_to_records(df_b)[0] if not df_b.empty else {}
        result["meta"]["period_a"] = a
        result["meta"]["period_b"] = b
        # Drivers: top countries and products for period B (and optionally delta)
        driver_plan = plan.model_copy(deep=True)
        driver_plan.intent = "top_countries"
        driver_plan.date = plan.compare_date or plan.date
        driver_plan.limit = plan.limit
        built_c = build_sql(driver_plan)
        df_c = run_query(conn, built_c)
        result["sql"].append({"label": "drivers_countries", "sql": built_c.sql, "params": built_c.params})
        driver_plan.intent = "top_products"
        built_p = build_sql(driver_plan)
        df_p = run_query(conn, built_p)
        result["sql"].append({"label": "drivers_products", "sql": built_p.sql, "params": built_p.params})
        result["rows"] = {
            "countries": rows_to_records(df_c),
            "products": rows_to_records(df_p),
        }
        result["summary"] = _summarise(plan, df_b, {"period_a": a, "period_b": b})
        return result

    built = build_sql(plan)
    df = run_query(conn, built)
    result["sql"].append({"label": built.label, "sql": built.sql, "params": built.params})
    result["rows"] = rows_to_records(df)
    result["summary"] = _summarise(plan, df)
    result["meta"]["row_count"] = int(len(df))
    return result


def answer_question(
    conn: sqlite3.Connection,
    question: str,
    prefer_llm: bool = True,
    shortcut: str | None = None,
) -> dict[str, Any]:
    if shortcut and shortcut in SHORTCUTS:
        plan = validate_plan(SHORTCUTS[shortcut])
    else:
        plan = create_plan(question, prefer_llm=prefer_llm)
        # Self-correction: if confidence very low, try a safer default
        if plan.confidence < 0.3:
            plan = validate_plan(plan_from_question(question))
    payload = execute_plan(conn, plan)
    payload["question"] = question
    return payload
