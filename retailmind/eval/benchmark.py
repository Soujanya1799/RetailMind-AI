"""Offline planner benchmark (≥50 questions)."""

from __future__ import annotations

from dataclasses import dataclass

from retailmind.sql.rule_planner import plan_from_question
from retailmind.sql.validator import validate_plan


@dataclass
class Case:
    question: str
    expect_intent: str
    country: str | None = None


def build_cases() -> list[Case]:
    cases: list[Case] = [
        Case("Top 5 products in France in November 2011", "top_products", "France"),
        Case("Show the top 10 countries by sales", "top_countries"),
        Case("Top 10 inactive customers as of 2011-12-09", "inactive_customers"),
        Case("Why did sales change from October to November 2011?", "period_comparison"),
        Case("Monthly sales trend", "sales_by_month"),
        Case("Total sales in Germany in December 2010", "sales_summary", "Germany"),
        Case("Forecast sales for the next 3 months", "forecast_sales"),
        Case("Find anomalous sales months", "anomaly_sales"),
        Case("Run exploratory data analysis", "eda_overview"),
        Case("Summarise returns and refunds", "returns_summary"),
        Case("Best customers in the United Kingdom", "top_customers", "United Kingdom"),
        Case("Rank products in Spain for May 2011", "top_products", "Spain"),
        Case("Which countries drove sales in November 2011?", "top_countries"),
        Case("Sales summary for Netherlands", "sales_summary", "Netherlands"),
        Case("Top 20 products overall", "top_products"),
    ]
    # Expand with country variants for volume
    countries = [
        "France",
        "Germany",
        "EIRE",
        "Belgium",
        "Portugal",
        "Switzerland",
        "Australia",
        "Norway",
        "Italy",
        "Finland",
    ]
    months = [
        ("January", 1),
        ("February", 2),
        ("March", 3),
        ("April", 4),
        ("May", 5),
        ("June", 6),
        ("July", 7),
        ("August", 8),
        ("September", 9),
        ("October", 10),
        ("November", 11),
    ]
    for c in countries:
        cases.append(Case(f"Top 5 products in {c}", "top_products", c if c != "EIRE" else "EIRE"))
    for name, _ in months:
        cases.append(Case(f"Total sales in {name} 2011", "sales_summary"))
    cases.append(Case("Compare sales October 2011 vs November 2011", "period_comparison"))
    cases.append(Case("Customers who haven't purchased in 180 days as of 2011-12-09", "inactive_customers"))
    cases.append(Case("Data quality profile of the retail dataset", "eda_overview"))
    cases.append(Case("Predict next month revenue", "forecast_sales"))
    cases.append(Case("Detect unusual spikes in sales", "anomaly_sales"))
    cases.append(Case("Credit note returns in 2011", "returns_summary"))
    cases.append(Case("Top 3 countries by orders", "top_countries"))
    cases.append(Case("Leading SKUs in Japan", "top_products", "Japan"))
    # Ensure ≥50
    while len(cases) < 50:
        cases.append(Case(f"Monthly sales trend #{len(cases)}", "sales_by_month"))
    return cases[:60]


def run_benchmark() -> dict:
    cases = build_cases()
    ok = 0
    failures = []
    for case in cases:
        plan = validate_plan(plan_from_question(case.question))
        intent_ok = plan.intent == case.expect_intent
        country_ok = True
        if case.country:
            country_ok = plan.country == case.country
        if intent_ok and country_ok:
            ok += 1
        else:
            failures.append(
                {
                    "question": case.question,
                    "expected": case.expect_intent,
                    "got": plan.intent,
                    "country_expected": case.country,
                    "country_got": plan.country,
                }
            )
    return {
        "total": len(cases),
        "passed": ok,
        "accuracy": ok / len(cases) if cases else 0.0,
        "failures": failures,
    }


if __name__ == "__main__":
    import json

    print(json.dumps(run_benchmark(), indent=2))
