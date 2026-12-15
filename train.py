"""Rebuild the local prediction snapshot. Run separately from the dashboard."""

import os

for k in ["OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"]:
    os.environ[k] = "1"
import json, sqlite3, statistics
from pathlib import Path
from collections import Counter, defaultdict
from datetime import date, timedelta
from itertools import combinations
import numpy as np
from sklearn.cluster import KMeans
from sklearn.ensemble import RandomForestClassifier, IsolationForest
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, brier_score_loss
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from statsmodels.tsa.arima.model import ARIMA
from statsmodels.tsa.holtwinters import ExponentialSmoothing
import xgboost as xgb

ROOT = Path(__file__).resolve().parent
START = date(2010, 12, 6)
END = date(2011, 12, 5)
H = 13
SEED = 42


def features(y):
    return [y[-1], y[-2], y[-4], np.mean(y[-4:]), np.mean(y[-8:])]


def forecasts(y):
    history = list(y)
    x = np.array([features(y[:i]) for i in range(8, len(y))])
    model = xgb.XGBRegressor(
        max_depth=2, n_estimators=40, learning_rate=0.06, n_jobs=1, random_state=SEED
    )
    model.fit(x, y[8:])
    for _ in range(H):
        history.append(max(0, float(model.predict(np.array([features(history)]))[0])))
    xgbforecast = np.array(history[-H:])
    holt = ExponentialSmoothing(y, trend="add", damped_trend=True).fit().forecast(H)
    ar = ARIMA(y / 1000, order=(1, 1, 0)).fit().forecast(H) * 1000
    return {
        "Last week": np.repeat(y[-1], H),
        "Four-week mean": np.repeat(y[-4:].mean(), H),
        "Damped Holt": np.maximum(holt, 0),
        "ARIMA (1,1,0)": np.maximum(ar, 0),
        "XGBoost": xgbforecast,
    }, model


def evaluate(values):
    y = np.asarray(values, dtype=float)
    assert len(y) == 52
    valid, _ = forecasts(y[:26])
    test, _ = forecasts(y[:39])
    future, model = forecasts(y)
    errors = {
        name: [float(np.mean(abs(v - y[26:39]))), float(np.mean(abs(test[name] - y[39:])))]
        for name, v in valid.items()
    }
    winner = min(errors, key=lambda k: errors[k][0])
    attrs = model.get_booster().predict(xgb.DMatrix(np.array([features(y)])), pred_contribs=True)[0]
    assert np.isclose(attrs.sum(), future["XGBoost"][0], rtol=0.0001)
    return dict(
        winner=winner,
        errors=errors,
        actual=y.tolist(),
        test=test[winner].tolist(),
        forecast=future[winner].tolist(),
        xgb=float(future["XGBoost"][0]),
        shap=attrs.astype(float).tolist(),
    )


def customer_window(events, cut):
    past = defaultdict(list)
    bought = set()
    for cid, day, amount in events:
        days = (cut - day).days
        if 0 < days <= 90:
            past[cid].append((days, amount))
        elif -30 < days <= 0:
            bought.add(cid)
    ids = sorted(past)
    x = np.array(
        [[min(d for d, v in past[i]), len(past[i]), sum(v for d, v in past[i]) / 100] for i in ids]
    )
    return ids, x, np.array([int(i not in bought) for i in ids])


def customers(events):
    cuts = [date(2011, m, 1) for m in range(4, 12)] + [END]
    windows = [customer_window(events, c) for c in cuts]

    def fit(k):
        x = np.vstack([a for _, a, _ in windows[:k]])
        y = np.concatenate([b for _, _, b in windows[:k]])
        target = windows[k][1]
        models = {"Base rate": np.full(len(target), y.mean())}
        for name, model in [
            ("Logistic regression", make_pipeline(StandardScaler(), LogisticRegression())),
            (
                "Random forest",
                RandomForestClassifier(
                    n_estimators=100, min_samples_leaf=30, random_state=SEED, n_jobs=1
                ),
            ),
        ]:
            models[name] = model.fit(np.log1p(x), y).predict_proba(np.log1p(target))[:, 1]
        return models

    valid, test, now = fit(6), fit(7), fit(8)
    scores = {
        k: [
            float(brier_score_loss(windows[6][2], v)),
            float(brier_score_loss(windows[7][2], test[k])),
            float(roc_auc_score(windows[7][2], test[k])),
        ]
        for k, v in valid.items()
    }
    winner = min(scores, key=lambda k: scores[k][0])
    ids, x, _ = windows[-1]
    groups = KMeans(n_clusters=4, random_state=SEED, n_init=20).fit_predict(
        StandardScaler().fit_transform(np.log1p(x))
    )
    segments = []
    labels = {}
    for j, g in enumerate(sorted(set(groups), key=lambda g: -np.median(x[groups == g, 2]))):
        segment = x[groups == g]
        labels[g] = "Group " + str(j + 1)
        segments.append(
            [
                labels[g],
                len(segment),
                *np.median(segment, axis=0).tolist(),
                float(now[winner][groups == g].mean()),
            ]
        )
    records = [
        [i, labels[g], int(r), int(f), float(m), float(p)]
        for i, g, (r, f, m), p in zip(ids, groups, x, now[winner])
    ]
    return dict(
        winner=winner,
        scores=scores,
        segments=segments,
        records=sorted(records, key=lambda r: -r[-1]),
        testSize=len(windows[7][0]),
    )


def build():
    from bootstrap import restore

    restore()
    db = sqlite3.connect((ROOT / "retail.db").as_uri() + "?mode=ro", uri=True)
    sql = """SELECT InvoiceNo,substr(InvoiceDate,1,10),CAST(CustomerID AS INTEGER),StockCode,Quantity,pence,Description
    FROM lines WHERE InvoiceDate>='2010-12-06' AND InvoiceDate<'2011-12-05'
    AND Quantity>0 AND UnitPrice>0 AND InvoiceNo NOT LIKE 'C%' ORDER BY InvoiceDate,InvoiceNo"""
    sales = np.zeros(52)
    counts = Counter()
    series = defaultdict(lambda: np.zeros(52))
    invoices = defaultdict(lambda: [0, 0, 0])
    baskets = defaultdict(set)
    descriptions = {}
    for inv, day, cid, sku, q, p, desc in db.execute(sql):
        dt = date.fromisoformat(day)
        i = (dt - START).days // 7
        sales[i] += p
        a = invoices[inv, dt, cid]
        a[0] += q
        a[1] += p
        a[2] += 1
        if sku and sku[0].isdigit():
            if i < 26:
                counts[sku] += 1
            series[sku][i] += q
            baskets[inv].add(sku)
            descriptions[sku] = desc or sku
    db.close()
    print("Forecasting", flush=True)
    products = {
        sku: dict(name=descriptions[sku], **evaluate(series[sku]))
        for sku, _ in counts.most_common(5)
    }
    events = [(cid, dt, p) for (inv, dt, cid), (q, p, n) in invoices.items() if cid is not None]
    risk = customers(events)
    features = np.log1p(np.array(list(invoices.values())))
    forest = IsolationForest(contamination=0.01, random_state=SEED, n_jobs=1).fit(features)
    anomaly = -forest.score_samples(features)
    flags = sorted(
        [
            [inv, str(dt), q, p / 100, n, float(score)]
            for ((inv, dt, cid), (q, p, n)), score in zip(invoices.items(), anomaly)
            if score > -forest.offset_
        ],
        key=lambda r: -r[-1],
    )
    freq = Counter(k for b in baskets.values() for k in b)
    common = set(k for k, _ in freq.most_common(120))
    pairs = Counter(pair for b in baskets.values() for pair in combinations(sorted(b & common), 2))
    rules = []
    for (x, y), n in pairs.items():
        if n < 40:
            continue
        for a, b in [(x, y), (y, x)]:
            rules.append(
                [
                    a,
                    descriptions[a],
                    b,
                    descriptions[b],
                    n,
                    n / freq[a],
                    n * len(baskets) / (freq[a] * freq[b]),
                ]
            )
    result = dict(
        sales=evaluate(sales / 100),
        products=products,
        risk=risk,
        flags=flags,
        invoices=len(invoices),
        rules=sorted(rules, key=lambda r: -r[5]),
        baskets=len(baskets),
        dates=[str(START + timedelta(weeks=i)) for i in range(65)],
    )
    tmp = ROOT / "snapshot.tmp"
    tmp.write_text(json.dumps(result, allow_nan=False), encoding="utf8")
    tmp.replace(ROOT / "snapshot.json")
    print(result["sales"]["errors"], risk["scores"], len(flags), len(rules))


if __name__ == "__main__":
    build()
