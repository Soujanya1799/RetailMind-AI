"""Per-request counters. No prompt, result, SQL or response body is persisted."""

from contextvars import ContextVar
import time, json, os, sqlite3
from contextlib import contextmanager, closing
from pathlib import Path

active = ContextVar("retail_event", default=None)


def new(path):
    return dict(
        path=path,
        status="ok",
        model="offline",
        calls=0,
        failures=0,
        prompt=0,
        output=0,
        sql=0,
        failed_sql=0,
        checks=0,
        badchecks=0,
        corrections=0,
        agents=[],
        error="",
        model_ms=0,
    )


def note(**kw):
    event = active.get()
    if event is not None:
        event.update(kw)


@contextmanager
def measure(key):
    e = active.get()
    if e is None:
        yield
        return
    started = time.perf_counter()
    if key == "model":
        e["model"] = os.getenv("OLLAMA_MODEL") or "offline"
        e["calls"] += 1
    else:
        e["sql"] += 1
    try:
        yield
    except Exception:
        e["failures" if key == "model" else "failed_sql"] += 1
        raise
    finally:
        if key == "model":
            e["model_ms"] += round(1000 * (time.perf_counter() - started))


def decode(response):
    payload = json.load(response)
    e = active.get()
    if e is not None:
        e["prompt"] += payload.get("prompt_eval_count") or 0
        e["output"] += payload.get("eval_count") or 0
    obj = json.loads(payload["response"])
    if e is not None and e.get("benchmark") and "raw" not in e:
        e["raw"] = obj
    return obj


import functools
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
DB = Path(os.getenv("RETAIL_STATE_DIR", str(ROOT))) / "monitor.sqlite"
ROUTES = {"/", "/ask", "/overview", "/chat", "/report"}


def observe(name):
    def wrap(fn):
        @functools.wraps(fn)
        def traced(*args, **kwargs):
            e = active.get()
            if e is None:
                return fn(*args, **kwargs)
            started = time.perf_counter()
            ok = False
            try:
                result = fn(*args, **kwargs)
                ok = True
                return result
            finally:
                e["agents"].append([name, round(1000 * (time.perf_counter() - started)), ok])

        return traced

    return wrap


def fail(exc):
    note(error=type(exc).__name__, status="rejected" if isinstance(exc, ValueError) else "error")


class Connection(sqlite3.Connection):
    def execute(self, sql, *args, **kwargs):
        if sql.lstrip().upper().startswith("SELECT"):
            with measure("sql"):
                return super().execute(sql, *args, **kwargs)
        return super().execute(sql, *args, **kwargs)


def connect():
    con = sqlite3.connect(DB, timeout=2)
    con.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
    return con


store_error = False


@contextmanager
def request(path):
    global store_error
    event = new(path if path in ROUTES else "other")
    token = active.set(event)
    start = time.perf_counter()
    try:
        yield event
    except Exception as exc:
        fail(exc)
        raise
    finally:
        active.reset(token)
        event["ms"] = round((time.perf_counter() - start) * 1000)
        event["utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            with closing(connect()) as con, con:
                con.execute("INSERT INTO events(data) VALUES (?)", (json.dumps(event),))
                con.execute("DELETE FROM events WHERE id<=(SELECT MAX(id)-1000 FROM events)")
            store_error = False
        except sqlite3.Error:
            store_error = True


try:
    import psutil

    def machine():
        cpu = psutil.cpu_percent(interval=0.1)
        mem = psutil.virtual_memory()
        return dict(
            cpu=cpu, ram=mem.percent, app=round(psutil.Process().memory_info().rss / 1048576, 1)
        )
except ImportError:

    def machine():
        return None


def dashboard():
    events = []
    read_error = False
    try:
        with closing(connect()) as db:
            events = [
                json.loads(d)
                for (d,) in db.execute("SELECT data FROM events ORDER BY id DESC LIMIT 1000")
            ]
    except sqlite3.Error:
        read_error = True
    runs = []
    for name in ["offline", "1.5b", "7b"]:
        p = ROOT / f"eval_{name}.json"
        if p.exists():
            runs.extend(json.loads(p.read_text()))
    return dict(events=events, bench=runs, machine=machine(), warning=store_error or read_error)


def check_result(result):
    event = active.get()
    if not event:
        return
    if "clarify" in result:
        note(status="clarify")
    mode = result.get("mode", "")
    if "correction" in mode:
        event["corrections"] += 1
    if "recovery" in mode or result.get("recovered"):
        note(status="recovered")
    if result.get("aligned"):
        check(all(abs(y - x - d) < 0.005 for _, x, y, d in result["aligned"]))


def check(ok):
    event = active.get()
    if event is not None:
        event["checks"] += 1
        if not ok:
            event["badchecks"] += 1
    if not ok:
        raise ValueError("Evidence mismatch. Results withheld.")


def validate_scope(q, plan, countries):
    """Check explicit user qualifiers even when the rules cannot parse the full question."""
    import re, calendar

    names = [c for c in countries if re.search(r"\b" + re.escape(c.lower()) + r"\b", q)]
    if re.search(r"\buk\b", q):
        names.append("United Kingdom")
    years = re.findall(r"\b20\d\d\b", q)
    months = [
        i
        for i in range(1, 13)
        if re.search(
            r"\b(?:"
            + calendar.month_name[i].lower()
            + "|"
            + calendar.month_abbr[i].lower()
            + r")\b",
            q,
        )
    ]
    top = re.search(r"\btop\s+(\d+)", q)
    if names:
        check(set(names) == {plan["country"]})
    if years:
        check(set(years) == {plan["period"][:4]})
    if months:
        check(len(months) == 1 and plan["period"].endswith(f"-{months[0]:02}"))
    if top:
        check(plan["limit"] == int(top[1]))
