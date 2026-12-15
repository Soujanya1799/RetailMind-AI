"""LangGraph multi-agent workflow with sequential offline fallback."""

from __future__ import annotations

import sqlite3
from typing import Any, Callable

from retailmind.agents.nodes import (
    AgentState,
    analytics_agent,
    country_agent,
    critic_agent,
    data_quality_agent,
    planning_agent,
    product_agent,
    reporting_agent,
    sales_agent,
    supervisor_route,
)


def _bind(fn: Callable[[AgentState, sqlite3.Connection], AgentState], conn: sqlite3.Connection):
    def _inner(state: AgentState) -> AgentState:
        return fn(state, conn)

    return _inner


def run_sequential(conn: sqlite3.Connection, question: str, prefer_llm: bool = True) -> dict[str, Any]:
    state: AgentState = {
        "question": question,
        "prefer_llm": prefer_llm,
        "findings": [],
        "errors": [],
    }
    state = planning_agent(state, conn)
    state = data_quality_agent(state, conn)
    for route in supervisor_route(state):
        if route == "sales":
            state = sales_agent(state, conn)
        elif route == "country":
            state = country_agent(state, conn)
        elif route == "product":
            state = product_agent(state, conn)
        elif route == "analytics":
            state = analytics_agent(state, conn)
    # Ensure analytics for specialised intents even if sales already ran
    intent = (state.get("plan") or {}).get("intent")
    if intent in {"eda_overview", "forecast_sales", "anomaly_sales"}:
        state = analytics_agent(state, conn)
    state = critic_agent(state, conn)
    state = reporting_agent(state, conn)
    return {
        "engine": "sequential",
        "question": question,
        "plan": state.get("plan"),
        "result": state.get("sql_result") or state.get("sales"),
        "country": state.get("country"),
        "product": state.get("product"),
        "quality": state.get("quality"),
        "chart": state.get("chart"),
        "report": state.get("report"),
        "findings": state.get("findings"),
        "errors": state.get("errors"),
        "critic": state.get("critic"),
    }


def run_langgraph(conn: sqlite3.Connection, question: str, prefer_llm: bool = True) -> dict[str, Any]:
    from langgraph.graph import END, StateGraph

    graph = StateGraph(AgentState)
    graph.add_node("planning", _bind(planning_agent, conn))
    graph.add_node("quality", _bind(data_quality_agent, conn))
    graph.add_node("sales", _bind(sales_agent, conn))
    graph.add_node("country", _bind(country_agent, conn))
    graph.add_node("product", _bind(product_agent, conn))
    graph.add_node("analytics", _bind(analytics_agent, conn))
    graph.add_node("critic", _bind(critic_agent, conn))
    graph.add_node("reporting", _bind(reporting_agent, conn))

    graph.set_entry_point("planning")
    graph.add_edge("planning", "quality")

    def _after_quality(state: AgentState) -> str:
        routes = supervisor_route(state)
        return routes[0] if routes else "sales"

    graph.add_conditional_edges(
        "quality",
        _after_quality,
        {
            "sales": "sales",
            "country": "country",
            "product": "product",
            "analytics": "analytics",
        },
    )

    def _after_sales(state: AgentState) -> str:
        routes = supervisor_route(state)
        if "country" in routes:
            return "country"
        if "product" in routes:
            return "product"
        if "analytics" in routes:
            return "analytics"
        return "critic"

    graph.add_conditional_edges(
        "sales",
        _after_sales,
        {"country": "country", "product": "product", "analytics": "analytics", "critic": "critic"},
    )

    def _after_country(state: AgentState) -> str:
        routes = supervisor_route(state)
        if "product" in routes:
            return "product"
        if "analytics" in routes:
            return "analytics"
        return "critic"

    graph.add_conditional_edges(
        "country",
        _after_country,
        {"product": "product", "analytics": "analytics", "critic": "critic"},
    )

    def _after_product(state: AgentState) -> str:
        routes = supervisor_route(state)
        if "analytics" in routes:
            return "analytics"
        return "critic"

    graph.add_conditional_edges(
        "product",
        _after_product,
        {"analytics": "analytics", "critic": "critic"},
    )
    graph.add_edge("analytics", "critic")
    graph.add_edge("critic", "reporting")
    graph.add_edge("reporting", END)

    app = graph.compile()
    final = app.invoke(
        {"question": question, "prefer_llm": prefer_llm, "findings": [], "errors": []}
    )
    return {
        "engine": "langgraph",
        "question": question,
        "plan": final.get("plan"),
        "result": final.get("sql_result") or final.get("sales"),
        "country": final.get("country"),
        "product": final.get("product"),
        "quality": final.get("quality"),
        "chart": final.get("chart"),
        "report": final.get("report"),
        "findings": final.get("findings"),
        "errors": final.get("errors"),
        "critic": final.get("critic"),
    }


def run_analysis(
    conn: sqlite3.Connection,
    question: str,
    prefer_llm: bool = True,
    force_sequential: bool = False,
) -> dict[str, Any]:
    if not force_sequential:
        try:
            return run_langgraph(conn, question, prefer_llm=prefer_llm)
        except Exception as exc:  # noqa: BLE001 — fall back cleanly
            payload = run_sequential(conn, question, prefer_llm=prefer_llm)
            payload["engine"] = "sequential"
            payload["langgraph_error"] = str(exc)
            return payload
    return run_sequential(conn, question, prefer_llm=prefer_llm)
