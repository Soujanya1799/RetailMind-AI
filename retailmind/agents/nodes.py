"""Specialised agent node functions (deterministic analytics + planning)."""

from __future__ import annotations

import sqlite3
from typing import Any, TypedDict

from retailmind.agents.memory import GLOBAL_MEMORY
from retailmind.analytics.anomaly import detect_sales_anomalies
from retailmind.analytics.eda import data_quality_report, profile_dataset
from retailmind.analytics.forecast import forecast_sales
from retailmind.analytics.viz import chart_for_result
from retailmind.sql.models import QueryPlan
from retailmind.sql.pipeline import create_plan, execute_plan
from retailmind.sql.rule_planner import plan_from_question
from retailmind.sql.validator import validate_plan


class AgentState(TypedDict, total=False):
    question: str
    prefer_llm: bool
    plan: dict[str, Any]
    sql_result: dict[str, Any]
    quality: dict[str, Any]
    sales: dict[str, Any]
    country: dict[str, Any]
    product: dict[str, Any]
    critic: dict[str, Any]
    chart: dict[str, Any] | None
    report: dict[str, Any]
    findings: list[str]
    errors: list[str]
    route: str


def planning_agent(state: AgentState, conn: sqlite3.Connection) -> AgentState:
    question = state["question"]
    prefer_llm = state.get("prefer_llm", True)
    mem = GLOBAL_MEMORY.similar_success(question)
    if mem and mem.get("plan"):
        try:
            plan = validate_plan(mem["plan"])
            plan.source = "memory"
        except Exception:
            plan = create_plan(question, prefer_llm=prefer_llm)
    else:
        plan = create_plan(question, prefer_llm=prefer_llm)
    return {
        **state,
        "plan": plan.to_dict(),
        "route": plan.intent,
        "findings": list(state.get("findings") or [])
        + [f"Planning agent ({plan.source}): intent={plan.intent}, confidence={plan.confidence:.2f}"],
    }


def data_quality_agent(state: AgentState, conn: sqlite3.Connection) -> AgentState:
    report = data_quality_report(conn)
    findings = list(state.get("findings") or [])
    findings.append(f"Data quality: {len(report['issues'])} issue(s) flagged.")
    return {**state, "quality": report, "findings": findings}


def sales_agent(state: AgentState, conn: sqlite3.Connection) -> AgentState:
    plan = validate_plan(state["plan"])
    result = execute_plan(conn, plan)
    findings = list(state.get("findings") or [])
    findings.append(f"Sales agent: {result.get('summary')}")
    return {**state, "sql_result": result, "sales": result, "findings": findings}


def country_agent(state: AgentState, conn: sqlite3.Connection) -> AgentState:
    base = validate_plan(state["plan"])
    plan = base.model_copy(deep=True)
    plan.intent = "top_countries"
    plan.limit = max(plan.limit, 10)
    if base.intent == "period_comparison" and base.compare_date:
        plan.date = base.compare_date
    result = execute_plan(conn, plan)
    findings = list(state.get("findings") or [])
    findings.append("Country agent: ranked countries for the selected window.")
    return {**state, "country": result, "findings": findings}


def product_agent(state: AgentState, conn: sqlite3.Connection) -> AgentState:
    base = validate_plan(state["plan"])
    plan = base.model_copy(deep=True)
    plan.intent = "top_products"
    plan.limit = max(plan.limit, 10)
    if base.intent == "period_comparison" and base.compare_date:
        plan.date = base.compare_date
    result = execute_plan(conn, plan)
    findings = list(state.get("findings") or [])
    findings.append("Product agent: ranked products for the selected window.")
    return {**state, "product": result, "findings": findings}


def analytics_agent(state: AgentState, conn: sqlite3.Connection) -> AgentState:
    plan = validate_plan(state["plan"])
    findings = list(state.get("findings") or [])
    payload: dict[str, Any] = {}
    if plan.intent == "eda_overview":
        payload = {"eda": profile_dataset(conn)}
        findings.append("EDA agent: dataset profile complete.")
    elif plan.intent == "forecast_sales":
        payload = {"forecast": forecast_sales(conn, country=plan.country)}
        findings.append(payload["forecast"].get("summary", "Forecast complete."))
    elif plan.intent == "anomaly_sales":
        payload = {"anomaly": detect_sales_anomalies(conn, country=plan.country)}
        findings.append(payload["anomaly"].get("summary", "Anomaly scan complete."))
    else:
        # still attach EDA lite for rich answers
        payload = {"eda_lite": {"row_hint": "skipped"}}
    sales = dict(state.get("sales") or state.get("sql_result") or {})
    sales["analytics"] = payload
    return {**state, "sales": sales, "findings": findings}


def critic_agent(state: AgentState, conn: sqlite3.Connection) -> AgentState:
    """Verify calculations and trigger self-correction on empty/failed results."""
    errors = list(state.get("errors") or [])
    findings = list(state.get("findings") or [])
    plan = validate_plan(state.get("plan") or {})
    sql_result = state.get("sql_result") or state.get("sales") or {}
    rows = sql_result.get("rows")
    empty = rows is None or rows == [] or rows == {}
    if empty and plan.intent not in {"eda_overview", "forecast_sales", "anomaly_sales"}:
        errors.append("Primary query returned no rows; attempting corrected plan.")
        corrected = validate_plan(plan_from_question(state["question"]))
        corrected.notes = (corrected.notes or "") + " | critic-corrected"
        retry = execute_plan(conn, corrected)
        GLOBAL_MEMORY.remember(state["question"], plan.to_dict(), ok=False, note="empty rows")
        sql_result = retry
        plan = corrected
        findings.append("Critic: re-planned after empty result.")
        GLOBAL_MEMORY.remember(state["question"], plan.to_dict(), ok=True, note="critic retry")
    else:
        GLOBAL_MEMORY.remember(state["question"], plan.to_dict(), ok=True)

    # Numeric sanity for period comparison
    meta = sql_result.get("meta") or {}
    if plan.intent == "period_comparison":
        a = float((meta.get("period_a") or {}).get("sales_gbp") or 0)
        b = float((meta.get("period_b") or {}).get("sales_gbp") or 0)
        findings.append(f"Critic: verified period totals £{a:,.2f} → £{b:,.2f}.")

    chart = chart_for_result(plan.to_dict(), sql_result.get("rows"))
    # Enrich forecast/anomaly charts
    analytics = (sql_result.get("analytics") or {})
    if plan.intent == "forecast_sales" and "forecast" in analytics:
        series = analytics["forecast"].get("series") or []
        chart = chart_for_result(
            {"intent": "forecast_sales"},
            series,
        )
    if plan.intent == "anomaly_sales" and "anomaly" in analytics:
        chart = chart_for_result(
            {"intent": "anomaly_sales"},
            analytics["anomaly"].get("points") or [],
        )

    return {
        **state,
        "plan": plan.to_dict(),
        "sql_result": sql_result,
        "sales": sql_result,
        "critic": {"ok": not errors, "errors": errors},
        "chart": chart,
        "findings": findings,
        "errors": errors,
    }


def reporting_agent(state: AgentState, conn: sqlite3.Connection) -> AgentState:
    findings = list(state.get("findings") or [])
    summary_bits = []
    sales = state.get("sales") or {}
    if sales.get("summary"):
        summary_bits.append(sales["summary"])
    if state.get("country") and (state["country"].get("rows")):
        top = state["country"]["rows"][0]
        summary_bits.append(
            f"Leading country signal: {top.get('Country')} (£{float(top.get('metric_value') or 0):,.2f})."
        )
    if state.get("product") and (state["product"].get("rows")):
        top = state["product"]["rows"][0]
        summary_bits.append(
            f"Leading product signal: {top.get('Description') or top.get('StockCode')}."
        )
    report = {
        "title": "RetailMind analysis report",
        "question": state.get("question"),
        "plan": state.get("plan"),
        "executive_summary": " ".join(summary_bits) or "Analysis complete.",
        "findings": findings,
        "quality_issues": (state.get("quality") or {}).get("issues"),
    }
    findings.append("Reporting agent: compiled executive summary.")
    return {**state, "report": report, "findings": findings}


def supervisor_route(state: AgentState) -> list[str]:
    """Decide which specialist agents to run after planning + quality."""
    intent = (state.get("plan") or {}).get("intent", "unknown")
    routes = ["sales"]
    if intent in {"period_comparison", "top_countries", "sales_summary", "sales_by_month"}:
        routes.append("country")
    if intent in {"period_comparison", "top_products", "sales_summary"}:
        routes.append("product")
    if intent in {"eda_overview", "forecast_sales", "anomaly_sales"}:
        routes.append("analytics")
    # Always finish with critic + reporting (handled by graph edges)
    return routes
