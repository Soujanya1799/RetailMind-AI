"""Intelligent Plotly chart selection from question type / plan intent."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go


def _jsonable(obj: Any) -> Any:
    """Convert Plotly/numpy structures into plain JSON types."""
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, np.generic):
        return obj.item()
    if isinstance(obj, (pd.Timestamp,)):
        return str(obj)
    if obj is pd.NA:
        return None
    return obj


def figure_to_json(fig: go.Figure) -> dict[str, Any]:
    # Round-trip via plotly's JSON encoder to drop numpy arrays
    raw = json.loads(fig.to_json())
    return _jsonable(raw)


def chart_for_result(plan: dict[str, Any], rows: Any) -> dict[str, Any] | None:
    intent = plan.get("intent")
    if intent == "period_comparison" and isinstance(rows, dict):
        countries = pd.DataFrame(rows.get("countries") or [])
        if countries.empty or "metric_value" not in countries.columns:
            return None
        fig = px.bar(
            countries.head(10),
            x="Country",
            y="metric_value",
            title="Top countries in comparison period (sales GBP)",
        )
        fig.update_layout(template="plotly_white", yaxis_title="Sales (GBP)")
        return figure_to_json(fig)

    df = pd.DataFrame(rows or [])
    if df.empty:
        return None

    if intent in {"top_products", "top_customers", "top_countries"}:
        label_col = df.columns[0]
        fig = px.bar(
            df.head(15),
            x=label_col,
            y="metric_value" if "metric_value" in df.columns else df.columns[-1],
            title=f"{intent.replace('_', ' ').title()}",
        )
        fig.update_layout(template="plotly_white")
        return figure_to_json(fig)

    if intent == "sales_by_month" and "period" in df.columns:
        y = "metric_value" if "metric_value" in df.columns else "sales_gbp"
        fig = px.line(df, x="period", y=y, markers=True, title="Sales by month")
        fig.update_layout(template="plotly_white", yaxis_title="Sales (GBP)")
        return figure_to_json(fig)

    if intent == "inactive_customers" and "days_inactive" in df.columns:
        fig = px.scatter(
            df,
            x="days_inactive",
            y="lifetime_sales",
            hover_data=["CustomerID", "Country"],
            title="Inactive customers: days inactive vs lifetime sales",
        )
        fig.update_layout(template="plotly_white")
        return figure_to_json(fig)

    if intent == "forecast_sales" and "period" in df.columns:
        fig = go.Figure()
        if "actual" in df.columns:
            fig.add_trace(go.Scatter(x=df["period"], y=df["actual"], name="Actual", mode="lines+markers"))
        if "forecast" in df.columns:
            fig.add_trace(go.Scatter(x=df["period"], y=df["forecast"], name="Forecast", mode="lines+markers"))
        fig.update_layout(template="plotly_white", title="Sales forecast", yaxis_title="GBP")
        return figure_to_json(fig)

    if intent == "anomaly_sales" and "period" in df.columns:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=df["period"], y=df.get("sales", df.iloc[:, 1]), name="Sales", mode="lines+markers"))
        if "is_anomaly" in df.columns:
            anom = df[df["is_anomaly"] == True]  # noqa: E712
            if not anom.empty:
                fig.add_trace(
                    go.Scatter(
                        x=anom["period"],
                        y=anom.get("sales", anom.iloc[:, 1]),
                        mode="markers",
                        name="Anomaly",
                        marker=dict(size=12, color="crimson"),
                    )
                )
        fig.update_layout(template="plotly_white", title="Sales anomalies")
        return figure_to_json(fig)

    return None
