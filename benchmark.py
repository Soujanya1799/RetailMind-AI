"""Run separately for offline and live modes. Independent reference uses Python aggregation."""

import analyst as a, csv, time, os, statistics, sys
from collections import defaultdict


def reference():
    data = defaultdict(lambda: [0, set(), 0, set(), 0])
    db = a.connect()
    for inv, dt, country, qty, price, cid, amount in db.execute(
        "SELECT InvoiceNo,InvoiceDate,Country,Quantity,UnitPrice,CustomerID,pence FROM lines"
    ):
        if price <= 0:
            continue
        cancelled = inv.upper().startswith("C")
        for loc, period in [(country, ""), ("", dt[:7])]:
            if not loc and period not in ("2011-03", "2011-11"):
                continue
            if not period and loc not in places:
                continue
            d = data[loc, period]
            if cancelled and qty < 0:
                d[4] -= amount
            if not cancelled and qty > 0:
                d[0] += amount
                d[1].add(inv)
                d[2] += qty
                if cid is not None:
                    d[3].add(cid)
    db.close()
    return {k: [x / 100, len(y), z, len(w), v / 100] for k, (x, y, z, w, v) in data.items()}


places = [
    "Germany",
    "France",
    "Spain",
    "Belgium",
    "Australia",
    "United Kingdom",
    "Norway",
    "Netherlands",
]
metrics = ["sales", "orders", "units", "customers", "cancellations"]


def main():
    ref = reference()
    mode = "live" if os.getenv("OLLAMA_MODEL") else "offline"
    timings = []
    passed = 0
    with open("evidence/results_" + mode + ".csv", "w", newline="", encoding="utf8") as out:
        writer = csv.writer(out)
        writer.writerow(["Question", "Expected", "Observed", "Passed", "Seconds", "Route"])
        for (country, period), values in sorted(ref.items()):
            name = country or {"2011-03": "March 2011", "2011-11": "November 2011"}[period]
            for i, text in enumerate(
                [
                    "Show gross sales",
                    "How many orders",
                    "Total units sold",
                    "Distinct customers",
                    "Cancelled value",
                ]
            ):
                q = text + " in " + name
                start = time.perf_counter()
                try:
                    r = a.ask(q)
                    actual = r["rows"][0][1]
                    route = r["mode"]
                    ok = r["rows"] == [["Total", values[i]]] and r["plan"] == dict(
                        a.DEFAULT, country=country, period=period, metric=metrics[i]
                    )
                except Exception as e:
                    actual = str(e)
                    route = "error"
                    ok = False
                timings.append(time.perf_counter() - start)
                passed += ok
                writer.writerow([q, values[i], actual, ok, round(timings[-1], 3), route])
                out.flush()
    print(mode, passed, "/", len(timings), "mean seconds", round(statistics.mean(timings), 3))
    return passed == len(timings) == 50


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
