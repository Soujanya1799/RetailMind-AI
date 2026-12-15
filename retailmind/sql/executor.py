"""Execute parameterised SQL safely."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

import pandas as pd

from retailmind.sql.builder import BuiltQuery

_FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|ATTACH|DETACH|PRAGMA|REPLACE|CREATE|GRANT)\b",
    re.I,
)


def assert_safe_select(sql: str) -> None:
    stripped = sql.strip().lstrip("(")
    if not stripped.upper().startswith("WITH") and not stripped.upper().startswith("SELECT"):
        raise ValueError("Only SELECT/CTE queries are allowed")
    if _FORBIDDEN.search(sql):
        raise ValueError("Forbidden SQL keyword detected")
    if ";" in sql.rstrip(";"):
        raise ValueError("Multiple statements are not allowed")


def run_query(conn: sqlite3.Connection, built: BuiltQuery) -> pd.DataFrame:
    assert_safe_select(built.sql)
    return pd.read_sql_query(built.sql, conn, params=built.params)


def rows_to_records(df: pd.DataFrame, limit: int = 200) -> list[dict[str, Any]]:
    if df.empty:
        return []
    out = df.head(limit).copy()
    # JSON-friendly
    for col in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[col]):
            out[col] = out[col].astype(str)
    return out.where(pd.notnull(out), None).to_dict(orient="records")
