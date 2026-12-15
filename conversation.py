"""Stateless chat endpoint. The browser owns each thread's compact state."""

import os, re, sqlite3, time
from difflib import get_close_matches
import analyst as a
from dashboard import markets
from team import MONTHS


def query(plan):
    state = dict(plan=plan, countries=markets(), route="Context applied")
    state.update(a.compile_sql(state))
    return a.execute(state)["result"]


def compare(p, other):
    if not p["country"] or p["country"] == other or p["group"] == "country":
        raise ValueError("First choose one different market, for example “Only Germany”.")
    first = query(p)
    # Keep every matching code on the right, even outside its own top N.
    second = query(dict(p, country=other, limit=0))
    right = dict(second["rows"])
    aligned = [[k, x, right.get(k, 0), round(right.get(k, 0) - x, 4)] for k, x in first["rows"]]
    first.update(
        pair=[p["country"], other],
        aligned=aligned,
        mode="Matched comparison",
        note=f"{p['period'] or 'All dates'} · Ranked in {p['country']}. Same groups in {other}. Missing groups count as zero. Difference = {other} minus {p['country']}.",
        sql=first["sql"] + second["sql"],
    )
    return first


def clarify(message, p, pending, choices):
    return dict(clarify=message, choices=choices, memory=dict(plan=p, pending=pending))


def turn(q, memory, analyse):
    p = memory.get("plan")
    if p is not None:
        a.compile_sql(dict(plan=p, countries=markets()))
    pending = memory.get("pending") or {}
    q = q.strip().rstrip(" ?.").strip()
    t = q.lower()
    if t in ("cancel", "never mind"):
        return clarify("Pending question cancelled. Previous filters kept.", p, {}, [])
    if pending:
        original = pending.get("original", "")
        if pending.get("field") == "year" and re.fullmatch(r"20\d\d", t):
            q = re.sub(
                r"\b(" + "|".join(MONTHS) + r")\b", lambda m: m[0] + " " + t, original, flags=re.I
            )
        elif pending.get("field") == "limit" and t.isdigit():
            q = re.sub(r"\btop\b", "top " + t, original, count=1, flags=re.I)
        elif pending.get("field") == "country" and (t == "yes" or t == pending["suggest"].lower()):
            q = pending["original"] + " " + pending["suggest"]
        elif pending.get("field") == "base" and t in [x.lower() for x in markets()]:
            q = "only " + t
        t = q.lower()
    if len(q) > 400 or not t:
        raise ValueError("Please enter a shorter, nonempty question.")
    if re.search(r"\btop\s+(?!\d)", t):
        return clarify(
            "How many results? Choose 1–100.", p, dict(field="limit", original=q), ["5", "10", "20"]
        )
    if re.search(r"\b(" + "|".join(MONTHS) + r")\b", t) and not re.search(r"\b20\d\d\b", t):
        return clarify(
            "Which year should I use?",
            p,
            dict(field="year", original=q),
            ["2010", "2011"] if "december" in t else ["2011"],
        )
    names = {k.lower(): k for k in markets()}
    names["uk"] = "United Kingdom"
    comparison = re.fullmatch(
        r"(?:compare(?: it| them| that| this)? (?:with|to|against)|versus|vs) (.+)", t
    )
    short = re.sub(
        r"^(?:now |actually |instead |what about |how about |show |switch to |make it |change to |only |in |for )+",
        "",
        t,
    ).removesuffix(" instead")
    market = comparison[1] if comparison else short
    change = {}
    follow = False
    if market in names:
        follow = True
        if not comparison:
            change["country"] = names[market]
    elif short in ("all markets", "all countries", "remove country filter"):
        follow = True
        change["country"] = ""
    elif short in ("all dates", "remove date filter"):
        follow = True
        change["period"] = ""
    elif m := re.fullmatch(r"top (\d+)", short):
        if not 1 <= int(m[1]) <= 100:
            raise ValueError("Use 1–100 results.")
        follow = True
        change["limit"] = int(m[1])
    elif re.fullmatch(r"(?:20\d\d(?:-\d\d)?|(?:" + "|".join(MONTHS) + r") 20\d\d)", short):
        follow = True
        change["period"] = a.offline("sales in " + short, markets())["period"]
    elif short in ("orders", "units", "sales", "revenue", "cancellations") and t != short:
        follow = True
        change["metric"] = "sales" if short == "revenue" else short
    elif (
        comparison
        or t.startswith(("now only ", "only ", "what about ", "switch to "))
        or (
            p
            and len(t.split()) == 1
            and t not in a.METRIC
            and t not in ("eda", "revenue", "quantity")
        )
    ):
        hits = get_close_matches(market, names, n=1, cutoff=0.75)
        if hits:
            suggestion = names[hits[0]]
            return clarify(
                "Did you mean " + suggestion + "?",
                p,
                dict(
                    field="country",
                    original="compare with" if comparison else "only",
                    suggest=suggestion,
                ),
                [suggestion, "Cancel"],
            )
        raise ValueError("Choose a single known market, for example Germany or France.")
    if change.get("country") and p and p.get("group") == "country":
        change.update(group="total", limit=0)
    if follow and not p:
        raise ValueError("Start with a metric, for example “Top 10 products by sales”.")
    if comparison and not p["country"]:
        return clarify(
            "Which market should be the baseline? Select it, then repeat the comparison.",
            p,
            dict(field="base"),
            ["Germany", "France", "United Kingdom"],
        )
    if follow:
        result = compare(p, names[market]) if comparison else query(dict(p, **change))
    else:
        try:
            result = analyse(q)
        except RuntimeError as exc:
            if not os.getenv("OLLAMA_MODEL") or "Ollama" not in str(exc):
                raise
            try:
                plan = a.offline(q, markets())
            except ValueError:
                raise exc
            result = query(plan)
            result["mode"] = "Ollama unavailable · offline recovery"
    if result.get("plan", {}).get("group") == "product":
        result["note"] += " Stock codes include postage (POST) and other non-merchandise charges."
    if len(result.get("aligned", [])) > 100:
        result["note"] += " Showing and exporting the first 100 matched groups."
    plan = result.get("plan")
    if not isinstance(plan, dict) or plan.keys() != a.DEFAULT.keys():
        presets = {
            "show monthly gross sales": "month",
            "rank countries by sales": "country",
            "which stock codes generated the most sales": "product",
        }
        plan = dict(a.DEFAULT, group=presets[t]) if t in presets else None
    result["memory"] = {"plan": plan}
    return result


def respond(q, memory, analyse):
    for attempt in range(2):
        try:
            result = turn(q, memory, analyse)
            if attempt:
                result["recovered"] = True
            return result
        except sqlite3.OperationalError as exc:
            if attempt or not re.search("locked|busy", str(exc), re.I):
                raise
            time.sleep(0.15)
