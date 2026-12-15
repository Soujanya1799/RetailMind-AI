import telemetry as monitor

"""A constrained text-to-SQL pipeline. All SQL identifiers come from constants."""
import calendar, json, os, re, sqlite3, urllib.request
from datetime import date
from typing import TypedDict
from pathlib import Path

from bootstrap import restore

DB = restore().as_uri() + "?mode=ro"
GROUP = {
    "country": "Country",
    "customer": "CAST(CustomerID AS INTEGER)",
    "product": "StockCode",
    "month": "substr(InvoiceDate,1,7)",
    "total": "'Total'",
}
METRIC = {
    "sales": "SUM(pence)",
    "orders": "COUNT(DISTINCT InvoiceNo)",
    "units": "SUM(Quantity)",
    "customers": "COUNT(DISTINCT CustomerID)",
    "cancellations": "SUM(ABS(pence))",
}
DEFAULT = dict(
    metric="sales", group="total", country="", period="", limit=0, over_gbp=0, inactive_months=0
)
HELP = "Try “Top 5 products in France in November 2011 by sales” or “Monthly orders in Germany”."


def connect():
    db = sqlite3.connect(DB, uri=True, factory=monitor.Connection)
    db.execute("PRAGMA query_only=ON")
    return db


class State(TypedDict, total=False):
    route: str
    q: str
    countries: list
    schema: list
    plan: dict
    sql: str
    args: list
    result: dict


@monitor.observe("inspect_db")
def inspect_db(s):
    db = connect()
    try:
        return dict(
            countries=[r[0] for r in db.execute("SELECT DISTINCT Country FROM lines")],
            schema=[r[1] for r in db.execute("PRAGMA table_info(lines)")],
        )
    finally:
        db.close()


def offline(question, countries):
    q = (
        question.lower()
        .strip(" ?.")
        .replace("three months", "3 months")
        .replace("worth of products", "")
        .replace("worth of product", "")
    )
    q = re.sub(r"(?<=\d),(?=\d{3}\b)", "", q)
    if re.search(r"\b(?:over|above|more than)\s*£?0\b|\b0 months?\b", q):
        raise ValueError("Use positive thresholds.")
    p = DEFAULT.copy()

    def take(pattern):
        nonlocal q
        m = re.search(r"\b(?:" + pattern + r")\b", q)
        if m:
            q = q[: m.start()] + " " + q[m.end() :]
        return m

    m = take(r"top\s+(\d+)")
    if m:
        p["limit"] = int(m[1])
        if not p["limit"]:
            raise ValueError("Choose a top count from 1 to 100.")
    m = take(r"(?:over|more than|above)\s*£?\s*(\d+)")
    if m:
        p["over_gbp"] = int(m[1])
    m = take(
        r"(?:inactive for|(?:who )?have not (?:purchased|made any purchases) in (?:the )?last|with no purchases in (?:the )?last)\s+(\d+) months?"
    )
    if m:
        p["inactive_months"] = int(m[1])
    for name in sorted(countries, key=len, reverse=True):
        if take(re.escape(name.lower()) + ("|uk" if name == "United Kingdom" else "")):
            p["country"] = name
            break
    for i in range(1, 13):
        m = take(
            f"({calendar.month_name[i].lower()}|{calendar.month_abbr[i].lower()})" + r"\s+(\d{4})"
        )
        if m:
            p["period"] = f"{m[2]}-{i:02}"
            break
    else:
        m = take(r"20\d\d(?:-\d\d)?")
        if m:
            p["period"] = m[0]
    metric = False
    for k, pattern in [
        ("customers", "unique customers|distinct customers|customer count"),
        ("sales", "(?:gross )?sales|revenue"),
        ("units", "units(?: sold)?|quantity"),
        ("orders", "orders?|invoices?"),
        ("cancellations", "cancellations|cancelled value"),
    ]:
        if take(pattern):
            p["metric"] = k
            metric = True
            break
    for k, pattern in [
        ("month", "monthly|month"),
        ("country", "countries|country|markets"),
        ("product", "products?|stock codes?"),
        ("customer", "customers?"),
    ]:
        if take(pattern):
            p["group"] = k
            break
    rest = re.sub(
        r"\b(show|me|please|the|by|for|in|from|of|what|were|was|which|are|rank|list|total|identify|who|purchased|spent|worth|and|but|with|how|many|much|did|we|have)\b",
        " ",
        q,
    )
    if rest.strip() or not (metric or p["limit"] or p["over_gbp"] or p["inactive_months"]):
        raise ValueError("I could not resolve all parts of that question. " + HELP)
    return p


def model_plan(s):
    props = {k: {"type": "integer" if type(v) == int else "string"} for k, v in DEFAULT.items()}
    props["metric"]["enum"] = [*METRIC, "unsupported"]
    props["group"]["enum"] = list(GROUP)
    props["country"]["enum"] = ["", *s["countries"]]
    schema = {
        "type": "object",
        "properties": props,
        "required": list(DEFAULT),
        "additionalProperties": False,
    }
    prompt = f"""You plan a retail report. Output JSON only. Use defaults {json.dumps(DEFAULT)}.
Metric: sales for revenue, orders for invoices, units for quantity, customers for distinct customers, cancellations for cancelled value. Use unsupported for unknown requests.
Group total unless explicitly broken down by month, country, product or customer. A single named country is a FILTER not a group. Use exact country (UK = United Kingdom). Set period YYYY-MM or YYYY or empty. Use limit only for top N. Use over_gbp only for spend thresholds. Use inactive_months only for inactivity.
Example: Monthly orders in France -> {json.dumps(dict(DEFAULT, metric="orders", group="month", country="France"))}
Example: Total units sold in March 2011 -> {json.dumps(dict(DEFAULT, metric="units", period="2011-03"))}
{s.get("feedback", "")}
Question: {json.dumps(s["q"])}"""
    body = dict(
        model=os.environ["OLLAMA_MODEL"],
        prompt=prompt,
        format=schema,
        stream=False,
        keep_alive="2m",
        options=dict(
            temperature=0,
            num_ctx=4096 if os.getenv("OLLAMA_MODEL", "").endswith(":7b") else 2048,
            num_predict=160,
            num_thread=4,
            num_gpu=0,
        ),
    )
    try:
        with (
            monitor.measure("model"),
            urllib.request.urlopen(
                os.getenv("RETAIL_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
                + "/api/generate",
                json.dumps(body).encode(),
                timeout=120,
            ) as r,
        ):
            return monitor.decode(r)
    except (OSError, KeyError, TypeError) as e:
        raise RuntimeError(
            "Local Ollama unavailable. Check ollama list and start Ollama, or run offline."
        ) from e


@monitor.observe("propose")
def propose(s):
    q = s["q"].lower()
    if re.search(
        r"\b(profit|cost|margin|forecast|average|median|net|compare|or|versus|except|excluding|bottom)\b",
        q,
    ):
        raise ValueError("Choose one supported metric and filter. " + HELP)
    if re.search(
        r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", q
    ) and not re.search(r"\b20\d\d\b", q):
        raise ValueError("Which year? Include the month and year, for example November 2011.")
    if re.search(r"\btop\s+(?!\d)", q):
        raise ValueError("How many results? Use a number from 1 to 100.")
    try:
        expected = offline(q, s["countries"])
    except ValueError:
        if not os.getenv("OLLAMA_MODEL"):
            raise
        expected = None
    if expected:
        compile_sql(dict(s, plan=expected))
    if not os.getenv("OLLAMA_MODEL"):
        return dict(plan=expected, route="Offline rules")
    for attempt in range(2):
        try:
            p = model_plan(s)
            compile_sql(dict(s, plan=p))
            if expected and p != expected:
                return dict(plan=expected, route="Ollama + rule correction")
            if not expected:
                monitor.validate_scope(q, p, s["countries"])
            return dict(plan=p, route="Ollama retry" if attempt else "Ollama")
        except ValueError as e:
            if expected:
                return dict(plan=expected, route="Ollama + rule correction")
            s = dict(s, feedback="Previous plan invalid. " + str(e))
    raise ValueError("Please clarify the metric, dates and grouping. " + HELP)


@monitor.observe("compile_sql")
def compile_sql(s):
    p = s["plan"]
    if (
        type(p) != dict
        or p.keys() != DEFAULT.keys()
        or any(type(p[k]) != type(v) for k, v in DEFAULT.items())
    ):
        raise ValueError("Unsupported plan. " + HELP)
    g, m = p["group"], p["metric"]
    period, top = p["period"], p["limit"]
    months, threshold = p["inactive_months"], p["over_gbp"]
    if g not in GROUP or m not in METRIC or p["country"] not in ["", *s["countries"]]:
        raise ValueError("Unknown metric, grouping or market.")
    if not (0 <= top <= 100 and 0 <= months <= 12 and 0 <= threshold <= 100000000):
        raise ValueError("Use at most 100 ranked results and 12 inactive months.")
    if top and g == "total" or g == "customer" and m == "customers":
        raise ValueError("Choose a meaningful ranking group.")
    if (months or threshold) and (g != "customer" or m != "sales" or period or p["country"]):
        raise ValueError(
            "Inactivity and spend thresholds require all-market, all-date customer sales."
        )
    where = [
        "Quantity<0 AND InvoiceNo LIKE 'C%'"
        if m == "cancellations"
        else "Quantity>0 AND InvoiceNo NOT LIKE 'C%'",
        "UnitPrice>0",
    ]
    args = []
    if g == "customer":
        where.append("CustomerID IS NOT NULL")
    if p["country"]:
        where.append("Country=?")
        args.append(p["country"])
    if period:
        if (
            not re.fullmatch(r"201[01](-(?:0[1-9]|1[0-2]))?", period)
            or len(period) > 4
            and period < "2010-12"
        ):
            raise ValueError("Coverage is December 2010 through 9 December 2011.")
        where.append("InvoiceDate LIKE ?")
        args.append(period + "-%")
    sql = (
        f"SELECT {GROUP[g]} AS bucket, {METRIC[m]} AS value FROM lines WHERE "
        + " AND ".join(where)
        + " GROUP BY 1"
    )
    having = []
    if threshold:
        having.append("SUM(pence)>?")
        args.append(threshold * 100)
    if months:
        having.append("MAX(InvoiceDate)<(SELECT date(MAX(InvoiceDate),?) FROM lines)")
        args.append(f"-{months} months")
    if having:
        sql += " HAVING " + " AND ".join(having)
    sql += " ORDER BY " + ("1" if g == "month" and not top else "2 DESC,1")
    if top:
        sql += " LIMIT ?"
        args.append(top)
    return dict(sql=sql, args=args)


@monitor.observe("execute")
def execute(s):
    db = connect()
    try:
        rows = db.execute(s["sql"], s["args"]).fetchall()
    finally:
        db.close()
    if not rows:
        raise ValueError("No matching rows. Try broader filters.")
    p = s["plan"]
    m, g = p["metric"], p["group"]
    money = m in ("sales", "cancellations")
    title = {
        "sales": "Gross sales",
        "cancellations": "Cancelled value",
        "customers": "Distinct known customers",
        "orders": "Distinct invoices",
        "units": "Units sold",
    }[m]
    if g != "total":
        title += " by " + g
    if p["limit"]:
        title = f"Top {p['limit']} · " + title
    note = (
        (p["country"] or "All markets")
        + " · "
        + (p["period"] or "All dates")
        + " · Coverage 1 Dec 2010 – 9 Dec 2011 (partial December 2011). "
    )
    note += (
        "Negative C lines at positive prices."
        if m == "cancellations"
        else "Positive quantities and prices, excluding C invoices."
    )
    if g == "customer":
        note += " Missing IDs excluded."
    if p["over_gbp"]:
        note += f" Lifetime spend > £{p['over_gbp']:,}."
    if p["inactive_months"]:
        note += (
            f" Last sale before 2011-{12 - p['inactive_months']:02}-09."
            if p["inactive_months"] < 12
            else " Last sale before 2010-12-09."
        )
    return {
        "result": dict(
            title=title,
            note=note,
            label="GBP" if money else m,
            rows=[[str(k), v / 100 if money else v] for k, v in rows],
            sql=[s["sql"], "Parameters " + json.dumps(s["args"])],
            plan=p,
            mode=s["route"] + " / " + ENGINE,
        )
    }


STEPS = [inspect_db, propose, compile_sql, execute]
try:
    from langgraph.graph import START, END, StateGraph
except ImportError:
    ENGINE = "Python"
else:
    ENGINE = "LangGraph"
    graph = StateGraph(State)
    previous = START
    for step in STEPS:
        graph.add_node(step.__name__, step)
        graph.add_edge(previous, step.__name__)
        previous = step.__name__
    graph.add_edge(previous, END)
    workflow = graph.compile()


def ask(q):
    state = {"q": q}
    if ENGINE == "LangGraph":
        return workflow.invoke(state)["result"]
    for step in STEPS:
        state.update(step(state))
    return state["result"]
