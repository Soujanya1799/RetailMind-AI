"""Auto-generated dashboard for sandbox uploads (V2 item 3).

Profiles columns as numeric / date / categorical, then infers KPI cards and
charts (time series, rankings) without a manual widget layout.
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

# Keep chart payloads bounded for the browser.
MAX_KPIS = 8
MAX_CHARTS = 4
MAX_SERIES_POINTS = 120
MAX_RANK_BARS = 12
CATEGORICAL_DISTINCT_CAP = 40

DATE_FULL = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATE_MONTH = re.compile(r"^\d{4}-\d{2}$")
DATE_YEAR = re.compile(r"^\d{4}$")
DATE_SLASH = re.compile(r"^\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}$")


def _quote(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name or ""):
        raise ValueError("Unsupported identifier.")
    return '"' + name.replace('"', "") + '"'


def _is_date_string(value: Any) -> bool:
    if value is None:
        return False
    s = str(value).strip()
    if not s:
        return False
    if DATE_FULL.fullmatch(s) or DATE_MONTH.fullmatch(s):
        return True
    if DATE_YEAR.fullmatch(s):
        # Years alone are weak; only treat as date when profiling decides so.
        return False
    if DATE_SLASH.fullmatch(s):
        return True
    return False


def _looks_like_date_name(name: str) -> bool:
    n = name.lower()
    return any(
        tip in n
        for tip in (
            "date",
            "time",
            "month",
            "year",
            "week",
            "day",
            "period",
            "timestamp",
            "dt",
        )
    )


def classify_column(
    name: str,
    sql_type: str,
    samples: list,
    n_distinct: int | None,
    kind_hint: str | None = None,
) -> str:
    """Return numeric | date | categorical."""
    if kind_hint == "number":
        # Numeric columns that are clearly calendar codes stay numeric unless
        # the name strongly suggests a period and values look like YYYY-MM.
        if _looks_like_date_name(name) and samples and all(
            _is_date_string(s) or (isinstance(s, str) and DATE_MONTH.fullmatch(str(s).strip()))
            for s in samples
            if s not in (None, "")
        ):
            return "date"
        return "numeric"

    non_empty = [s for s in samples if s not in (None, "")]
    if non_empty and all(_is_date_string(s) for s in non_empty):
        return "date"
    if _looks_like_date_name(name) and non_empty:
        dated = sum(1 for s in non_empty if _is_date_string(s) or DATE_MONTH.fullmatch(str(s).strip()))
        if dated == len(non_empty):
            return "date"
        if dated / len(non_empty) >= 0.8:
            return "date"

    t = (sql_type or "").upper()
    if any(x in t for x in ("INT", "REAL", "FLOA", "DOUB", "NUM", "DEC")) and kind_hint != "text":
        return "numeric"
    return "categorical"


def _fmt_number(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float):
        if value != value:  # NaN
            return None
        if abs(value - round(value)) < 1e-9:
            return int(round(value))
        return round(value, 4)
    return value


def profile_table(db: sqlite3.Connection, table: str, schema_table: dict) -> dict:
    """Build column roles and light aggregates for one table."""
    tq = _quote(table)
    row_count = schema_table.get("row_count")
    if row_count is None:
        row_count = db.execute(f"SELECT COUNT(*) FROM {tq}").fetchone()[0]

    columns = []
    for col in schema_table["columns"]:
        name = col["name"]
        cq = _quote(name)
        role = classify_column(
            name,
            col.get("sql_type") or "",
            col.get("samples") or [],
            col.get("n_distinct"),
            col.get("kind"),
        )
        nulls = db.execute(
            f"SELECT COUNT(*) FROM {tq} WHERE {cq} IS NULL OR CAST({cq} AS TEXT) = ''"
        ).fetchone()[0]
        entry: dict[str, Any] = dict(
            name=name,
            role=role,
            kind=col.get("kind") or ("number" if role == "numeric" else "text"),
            sql_type=col.get("sql_type") or "",
            n_distinct=col.get("n_distinct"),
            nulls=nulls,
            samples=list(col.get("samples") or [])[:5],
        )
        if role == "numeric":
            stats = db.execute(
                f"SELECT COUNT({cq}), COALESCE(SUM({cq}), 0), AVG({cq}), "
                f"MIN({cq}), MAX({cq}) FROM {tq} WHERE {cq} IS NOT NULL"
            ).fetchone()
            entry.update(
                non_null=stats[0],
                sum=_fmt_number(stats[1]),
                mean=_fmt_number(stats[2]),
                min=_fmt_number(stats[3]),
                max=_fmt_number(stats[4]),
            )
        elif role in ("categorical", "date") and col.get("n_distinct") is None:
            # Recompute capped distinct when schema left it open.
            n = db.execute(
                f"SELECT COUNT(DISTINCT {cq}) FROM {tq} WHERE {cq} IS NOT NULL"
            ).fetchone()[0]
            entry["n_distinct"] = n
        columns.append(entry)

    return dict(name=table, row_count=row_count, columns=columns)


def infer_kpis(profile: dict) -> list[dict]:
    kpis = [
        dict(
            id="rows",
            label="Rows",
            value=profile["row_count"],
            format="int",
            column=None,
        )
    ]
    numeric = [c for c in profile["columns"] if c["role"] == "numeric"]
    categorical = [c for c in profile["columns"] if c["role"] == "categorical"]

    for col in numeric[:4]:
        kpis.append(
            dict(
                id=f"sum_{col['name']}",
                label=f"Sum · {col['name']}",
                value=col.get("sum"),
                format="number",
                column=col["name"],
            )
        )
        if len(kpis) >= MAX_KPIS:
            return kpis[:MAX_KPIS]
        kpis.append(
            dict(
                id=f"mean_{col['name']}",
                label=f"Mean · {col['name']}",
                value=col.get("mean"),
                format="number",
                column=col["name"],
            )
        )
        if len(kpis) >= MAX_KPIS:
            return kpis[:MAX_KPIS]

    for col in categorical[:3]:
        if col.get("n_distinct") is None:
            continue
        kpis.append(
            dict(
                id=f"distinct_{col['name']}",
                label=f"Distinct · {col['name']}",
                value=col["n_distinct"],
                format="int",
                column=col["name"],
            )
        )
        if len(kpis) >= MAX_KPIS:
            break

    return kpis[:MAX_KPIS]


def _series_query(
    db: sqlite3.Connection,
    table: str,
    group_col: str,
    measure_col: str | None,
    *,
    limit: int,
    ascending: bool,
) -> list[list]:
    tq, gq = _quote(table), _quote(group_col)
    if measure_col:
        mq = _quote(measure_col)
        agg = f"SUM({mq})"
        where = f"WHERE {gq} IS NOT NULL AND {mq} IS NOT NULL"
    else:
        agg = "COUNT(*)"
        where = f"WHERE {gq} IS NOT NULL"
    order = "1" if ascending else "2 DESC, 1"
    sql = (
        f"SELECT {gq}, {agg} FROM {tq} {where} "
        f"GROUP BY 1 ORDER BY {order} LIMIT ?"
    )
    rows = db.execute(sql, (limit,)).fetchall()
    return [[str(k), _fmt_number(v)] for k, v in rows]


def infer_charts(db: sqlite3.Connection, profile: dict) -> list[dict]:
    table = profile["name"]
    numeric = [c for c in profile["columns"] if c["role"] == "numeric"]
    dates = [c for c in profile["columns"] if c["role"] == "date"]
    cats = [
        c
        for c in profile["columns"]
        if c["role"] == "categorical"
        and c.get("n_distinct") is not None
        and 1 < c["n_distinct"] <= CATEGORICAL_DISTINCT_CAP
    ]
    charts: list[dict] = []

    # Prefer one time series per (date, first numeric) then extra metrics.
    if dates:
        date_col = dates[0]["name"]
        measures = numeric[:2] if numeric else [None]
        for measure in measures:
            m_name = measure["name"] if measure else None
            points = _series_query(
                db,
                table,
                date_col,
                m_name,
                limit=MAX_SERIES_POINTS,
                ascending=True,
            )
            if len(points) < 2:
                continue
            title = (
                f"{m_name} over {date_col}" if m_name else f"Rows over {date_col}"
            )
            charts.append(
                dict(
                    id=f"ts_{m_name or 'rows'}_by_{date_col}",
                    title=title,
                    type="line",
                    x=date_col,
                    y=f"sum_{m_name}" if m_name else "count",
                    points=points,
                )
            )
            if len(charts) >= MAX_CHARTS:
                return charts

    # Rankings: categorical + metric (sum) or count.
    for cat in cats:
        if len(charts) >= MAX_CHARTS:
            break
        if numeric:
            measure = numeric[0]
            points = _series_query(
                db,
                table,
                cat["name"],
                measure["name"],
                limit=MAX_RANK_BARS,
                ascending=False,
            )
            if len(points) < 1:
                continue
            charts.append(
                dict(
                    id=f"rank_{cat['name']}_{measure['name']}",
                    title=f"Top {cat['name']} by {measure['name']}",
                    type="bar",
                    x=cat["name"],
                    y=f"sum_{measure['name']}",
                    points=points,
                )
            )
        else:
            points = _series_query(
                db,
                table,
                cat["name"],
                None,
                limit=MAX_RANK_BARS,
                ascending=False,
            )
            if len(points) < 1:
                continue
            charts.append(
                dict(
                    id=f"rank_{cat['name']}_count",
                    title=f"Rows by {cat['name']}",
                    type="bar",
                    x=cat["name"],
                    y="count",
                    points=points,
                )
            )

    # Fallback: distribution of first numeric via coarse histogram buckets skipped;
    # if still empty, count by first date or first categorical without distinct cap.
    if not charts and numeric and dates:
        pass  # already attempted
    if not charts and cats:
        pass
    if not charts and dates and not numeric:
        points = _series_query(
            db, table, dates[0]["name"], None, limit=MAX_SERIES_POINTS, ascending=True
        )
        if points:
            charts.append(
                dict(
                    id=f"ts_rows_by_{dates[0]['name']}",
                    title=f"Rows over {dates[0]['name']}",
                    type="line",
                    x=dates[0]["name"],
                    y="count",
                    points=points,
                )
            )

    return charts[:MAX_CHARTS]


def build_dashboard(db_path: str, schema: dict, table: str | None = None) -> dict:
    """Return auto dashboard JSON for a sandbox SQLite path + inspected schema."""
    tables = {t["name"]: t for t in schema.get("tables") or []}
    if not tables:
        raise ValueError("No tables available for a dashboard.")
    if table is None:
        table = next(iter(tables))
    if table not in tables:
        raise ValueError(f"Unknown table {table!r}.")

    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        profile = profile_table(db, table, tables[table])
        kpis = infer_kpis(profile)
        charts = infer_charts(db, profile)
    finally:
        db.close()

    return dict(
        table=table,
        tables=[t["name"] for t in schema["tables"]],
        profile=profile,
        kpis=kpis,
        charts=charts,
        note=(
            "Auto dashboard from column roles (numeric / date / categorical). "
            "No manual widget layout. Text-to-SQL still uses the same sandbox session."
        ),
    )
