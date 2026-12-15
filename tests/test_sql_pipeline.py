"""Text-to-SQL and rule planner tests."""

from __future__ import annotations

from retailmind.sql.builder import build_sql
from retailmind.sql.executor import assert_safe_select, run_query
from retailmind.sql.models import DateFilter, QueryPlan
from retailmind.sql.pipeline import answer_question, execute_plan
from retailmind.sql.rule_planner import plan_from_question
from retailmind.sql.validator import validate_plan


def test_top_products_france_nov_2011(conn):
    plan = plan_from_question("Show me the top 5 products in France in November 2011 by sales")
    plan = validate_plan(plan)
    assert plan.intent == "top_products"
    assert plan.country == "France"
    assert plan.date.start == "2011-11-01"
    assert plan.limit == 5
    result = execute_plan(conn, plan)
    assert result["rows"]
    assert "metric_value" in result["rows"][0]


def test_inactive_customers(conn):
    result = answer_question(
        conn,
        "Top 10 inactive customers as of 2011-12-09",
        prefer_llm=False,
    )
    assert result["plan"]["intent"] == "inactive_customers"
    assert len(result["rows"]) <= 10
    assert result["rows"][0]["days_inactive"] >= 90


def test_period_comparison_oct_nov(conn):
    result = answer_question(
        conn,
        "Why did sales change from October to November 2011?",
        prefer_llm=False,
    )
    assert result["plan"]["intent"] == "period_comparison"
    assert "period_a" in result["meta"]
    assert "period_b" in result["meta"]
    assert isinstance(result["rows"], dict)


def test_parameterised_only_no_raw_injection():
    plan = QueryPlan(
        intent="top_products",
        country="France'; DROP TABLE lines;--",
        date=DateFilter(start="2011-11-01", end="2011-11-30"),
        limit=5,
    )
    try:
        validate_plan(plan)
        raised = False
    except ValueError:
        raised = True
    assert raised


def test_safe_select_rejects_destructive():
    try:
        assert_safe_select("DELETE FROM lines")
        ok = False
    except ValueError:
        ok = True
    assert ok


def test_build_and_run_summary(conn):
    plan = validate_plan(
        QueryPlan(
            intent="sales_summary",
            country="United Kingdom",
            date=DateFilter(start="2011-01-01", end="2011-01-31"),
        )
    )
    built = build_sql(plan)
    assert "?" in built.sql
    df = run_query(conn, built)
    assert not df.empty
    assert float(df.iloc[0]["sales_gbp"]) > 0
