"""Build parameterised SQL from a validated QueryPlan.

Never interpolates user/LLM text into SQL. All filters use bound parameters.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from retailmind.config import TABLE_NAME
from retailmind.sql.models import QueryPlan

SALES_EXPR = "SUM(CASE WHEN Quantity > 0 THEN pence ELSE 0 END) / 100.0"
QTY_EXPR = "SUM(CASE WHEN Quantity > 0 THEN Quantity ELSE 0 END)"
ORDERS_EXPR = "COUNT(DISTINCT CASE WHEN Quantity > 0 THEN InvoiceNo END)"
CUSTOMERS_EXPR = "COUNT(DISTINCT CASE WHEN Quantity > 0 THEN CustomerID END)"


@dataclass
class BuiltQuery:
    sql: str
    params: list[Any]
    label: str


def _metric_expr(plan: QueryPlan) -> str:
    return {
        "sales": SALES_EXPR,
        "quantity": QTY_EXPR,
        "orders": ORDERS_EXPR,
        "customers": CUSTOMERS_EXPR,
        "avg_order_value": f"CASE WHEN {ORDERS_EXPR} = 0 THEN 0 ELSE ({SALES_EXPR}) / ({ORDERS_EXPR}) END",
    }[plan.metric]


def _date_clause(alias: str, start: str | None, end: str | None, params: list[Any]) -> str:
    parts: list[str] = []
    if start:
        parts.append(f"DATE({alias}.InvoiceDate) >= DATE(?)")
        params.append(start)
    if end:
        parts.append(f"DATE({alias}.InvoiceDate) <= DATE(?)")
        params.append(end)
    return " AND ".join(parts)


def _country_clause(alias: str, plan: QueryPlan, params: list[Any]) -> str:
    countries = list(plan.countries)
    if plan.country:
        countries.append(plan.country)
    countries = list(dict.fromkeys(countries))
    if not countries:
        return ""
    if len(countries) == 1:
        params.append(countries[0])
        return f"{alias}.Country = ?"
    placeholders = ", ".join("?" for _ in countries)
    params.extend(countries)
    return f"{alias}.Country IN ({placeholders})"


def _product_clause(alias: str, plan: QueryPlan, params: list[Any]) -> str:
    if not plan.product_query:
        return ""
    params.append(f"%{plan.product_query}%")
    params.append(f"%{plan.product_query}%")
    return f"({alias}.Description LIKE ? OR {alias}.StockCode LIKE ?)"


def _where(plan: QueryPlan, alias: str = "t") -> tuple[str, list[Any]]:
    params: list[Any] = []
    clauses: list[str] = []
    if not plan.include_returns and plan.intent not in {"returns_summary"}:
        clauses.append(f"{alias}.Quantity > 0")
    dc = _date_clause(alias, plan.date.start, plan.date.end, params)
    if dc:
        clauses.append(dc)
    cc = _country_clause(alias, plan, params)
    if cc:
        clauses.append(cc)
    pc = _product_clause(alias, plan, params)
    if pc:
        clauses.append(pc)
    if not clauses:
        return "1=1", params
    return " AND ".join(clauses), params


def build_sql(plan: QueryPlan) -> BuiltQuery:
    """Map a QueryPlan to a single parameterised SELECT."""
    metric = _metric_expr(plan)
    where, params = _where(plan)
    limit = plan.limit

    if plan.intent == "top_products":
        sql = f"""
            SELECT StockCode, Description,
                   {metric} AS metric_value,
                   {QTY_EXPR} AS quantity,
                   {ORDERS_EXPR} AS orders
            FROM [{TABLE_NAME}] t
            WHERE {where}
            GROUP BY StockCode, Description
            ORDER BY metric_value DESC
            LIMIT ?
        """
        params.append(limit)
        return BuiltQuery(sql=sql, params=params, label="top_products")

    if plan.intent == "top_countries":
        sql = f"""
            SELECT Country,
                   {metric} AS metric_value,
                   {ORDERS_EXPR} AS orders,
                   {CUSTOMERS_EXPR} AS customers
            FROM [{TABLE_NAME}] t
            WHERE {where}
            GROUP BY Country
            ORDER BY metric_value DESC
            LIMIT ?
        """
        params.append(limit)
        return BuiltQuery(sql=sql, params=params, label="top_countries")

    if plan.intent == "top_customers":
        sql = f"""
            SELECT CAST(CustomerID AS INTEGER) AS CustomerID,
                   Country,
                   {metric} AS metric_value,
                   {ORDERS_EXPR} AS orders,
                   MAX(InvoiceDate) AS last_purchase
            FROM [{TABLE_NAME}] t
            WHERE {where} AND CustomerID IS NOT NULL
            GROUP BY CustomerID, Country
            ORDER BY metric_value DESC
            LIMIT ?
        """
        params.append(limit)
        return BuiltQuery(sql=sql, params=params, label="top_customers")

    if plan.intent == "sales_by_month":
        sql = f"""
            SELECT strftime('%Y-%m', InvoiceDate) AS period,
                   {metric} AS metric_value,
                   {ORDERS_EXPR} AS orders
            FROM [{TABLE_NAME}] t
            WHERE {where}
            GROUP BY period
            ORDER BY period
        """
        return BuiltQuery(sql=sql, params=params, label="sales_by_month")

    if plan.intent in {"sales_summary", "order_count", "sales_by_country", "sales_by_product"}:
        # General summary with optional breakdown already covered by top_* 
        sql = f"""
            SELECT {SALES_EXPR} AS sales_gbp,
                   {QTY_EXPR} AS quantity,
                   {ORDERS_EXPR} AS orders,
                   {CUSTOMERS_EXPR} AS customers,
                   COUNT(*) AS line_count
            FROM [{TABLE_NAME}] t
            WHERE {where}
        """
        return BuiltQuery(sql=sql, params=params, label="sales_summary")

    if plan.intent == "period_comparison":
        # Two summaries; caller may run twice — here we return period A
        sql = f"""
            SELECT {SALES_EXPR} AS sales_gbp,
                   {QTY_EXPR} AS quantity,
                   {ORDERS_EXPR} AS orders,
                   {CUSTOMERS_EXPR} AS customers
            FROM [{TABLE_NAME}] t
            WHERE {where}
        """
        return BuiltQuery(sql=sql, params=params, label="period_comparison_a")

    if plan.intent == "inactive_customers":
        as_of = plan.as_of or plan.date.end or "2011-12-09"
        # Customers whose last purchase is older than inactive_days before as_of
        sql = f"""
            WITH last_purchase AS (
                SELECT CAST(CustomerID AS INTEGER) AS CustomerID,
                       Country,
                       MAX(InvoiceDate) AS last_purchase,
                       {SALES_EXPR} AS lifetime_sales
                FROM [{TABLE_NAME}] t
                WHERE CustomerID IS NOT NULL AND Quantity > 0
                GROUP BY CustomerID, Country
            )
            SELECT CustomerID, Country, last_purchase, lifetime_sales,
                   CAST(julianday(?) - julianday(last_purchase) AS INTEGER) AS days_inactive
            FROM last_purchase
            WHERE julianday(?) - julianday(last_purchase) >= ?
            ORDER BY days_inactive DESC, lifetime_sales DESC
            LIMIT ?
        """
        params = [as_of, as_of, plan.inactive_days, limit]
        return BuiltQuery(sql=sql, params=params, label="inactive_customers")

    if plan.intent == "returns_summary":
        sql = f"""
            SELECT COUNT(*) AS return_lines,
                   SUM(CASE WHEN Quantity < 0 THEN -Quantity ELSE 0 END) AS returned_qty,
                   SUM(CASE WHEN Quantity < 0 THEN -pence ELSE 0 END) / 100.0 AS returned_gbp
            FROM [{TABLE_NAME}] t
            WHERE Quantity < 0
        """
        extra: list[Any] = []
        dc = _date_clause("t", plan.date.start, plan.date.end, extra)
        if dc:
            sql += f" AND {dc}"
        cc = _country_clause("t", plan, extra)
        if cc:
            sql += f" AND {cc}"
        return BuiltQuery(sql=sql, params=extra, label="returns_summary")

    # Fallback safe summary
    sql = f"""
        SELECT {SALES_EXPR} AS sales_gbp,
               {ORDERS_EXPR} AS orders,
               {CUSTOMERS_EXPR} AS customers
        FROM [{TABLE_NAME}] t
        WHERE {where}
    """
    return BuiltQuery(sql=sql, params=params, label="fallback_summary")


def build_comparison_queries(plan: QueryPlan) -> tuple[BuiltQuery, BuiltQuery]:
    """Build A/B period summaries for period_comparison intent."""
    if not plan.compare_date:
        raise ValueError("compare_date required for period comparison")
    plan_a = plan.model_copy(deep=True)
    plan_b = plan.model_copy(deep=True)
    plan_a.intent = "sales_summary"
    plan_b.intent = "sales_summary"
    plan_b.date = plan.compare_date
    return build_sql(plan_a), build_sql(plan_b)
