"""Multi-agent orchestration tests."""

from __future__ import annotations

from retailmind.agents.graph import run_analysis, run_sequential


def test_sequential_agents_period(conn):
    out = run_sequential(
        conn,
        "Why did sales change from October to November 2011? Which countries/products drove it?",
        prefer_llm=False,
    )
    assert out["engine"] == "sequential"
    assert out["plan"]["intent"] == "period_comparison"
    assert out["report"]["executive_summary"]
    assert out["country"]["rows"]
    assert out["product"]["rows"]


def test_langgraph_or_fallback(conn):
    out = run_analysis(
        conn,
        "Top 5 products in France in November 2011",
        prefer_llm=False,
    )
    assert out["engine"] in {"langgraph", "sequential"}
    assert out["result"]["rows"]
    assert out["report"]


def test_forecast_path(conn):
    out = run_analysis(conn, "Forecast sales for the next 3 months", prefer_llm=False)
    analytics = (out.get("result") or {}).get("analytics") or {}
    # analytics attached in sales/analytics agents
    assert out["plan"]["intent"] == "forecast_sales"
    assert "forecast" in analytics or out.get("report")
