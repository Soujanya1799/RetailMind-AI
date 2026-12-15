"""Paired plan and answer tests. Gold answers aggregate raw rows in Python."""

import os, sys, json, time, sqlite3, collections
from pathlib import Path
import analyst as a, telemetry as m

BASE = Path(__file__).resolve().parent
CASES = [
    ("Show gross sales in Italy", dict(country="Italy")),
    (
        "How many orders in Germany in November 2011",
        dict(metric="orders", country="Germany", period="2011-11"),
    ),
    ("Top 5 products in France by sales", dict(country="France", group="product", limit=5)),
    ("Distinct customers in Belgium", dict(metric="customers", country="Belgium")),
    ("Monthly units sold in Spain", dict(metric="units", group="month", country="Spain")),
    ("Cancelled value in October 2011", dict(metric="cancellations", period="2011-10")),
    (
        "Top 3 countries by orders in July 2011",
        dict(metric="orders", group="country", limit=3, period="2011-07"),
    ),
    ("Show monthly revenue in the UK", dict(country="United Kingdom", group="month")),
]


def reference():
    groups = [collections.defaultdict(lambda: [0, set()]) for _ in CASES]
    db = a.connect()
    for inv, sku, q, dt, price, cid, country, amount in db.execute(
        "SELECT InvoiceNo,StockCode,Quantity,InvoiceDate,UnitPrice,CustomerID,Country,pence FROM lines"
    ):
        if price <= 0:
            continue
        cancel = inv.upper().startswith("C")
        for i, (_, spec) in enumerate(CASES):
            metric = spec.get("metric", "sales")
            if spec.get("country", country) != country or not dt.startswith(spec.get("period", "")):
                continue
            if metric == "cancellations":
                if not cancel or q >= 0:
                    continue
            elif cancel or q <= 0:
                continue
            k = {"product": sku, "country": country, "month": dt[:7]}.get(
                spec.get("group"), "Total"
            )
            pair = groups[i][k]
            if metric == "orders":
                pair[1].add(inv)
            elif metric == "customers":
                if cid is not None:
                    pair[1].add(cid)
            else:
                pair[0] += q if metric == "units" else abs(amount)
    db.close()
    out = []
    for (_, spec), d in zip(CASES, groups):
        metric = spec.get("metric", "sales")
        rows = [
            [
                k,
                len(z)
                if metric in ("orders", "customers")
                else v
                if metric == "units"
                else v / 100,
            ]
            for k, (v, z) in d.items()
        ]
        rows.sort(key=lambda r: r[0] if spec.get("group") == "month" else (-r[1], r[0]))
        out.append(rows[: spec.get("limit")])
    return out


def run(model):
    if model not in ["offline", "qwen2.5:1.5b", "qwen2.5:7b"]:
        raise ValueError("Use offline, qwen2.5:1.5b or qwen2.5:7b")
    os.environ["OLLAMA_MODEL"] = "" if model == "offline" else model
    output = []
    for (q, spec), expected in zip(CASES, reference()):
        e = m.new("/benchmark")
        e["benchmark"] = True
        token = m.active.set(e)
        start = time.perf_counter()
        try:
            ans = a.ask(q)
            ok = ans["rows"] == expected and ans["plan"] == dict(a.DEFAULT, **spec)
            route = ans["mode"]
        except Exception as err:
            ok = False
            route = type(err).__name__
        finally:
            m.active.reset(token)
        result = dict(
            question=q,
            model=model,
            raw=None if model == "offline" else e.get("raw") == dict(a.DEFAULT, **spec),
            correct=ok,
            route=route,
            seconds=round(time.perf_counter() - start, 3),
            prompt=e["prompt"],
            output=e["output"],
            calls=e["calls"],
            failures=e["failures"],
        )
        print(result, flush=True)
        output.append(result)
    path = BASE / ("eval_" + model.split(":")[-1] + ".json")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(output, indent=2))
    tmp.replace(path)


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "offline")
