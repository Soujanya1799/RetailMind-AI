"""Dashboard API. Uploads are parsed in the browser only."""

from contextlib import closing
from datetime import date, timedelta
from functools import lru_cache
import os
import analyst, team

MODELS = ["", "qwen2.5:1.5b", "qwen2.5:7b"]


@lru_cache(maxsize=1)
def markets():
    with closing(analyst.connect()) as db:
        return [v for (v,) in db.execute("SELECT DISTINCT Country FROM lines ORDER BY Country")]


@lru_cache(maxsize=12)
def overview(start, end, country):
    lo, hi = map(date.fromisoformat, [start, end])
    if not date(2010, 12, 1) <= lo <= hi <= date(2011, 12, 9):
        raise ValueError("Select dates within the dataset.")
    if country and country not in markets():
        raise ValueError("Unknown market.")
    args = [lo.isoformat(), (hi + timedelta(days=1)).isoformat()]
    where = " FROM lines WHERE " + team.SALE + " AND InvoiceDate>=? AND InvoiceDate<?"
    if country:
        where += " AND Country=?"
        args.append(country)
    with closing(analyst.connect()) as db:

        def run(columns, suffix=""):
            return db.execute("SELECT " + columns + where + suffix, args).fetchall()

        n, total, orders, customers, units = run(
            "COUNT(*),COALESCE(SUM(pence),0),COUNT(DISTINCT InvoiceNo),COUNT(DISTINCT CustomerID),COALESCE(SUM(Quantity),0)"
        )[0]
        trend = "substr(InvoiceDate,1,10)" if (hi - lo).days < 65 else "substr(InvoiceDate,1,7)"

        def groups(field):
            return [
                [str(k), v / 100, o, u]
                for k, v, o, u in run(
                    field + ",SUM(pence),COUNT(DISTINCT InvoiceNo),SUM(Quantity)",
                    " GROUP BY 1 ORDER BY " + ("1" if field == trend else "2 DESC,1"),
                )
            ]

        return dict(
            n=n,
            total=total / 100,
            orders=orders,
            customers=customers,
            units=units,
            series=groups(trend),
            markets=groups("Country"),
            products=groups("StockCode"),
            grain="Daily" if "10)" in trend else "Monthly",
        )
