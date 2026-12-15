"""Anomaly detection on monthly sales using Isolation Forest + z-scores."""

from __future__ import annotations

import sqlite3
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from retailmind.analytics.forecast import monthly_sales


def detect_sales_anomalies(
    conn: sqlite3.Connection,
    country: str | None = None,
    z_threshold: float = 2.5,
) -> dict[str, Any]:
    df = monthly_sales(conn, country=country)
    if len(df) < 4:
        return {"points": [], "message": "Not enough history for anomaly detection."}

    sales = df["sales"].astype(float).values.reshape(-1, 1)
    mu, sigma = float(sales.mean()), float(sales.std(ddof=1) or 1.0)
    z = ((sales.ravel() - mu) / sigma)
    iso = IsolationForest(contamination=0.15, random_state=42)
    flags = iso.fit_predict(sales)  # -1 anomaly

    points = []
    anomalies = []
    for period, s, zi, flag in zip(df["period"], sales.ravel(), z, flags):
        is_anom = bool(flag == -1 or abs(zi) >= z_threshold)
        row = {
            "period": period,
            "sales": float(s),
            "z_score": float(zi),
            "is_anomaly": is_anom,
        }
        points.append(row)
        if is_anom:
            anomalies.append(row)

    return {
        "country": country,
        "mean": mu,
        "std": sigma,
        "anomaly_count": len(anomalies),
        "points": points,
        "anomalies": anomalies,
        "summary": (
            f"Detected {len(anomalies)} anomalous month(s) "
            f"(z≥{z_threshold} or IsolationForest)."
        ),
    }
