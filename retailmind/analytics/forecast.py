"""Simple sales forecasting on monthly aggregates."""

from __future__ import annotations

import sqlite3
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

from retailmind.config import TABLE_NAME
from retailmind.sql.builder import SALES_EXPR


def monthly_sales(conn: sqlite3.Connection, country: str | None = None) -> pd.DataFrame:
    params: list[Any] = []
    where = "Quantity > 0"
    if country:
        where += " AND Country = ?"
        params.append(country)
    sql = f"""
        SELECT strftime('%Y-%m', InvoiceDate) AS period,
               {SALES_EXPR} AS sales
        FROM [{TABLE_NAME}]
        WHERE {where}
        GROUP BY period
        ORDER BY period
    """
    return pd.read_sql_query(sql, conn, params=params)


def forecast_sales(
    conn: sqlite3.Connection,
    horizon: int = 3,
    country: str | None = None,
) -> dict[str, Any]:
    df = monthly_sales(conn, country=country)
    if len(df) < 3:
        return {"series": [], "message": "Not enough history to forecast."}

    y = df["sales"].astype(float).values
    x = np.arange(len(y)).reshape(-1, 1)
    model = LinearRegression().fit(x, y)
    future_x = np.arange(len(y), len(y) + horizon).reshape(-1, 1)
    preds = model.predict(future_x)

    # Build next period labels
    last = pd.Period(df["period"].iloc[-1], freq="M")
    future_periods = [(last + i).strftime("%Y-%m") for i in range(1, horizon + 1)]

    series = [
        {"period": p, "actual": float(s), "forecast": None}
        for p, s in zip(df["period"], y)
    ]
    for p, f in zip(future_periods, preds):
        series.append({"period": p, "actual": None, "forecast": float(max(0.0, f))})

    return {
        "horizon": horizon,
        "country": country,
        "r2": float(model.score(x, y)),
        "slope_per_month": float(model.coef_[0]),
        "series": series,
        "summary": (
            f"Linear trend forecast over next {horizon} month(s); "
            f"slope £{model.coef_[0]:,.2f}/month (R²={model.score(x, y):.3f})."
        ),
    }
