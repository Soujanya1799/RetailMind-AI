"""Autonomous exploratory data analysis."""

from __future__ import annotations

import sqlite3
from typing import Any

import numpy as np
import pandas as pd

from retailmind.config import TABLE_NAME


def _load_sample(conn: sqlite3.Connection, limit: int = 200_000) -> pd.DataFrame:
    # Full table is ~542k rows — fine for pandas on cloud VM; sample if needed
    return pd.read_sql_query(
        f"SELECT InvoiceNo, StockCode, Description, Quantity, InvoiceDate, "
        f"UnitPrice, CustomerID, Country, pence FROM [{TABLE_NAME}]",
        conn,
        parse_dates=["InvoiceDate"],
    )


def profile_dataset(conn: sqlite3.Connection) -> dict[str, Any]:
    df = _load_sample(conn)
    n = len(df)
    missing = {c: int(df[c].isna().sum()) for c in df.columns}
    missing_pct = {c: round(missing[c] / n * 100, 2) if n else 0 for c in df.columns}
    dups = int(df.duplicated().sum())
    numeric = df.select_dtypes(include=[np.number])
    desc = numeric.describe().to_dict()

    # Outliers via IQR on Quantity and UnitPrice
    outliers: dict[str, Any] = {}
    for col in ["Quantity", "UnitPrice"]:
        q1, q3 = df[col].quantile(0.25), df[col].quantile(0.75)
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        mask = (df[col] < lo) | (df[col] > hi)
        outliers[col] = {
            "low": float(lo),
            "high": float(hi),
            "count": int(mask.sum()),
            "pct": round(float(mask.mean() * 100), 2),
        }

    sales = df.loc[df["Quantity"] > 0, "pence"].sum() / 100.0
    returns = df.loc[df["Quantity"] < 0]
    return {
        "row_count": n,
        "column_count": int(df.shape[1]),
        "date_min": str(df["InvoiceDate"].min()),
        "date_max": str(df["InvoiceDate"].max()),
        "countries": int(df["Country"].nunique()),
        "customers": int(df["CustomerID"].nunique(dropna=True)),
        "products": int(df["StockCode"].nunique()),
        "sales_gbp": float(sales),
        "return_lines": int(len(returns)),
        "missing": missing,
        "missing_pct": missing_pct,
        "duplicate_rows": dups,
        "describe": desc,
        "outliers_iqr": outliers,
        "quantity_sign": {
            "positive": int((df["Quantity"] > 0).sum()),
            "zero": int((df["Quantity"] == 0).sum()),
            "negative": int((df["Quantity"] < 0).sum()),
        },
    }


def data_quality_report(conn: sqlite3.Connection) -> dict[str, Any]:
    profile = profile_dataset(conn)
    issues: list[str] = []
    if profile["missing"]["CustomerID"] > 0:
        issues.append(
            f"{profile['missing']['CustomerID']:,} rows missing CustomerID "
            f"({profile['missing_pct']['CustomerID']}%)."
        )
    if profile["missing"]["Description"] > 0:
        issues.append(f"{profile['missing']['Description']:,} rows missing Description.")
    if profile["quantity_sign"]["negative"]:
        issues.append(
            f"{profile['quantity_sign']['negative']:,} negative-quantity lines (returns/cancellations)."
        )
    if profile["duplicate_rows"]:
        issues.append(f"{profile['duplicate_rows']:,} exact duplicate rows.")
    return {"profile": profile, "issues": issues, "status": "ok" if issues else "clean"}
