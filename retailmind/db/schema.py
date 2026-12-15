"""Schema description used by planners and documentation."""

from __future__ import annotations

from typing import Any

import sqlite3

from retailmind.config import TABLE_NAME

SCHEMA_DESCRIPTION = {
    "table": TABLE_NAME,
    "description": (
        "UCI Online Retail transaction lines for a UK non-store retailer "
        "(1 Dec 2010 – 9 Dec 2011). Monetary amounts are in GBP."
    ),
    "columns": [
        {
            "name": "InvoiceNo",
            "type": "TEXT",
            "description": "Invoice number; credit notes often start with 'C'.",
        },
        {
            "name": "StockCode",
            "type": "TEXT",
            "description": "Product stock keeping unit.",
        },
        {
            "name": "Description",
            "type": "TEXT",
            "description": "Product description.",
        },
        {
            "name": "Quantity",
            "type": "INTEGER",
            "description": "Units sold; negative values indicate returns/cancellations.",
        },
        {
            "name": "InvoiceDate",
            "type": "TIMESTAMP",
            "description": "Invoice timestamp (YYYY-MM-DD HH:MM:SS).",
        },
        {
            "name": "UnitPrice",
            "type": "REAL",
            "description": "Unit price in GBP.",
        },
        {
            "name": "CustomerID",
            "type": "REAL",
            "description": "Customer identifier; may be NULL for guest checkouts.",
        },
        {
            "name": "Country",
            "type": "TEXT",
            "description": "Customer country.",
        },
        {
            "name": "pence",
            "type": "INTEGER",
            "description": "Line value in pence (Quantity * UnitPrice * 100), integer safe arithmetic.",
        },
    ],
    "derived": {
        "sales_gbp": "SUM(pence) / 100.0 for Quantity > 0 rows",
        "line_value": "Quantity * UnitPrice",
    },
}


def inspect_schema(conn: sqlite3.Connection) -> dict[str, Any]:
    """Return live PRAGMA table info plus row counts."""
    cur = conn.cursor()
    tables = [
        r[0]
        for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
    ]
    out: dict[str, Any] = {"tables": {}}
    for table in tables:
        cols = [
            {"cid": r[0], "name": r[1], "type": r[2], "notnull": r[3], "pk": r[5]}
            for r in cur.execute(f"PRAGMA table_info([{table}])")
        ]
        count = cur.execute(f"SELECT COUNT(*) FROM [{table}]").fetchone()[0]
        out["tables"][table] = {"columns": cols, "row_count": count}
    out["canonical"] = SCHEMA_DESCRIPTION
    return out
