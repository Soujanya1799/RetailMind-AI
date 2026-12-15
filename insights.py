"""Explicit, deterministic responses backed by the same dashboard snapshot."""

from pathlib import Path
import json


def prediction(q):
    key = q.lower().strip(" ?.").strip()
    if key not in [
        "forecast sales",
        "forecast sales for the next 13 weeks",
        "show unusual invoices",
        "show inactivity risk",
    ]:
        return None
    d = json.loads(Path(__file__).with_name("snapshot.json").read_text(encoding="utf8"))
    if key.startswith("forecast"):
        r = d["sales"]
        err = sum(r["test"]) / sum(r["actual"][39:]) - 1
        title = f"13 weeks · £{sum(r['forecast']):,.0f} projected"
        note = f"Historical scenario from 5 Dec 2011. {r['winner']} had a {err:+.1%} test total error. Do not use alone for inventory decisions."
        rows = list(zip(d["dates"][52:], r["forecast"]))
        label = "GBP"
    elif key == "show inactivity risk":
        r = d["risk"]
        title = "Highest 30-day inactivity scores"
        note = f"{r['winner']} · active in the 90 days before 5 Dec 2011. Scores are percentages, not confirmed losses."
        rows = [["ID " + str(x[0]), round(x[-1] * 100, 2)] for x in r["records"]]
        label = "Percent"
    else:
        title = "Unusual invoice values"
        note = (
            "Ordered by Isolation Forest anomaly score. Confirm bulk orders before taking action."
        )
        rows = [[x[0], x[3]] for x in d["flags"]]
        label = "GBP"
    return dict(
        title=title,
        note=note,
        rows=rows,
        label=label,
        mode="Historical snapshot",
        sql=["See Predictions and train.py for training and validation details."],
    )
