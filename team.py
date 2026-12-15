import telemetry as monitor

"""Sequential supervisor and specialist agents for month-to-month investigations."""
import re, os, json, calendar, urllib.request, time
from typing import TypedDict
from contextlib import closing
import analyst as a

MONTHS = {calendar.month_name[i].lower(): i for i in range(1, 13)}
DIMS = {"country": "Country", "product": "StockCode"}
SALE = "Quantity>0 AND UnitPrice>0 AND InvoiceNo NOT LIKE 'C%'"
GUIDE = "Try “Compare sales in September and October 2011 by country and product”. Use two different full months, December 2010 to November 2011."


class Case(TypedDict, total=False):
    q: str
    todo: list
    log: list
    sql: list
    periods: list
    dims: list
    audit: list
    totals: list
    groups: dict
    findings: list
    result: dict
    ai: list


def model_choice(task, options):
    if not os.getenv("OLLAMA_MODEL"):
        return None
    schema = {
        "type": "object",
        "properties": {"choice": {"type": "string", "enum": options}},
        "required": ["choice"],
    }
    payload = dict(
        model=os.environ["OLLAMA_MODEL"],
        format=schema,
        prompt=task + " Choose exactly one: " + json.dumps(options),
        stream=False,
        keep_alive="2m",
        options=dict(
            num_gpu=0,
            num_ctx=4096 if os.getenv("OLLAMA_MODEL", "").endswith(":7b") else 2048,
            num_thread=4,
            num_predict=48,
            temperature=0,
        ),
    )
    try:
        with (
            monitor.measure("model"),
            urllib.request.urlopen(
                os.getenv("RETAIL_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
                + "/api/generate",
                json.dumps(payload).encode(),
                timeout=120,
            ) as response,
        ):
            item = monitor.decode(response)["choice"]
            return item if item in options else None
    except (OSError, KeyError, TypeError, ValueError):
        return None


def plan(s):
    q = s["q"].lower().strip(" ?.").replace("–", " to ")
    pattern = r"\b(" + "|".join(MONTHS) + r")(?:\s+(20\d\d))?\b"
    pairs = re.findall(pattern, q)
    if len(pairs) != 2 or not any(y for _, y in pairs):
        raise ValueError(GUIDE)
    years = [y or pairs[1 - i][1] for i, (_, y) in enumerate(pairs)]
    dates = [f"{y}-{MONTHS[m]:02}" for y, (m, _) in zip(years, pairs)]
    if len(set(dates)) != 2 or any(not "2010-12" <= d <= "2011-11" for d in dates):
        raise ValueError("December 2011 has only nine days. " + GUIDE)
    rest = re.sub(pattern, " ", q)
    rest = re.sub(
        r"\b(compare|versus|vs|and|to|what|why|did|drove|drive|change|changes|the|in|from|between|sales|gross|revenue|by|country|countries|market|markets|product|products|stock codes|show|me|which|explain|increase|decrease|decline|growth|for|both|investigate|analyse|analyze)\b",
        " ",
        rest,
    )
    if rest.strip(" ,") or not re.search(r"\b(sales|revenue)\b", q):
        raise ValueError(GUIDE)
    country = bool(re.search("countr|market", q))
    product = bool(re.search("product|stock code", q))
    scope = "both" if country == product or "both" in q else "product" if product else "country"
    choice = model_choice(
        "Select the requested sales breakdown. If unspecified select both. Question: " + q,
        ["country", "product", "both"],
    )
    dims = list(DIMS) if scope == "both" else [scope]
    route = "Qwen confirmed" if choice == scope else "rule correction" if choice else "rules"
    return dict(
        periods=sorted(dates),
        dims=dims,
        ai=[route],
        todo=["quality", "ledger"] + dims + ["critic", "report"],
    ), route + " · " + ", ".join(dims)


def query(s, sql, params):
    s["sql"].append(sql + "\n" + json.dumps(params))
    with closing(a.connect()) as db:
        return db.execute(sql, params).fetchall()


def quality(s):
    rows = query(
        s,
        "SELECT substr(InvoiceDate,1,7),count(*),sum(CustomerID IS NULL),sum(Description IS NULL) FROM lines WHERE substr(InvoiceDate,1,7) IN (?,?) GROUP BY 1 ORDER BY 1",
        s["periods"],
    )
    if len(rows) != 2:
        raise ValueError("Both months must have transactions.")
    return dict(audit=rows), f"{sum(r[1] for r in rows):,} lines inspected"


def ledger(s):
    totals = query(
        s,
        "SELECT substr(InvoiceDate,1,7),SUM(pence),COUNT(DISTINCT InvoiceNo) FROM lines WHERE "
        + SALE
        + " AND substr(InvoiceDate,1,7) IN (?,?) GROUP BY 1 ORDER BY 1",
        s["periods"],
    )
    if len(totals) != 2 or min(t[1] for t in totals) <= 0:
        raise ValueError("Missing positive sales.")
    return dict(totals=totals), "Sales and distinct invoices for both months"


def breakdown(s):
    name = s["todo"][0]
    col = DIMS[name]
    sql = f"""SELECT {col},SUM(CASE WHEN substr(InvoiceDate,1,7)=? THEN pence ELSE 0 END),
    SUM(CASE WHEN substr(InvoiceDate,1,7)=? THEN pence ELSE 0 END)
    FROM lines WHERE {SALE} AND substr(InvoiceDate,1,7) IN (?,?) GROUP BY 1"""
    rows = query(s, sql, s["periods"] * 2)
    rows = sorted([(k, x, y, y - x) for k, x, y in rows], key=lambda r: (-abs(r[3]), r[0]))
    return dict(
        groups={**s["groups"], name: rows}
    ), f"{len(rows):,} groups ranked by absolute change"


def critic(s):
    for name in s["dims"]:
        rows = s["groups"][name]
        for idx, t in enumerate(s["totals"], 1):
            if sum(r[idx] for r in rows) != t[1] or any(r[2] - r[1] != r[3] for r in rows):
                if monitor.active.get() is not None:
                    monitor.active.get()["checks"] += 1
                    monitor.active.get()["badchecks"] += 1
                raise ValueError("Report withheld. Totals failed reconciliation for " + name)
            monitor.check(True)
    return {}, "Each breakdown matches both monthly totals to the penny"


def report(s):
    a1, b = s["totals"]
    diff = b[1] - a1[1]
    facts = {
        "invoices": f"Distinct sales invoices changed from {a1[2]:,} to {b[2]:,}. Average gross sale per invoice moved from £{a1[1] / 100 / a1[2]:,.2f} to £{b[1] / 100 / b[2]:,.2f}."
    }
    for dim, rows in s["groups"].items():
        k, x, y, d = rows[0]
        facts[dim] = (
            f"Largest absolute {dim} change: {k} (£{d / 100:+,.2f}). The remaining groups together changed by £{(diff - d) / 100:+,.2f}."
        )
    first = model_choice(
        "Select the finding most relevant to " + s["q"] + " Evidence: " + json.dumps(facts),
        list(facts),
    )
    route = "Qwen ranked evidence" if first else "rule ranking"
    first = first or s["dims"][0]
    highlights = [facts[first]] + [v for k, v in facts.items() if k != first]
    rows = {d: [[k, delta / 100] for k, x, y, delta in rr] for d, rr in s["groups"].items()}
    result = dict(
        title=f"Gross sales {diff / a1[1]:+.1%}  ·  £{diff / 100:+,.2f}",
        label="GBP",
        mode=a.ENGINE + " / " + " / ".join(s["ai"] + [route]),
        rows=rows[s["dims"][0]],
        views=rows,
        sql=s["sql"],
        plan=dict(months=s["periods"], dimensions=s["dims"]),
        facts=highlights,
        note=f"{a1[0]}  £{a1[1] / 100:,.2f}   →   {b[0]}  £{b[1] / 100:,.2f}",
        audit=s["audit"],
        details=s["groups"],
    )
    return dict(result=result), route


WORK = {
    "planner": plan,
    "quality": quality,
    "ledger": ledger,
    "country": breakdown,
    "product": breakdown,
    "critic": critic,
    "report": report,
}


def supervisor(s):
    return s["todo"][0] if s["todo"] else "done"


def work(s):
    name = supervisor(s)
    start = time.perf_counter()
    state = dict(s, sql=list(s["sql"]))
    updates, note = monitor.observe(name)(WORK[name])(state)
    updates.setdefault("todo", s["todo"][1:])
    updates["sql"] = state["sql"]
    updates["log"] = s["log"] + [[name, note, round(time.perf_counter() - start, 3)]]
    return updates


if a.ENGINE == "LangGraph":
    graph = a.StateGraph(Case)
    graph.add_node("supervisor", lambda s: {"todo": s["todo"]})
    graph.add_edge(a.START, "supervisor")
    for name in WORK:
        graph.add_node(name, work)
        graph.add_edge(name, "supervisor")
    graph.add_conditional_edges("supervisor", supervisor, {**{k: k for k in WORK}, "done": a.END})
    workflow = graph.compile()


def investigate(q):
    s = Case(q=q, todo=["planner"], log=[], sql=[], groups={})
    if a.ENGINE == "LangGraph":
        s = workflow.invoke(s)
    else:
        while s["todo"]:
            s.update(work(s))
    return dict(s["result"], trace=s["log"])
