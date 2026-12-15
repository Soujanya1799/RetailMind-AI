"""Reproducible exploration of the bundled UCI retail ledger."""

from contextlib import closing
from functools import lru_cache
from itertools import combinations
import math, random, statistics as st
import analyst, team


def quantile(v, p):
    pos = (len(v) - 1) * p
    i = int(pos)
    return v[i] + (v[min(i + 1, len(v) - 1)] - v[i]) * (pos - i)


def describe(v):
    x = sorted(v)
    q1, median, q3, p95 = [quantile(x, p) for p in (0.25, 0.5, 0.75, 0.95)]
    spread = 1.5 * (q3 - q1)
    low, high = q1 - spread, q3 + spread
    return dict(
        min=x[0],
        q1=q1,
        median=median,
        mean=st.fmean(x),
        q3=q3,
        p95=p95,
        max=x[-1],
        sd=st.stdev(x),
        low=low,
        high=high,
        flags=sum(n < low or n > high for n in x),
    )


def compare(rows):
    # One value per known customer. Keep only customers associated with a single country.
    a = [value for country, value in rows if country == "United Kingdom"]
    b = [value for country, value in rows if country != "United Kingdom"]
    allvals = a + b
    total = sum(allvals)

    def gap(n):
        return (total - n) / len(a) - n / len(b)

    observed = gap(sum(b))
    rng = random.Random(42)
    extreme = sum(abs(gap(sum(rng.sample(allvals, len(b))))) >= abs(observed) for _ in range(999))
    return dict(
        uk=len(a),
        other=len(b),
        ukMean=st.fmean(a) / 100,
        otherMean=st.fmean(b) / 100,
        gap=observed / 100,
        p=(1 + extreme) / 1000,
    )


@lru_cache(maxsize=1)
def profile(stamp):
    sql = []
    with closing(analyst.connect()) as db:

        def run(query):
            sql.append(query)
            return db.execute(query)

        cols = [r[1] for r in run("PRAGMA table_info(lines)") if r[1] != "pence"]
        fields = ",".join(cols)
        counts = run(
            "SELECT count(*),"
            + ",".join(f"count({k})" for k in cols)
            + ",sum(Quantity<0),sum(UnitPrice<=0),sum(InvoiceNo LIKE 'C%') FROM lines"
        ).fetchone()
        n = counts[0]
        missing = {k: n - v for k, v in zip(cols, counts[1:])}
        repeated = (
            n - run(f"SELECT count(*) FROM (SELECT DISTINCT {fields} FROM lines)").fetchone()[0]
        )
        quality = {
            "Repeated rows beyond first": repeated,
            "Negative quantity": counts[-3],
            "Nonpositive price": counts[-2],
            "C invoice lines": counts[-1],
        }
        data = {"Quantity": [], "Unit price (£)": [], "Line value (£)": []}
        bins = [0] * 7
        import bisect

        for q, u, v in run("SELECT Quantity,UnitPrice,pence FROM lines WHERE " + team.SALE):
            data["Quantity"].append(q)
            data["Unit price (£)"].append(u)
            data["Line value (£)"].append(v / 100)
            bins[bisect.bisect_right([500, 1000, 2000, 5000, 10000, 50000], v)] += 1
        stats = {k: describe(v) for k, v in data.items()}
        links = [[x, y, st.correlation(data[x], data[y])] for x, y in combinations(data, 2)]
        sales = len(data["Quantity"])
        del data
        markets = run(
            "SELECT Country,count(*),sum(pence) FROM lines WHERE "
            + team.SALE
            + " GROUP BY Country ORDER BY 3 DESC"
        ).fetchall()
        customers = run(
            "SELECT min(Country),sum(pence) FROM lines WHERE "
            + team.SALE
            + " AND CustomerID IS NOT NULL GROUP BY CustomerID HAVING count(distinct Country)=1 ORDER BY CustomerID"
        ).fetchall()
        test = compare(customers)
        gross = sum(r[2] for r in markets)
        if (
            sum(bins) != sales
            or sum(r[1] for r in markets) != sales
            or gross != run("SELECT SUM(pence) FROM lines WHERE " + team.SALE).fetchone()[0]
        ):
            raise ValueError("EDA totals failed reconciliation.")
    return dict(
        n=n,
        sales=sales,
        missing=missing,
        quality=quality,
        stats=stats,
        links=links,
        bins=bins,
        test=test,
        gross=gross / 100,
        markets=[[k, c, v / 100] for k, c, v in markets],
        sql=sql,
    )


def explore():
    data = profile(analyst.Path(analyst.__file__).with_name("retail.db").stat().st_mtime_ns)
    v = data["stats"]["Line value (£)"]
    missing = data["missing"]["CustomerID"]
    facts = dict(
        coverage=f"{missing / data['n']:.1%} of ledger lines lack a customer ID. Customer analysis excludes those lines.",
        spread=f"Median line value is £{v['median']:,.2f}. The mean is £{v['mean']:,.2f}. Review the upper tail before using the mean as a typical sale.",
        market=f"{data['markets'][0][0]} accounts for {data['markets'][0][2] / data['gross']:.1%} of gross sales. Check other markets separately.",
    )
    selected = team.model_choice(
        "Choose the first finding for a sales analyst reviewing data quality. " + str(facts),
        list(facts),
    )
    order = [selected or "coverage"]
    order.extend(k for k in facts if k not in order)
    return dict(
        eda=data,
        facts=[facts[k] for k in order],
        mode="Qwen ranked findings" if selected else "Rule-based ranking",
    )
