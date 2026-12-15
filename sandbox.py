"""Arbitrary-dataset Text-to-SQL sandbox.

Users load CSV, SQLite or (optional) XLSX into an ephemeral analysis DB.
Questions go through schema inspection → structured plan → validation →
parameterised SELECT only. SQL identifiers always come from the inspected
schema whitelist — never from free-form model text.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

import auto_dashboard

MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS = 50_000
MAX_COLS = 100
MAX_SESSIONS = 8
TTL_SECONDS = 60 * 60
SAMPLE_LIMIT = 8
DISTINCT_CAP = 40

HELP = (
    "Try “Top 5 Region by sum of Revenue”, “Count rows by Month”, "
    "or “Average Revenue for South”. Name columns from the schema."
)

IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
METRICS = ("count", "sum", "avg", "min", "max", "count_distinct")
DEFAULT = dict(
    table="",
    metric="count",
    measure="",
    group="",
    filter_col="",
    filter_val="",
    limit=0,
)

_lock = threading.Lock()
_sessions: dict[str, dict[str, Any]] = {}


def _safe_ident(name: str, label: str = "identifier") -> str:
    if not isinstance(name, str) or not IDENT.fullmatch(name):
        raise ValueError(f"Unsupported {label}. Use letters, digits and underscore.")
    return name


def _quote(name: str) -> str:
    return '"' + _safe_ident(name).replace('"', "") + '"'


def _kind(sql_type: str, samples: list) -> str:
    t = (sql_type or "").upper()
    if any(x in t for x in ("INT", "REAL", "FLOA", "DOUB", "NUM", "DEC")):
        return "number"
    nums = 0
    seen = 0
    for v in samples:
        if v is None or v == "":
            continue
        seen += 1
        try:
            float(str(v).replace(",", ""))
            nums += 1
        except ValueError:
            pass
    if seen and nums == seen:
        return "number"
    return "text"


def _normalise_header(raw: str, used: set[str], index: int) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", (raw or "").strip())
    cleaned = cleaned.strip("_") or f"col_{index + 1}"
    if cleaned[0].isdigit():
        cleaned = "c_" + cleaned
    base = cleaned[:48]
    name = base
    n = 2
    while name.lower() in used:
        name = f"{base}_{n}"
        n += 1
    used.add(name.lower())
    return name


def _parse_csv(text: str) -> tuple[list[str], list[list[Any]]]:
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    try:
        headers_raw = next(reader)
    except StopIteration as e:
        raise ValueError("CSV is empty.") from e
    used: set[str] = set()
    headers = [_normalise_header(h, used, i) for i, h in enumerate(headers_raw)]
    if len(headers) > MAX_COLS:
        raise ValueError(f"At most {MAX_COLS} columns are supported.")
    if len(set(h.lower() for h in headers)) != len(headers):
        raise ValueError("Column names must be unique after normalisation.")
    rows: list[list[Any]] = []
    for row in reader:
        if not any(cell.strip() for cell in row):
            continue
        if len(row) < len(headers):
            row = row + [""] * (len(headers) - len(row))
        elif len(row) > len(headers):
            row = row[: len(headers)]
        values: list[Any] = []
        for cell in row:
            cell = cell.strip()
            if cell == "":
                values.append(None)
                continue
            try:
                if re.fullmatch(r"-?\d+", cell):
                    values.append(int(cell))
                else:
                    values.append(float(cell.replace(",", "")))
            except ValueError:
                values.append(cell)
        rows.append(values)
        if len(rows) > MAX_ROWS:
            raise ValueError(f"At most {MAX_ROWS:,} data rows are supported.")
    if not rows:
        raise ValueError("CSV has a header but no data rows.")
    return headers, rows


def _create_table(db: sqlite3.Connection, table: str, headers: list[str], rows: list[list[Any]]):
    kinds = []
    for i, _ in enumerate(headers):
        col_vals = [r[i] for r in rows if r[i] is not None]
        if col_vals and all(isinstance(v, (int, float)) for v in col_vals):
            kinds.append("REAL" if any(isinstance(v, float) for v in col_vals) else "INTEGER")
        else:
            kinds.append("TEXT")
    cols = ", ".join(f"{_quote(h)} {k}" for h, k in zip(headers, kinds))
    db.execute(f"CREATE TABLE {_quote(table)} ({cols})")
    placeholders = ",".join("?" * len(headers))
    db.executemany(
        f"INSERT INTO {_quote(table)} VALUES ({placeholders})",
        rows,
    )
    db.commit()


def _load_csv_bytes(db: sqlite3.Connection, raw: bytes, table: str = "data") -> str:
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            text = None
    else:
        raise ValueError("CSV must be UTF-8 or Latin-1 text.")
    headers, rows = _parse_csv(text)
    _create_table(db, table, headers, rows)
    return table


def _load_sqlite_bytes(db: sqlite3.Connection, raw: bytes) -> list[str]:
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tmp:
        tmp.write(raw)
        src_path = tmp.name
    try:
        src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
        try:
            tables = [
                r[0]
                for r in src.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY 1"
                )
            ]
            if not tables:
                raise ValueError("SQLite file has no user tables.")
            if len(tables) > 20:
                raise ValueError("At most 20 tables are supported in a sandbox upload.")
            for name in tables:
                _safe_ident(name, "table name")
                cols = list(src.execute(f"PRAGMA table_info({_quote(name)})"))
                if not cols:
                    continue
                if len(cols) > MAX_COLS:
                    raise ValueError(f"Table {name} exceeds {MAX_COLS} columns.")
                count = src.execute(f"SELECT COUNT(*) FROM {_quote(name)}").fetchone()[0]
                if count > MAX_ROWS:
                    raise ValueError(f"Table {name} exceeds {MAX_ROWS:,} rows.")
                col_defs = ", ".join(
                    f"{_quote(c[1])} {c[2] or 'TEXT'}" for c in cols
                )
                db.execute(f"CREATE TABLE {_quote(name)} ({col_defs})")
                col_list = ", ".join(_quote(c[1]) for c in cols)
                rows = src.execute(f"SELECT {col_list} FROM {_quote(name)}").fetchall()
                placeholders = ",".join("?" * len(cols))
                db.executemany(
                    f"INSERT INTO {_quote(name)} VALUES ({placeholders})",
                    rows,
                )
            db.commit()
            return tables
        finally:
            src.close()
    finally:
        Path(src_path).unlink(missing_ok=True)


def _load_xlsx_bytes(db: sqlite3.Connection, raw: bytes, table: str = "data") -> str:
    try:
        import openpyxl
    except ImportError as e:
        raise ValueError(
            "XLSX support needs openpyxl. Run: python -m pip install openpyxl"
        ) from e
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    try:
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        try:
            headers_raw = next(rows_iter)
        except StopIteration as e:
            raise ValueError("Workbook sheet is empty.") from e
        used: set[str] = set()
        headers = [
            _normalise_header("" if h is None else str(h), used, i)
            for i, h in enumerate(headers_raw)
        ]
        if len(headers) > MAX_COLS:
            raise ValueError(f"At most {MAX_COLS} columns are supported.")
        data_rows: list[list[Any]] = []
        for row in rows_iter:
            if row is None or not any(c is not None and str(c).strip() != "" for c in row):
                continue
            values = []
            for i, _ in enumerate(headers):
                cell = row[i] if i < len(row) else None
                if cell is None or (isinstance(cell, str) and cell.strip() == ""):
                    values.append(None)
                elif isinstance(cell, (int, float)):
                    values.append(cell)
                else:
                    values.append(str(cell).strip())
            data_rows.append(values)
            if len(data_rows) > MAX_ROWS:
                raise ValueError(f"At most {MAX_ROWS:,} data rows are supported.")
        if not data_rows:
            raise ValueError("Workbook has a header but no data rows.")
        _create_table(db, table, headers, data_rows)
        return table
    finally:
        wb.close()


def inspect_schema(db_path: Path) -> dict:
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        tables = []
        for (name,) in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY 1"
        ):
            info = list(db.execute(f"PRAGMA table_info({_quote(name)})"))
            row_count = db.execute(f"SELECT COUNT(*) FROM {_quote(name)}").fetchone()[0]
            columns = []
            for col in info:
                col_name = col[1]
                sql_type = col[2] or ""
                samples = [
                    r[0]
                    for r in db.execute(
                        f"SELECT {_quote(col_name)} FROM {_quote(name)} "
                        f"WHERE {_quote(col_name)} IS NOT NULL LIMIT ?",
                        (SAMPLE_LIMIT,),
                    )
                ]
                distinct = [
                    r[0]
                    for r in db.execute(
                        f"SELECT DISTINCT {_quote(col_name)} FROM {_quote(name)} "
                        f"WHERE {_quote(col_name)} IS NOT NULL LIMIT ?",
                        (DISTINCT_CAP + 1,),
                    )
                ]
                kind = _kind(sql_type, samples)
                columns.append(
                    dict(
                        name=col_name,
                        sql_type=sql_type or kind.upper(),
                        kind=kind,
                        samples=[str(s) for s in samples],
                        n_distinct=None if len(distinct) > DISTINCT_CAP else len(distinct),
                        values=[str(v) for v in distinct[:DISTINCT_CAP]]
                        if len(distinct) <= DISTINCT_CAP
                        else [],
                    )
                )
            tables.append(dict(name=name, row_count=row_count, columns=columns))
        return dict(tables=tables)
    finally:
        db.close()


def _purge_expired(now: float | None = None):
    now = now or time.time()
    dead = [k for k, v in _sessions.items() if now - v["created"] > TTL_SECONDS]
    for k in dead:
        path = Path(_sessions[k]["path"])
        path.unlink(missing_ok=True)
        del _sessions[k]
    while len(_sessions) >= MAX_SESSIONS:
        oldest = min(_sessions.items(), key=lambda kv: kv[1]["created"])[0]
        Path(_sessions[oldest]["path"]).unlink(missing_ok=True)
        del _sessions[oldest]


def _write_session(filename: str, raw: bytes) -> dict:
    if not raw:
        raise ValueError("Upload is empty.")
    if len(raw) > MAX_BYTES:
        raise ValueError(f"Files larger than {MAX_BYTES // (1024 * 1024)} MB are not supported.")
    name = Path(filename or "upload.csv").name
    suffix = Path(name).suffix.lower()
    if suffix not in {".csv", ".sqlite", ".db", ".xlsx"}:
        raise ValueError("Supported uploads: CSV, SQLite (.sqlite/.db) or XLSX.")

    fd, path_str = tempfile.mkstemp(prefix="retailmind_sandbox_", suffix=".db")
    os.close(fd)
    path = Path(path_str)
    try:
        db = sqlite3.connect(path)
        try:
            if suffix == ".csv":
                tables = [_load_csv_bytes(db, raw)]
            elif suffix in {".sqlite", ".db"}:
                tables = _load_sqlite_bytes(db, raw)
            else:
                tables = [_load_xlsx_bytes(db, raw)]
        finally:
            db.close()
        schema = inspect_schema(path)
        if not schema["tables"]:
            raise ValueError("No tables were loaded.")
        default_table = schema["tables"][0]["name"]
        dashboard = auto_dashboard.build_dashboard(str(path), schema, default_table)
        token = uuid.uuid4().hex
        with _lock:
            _purge_expired()
            _sessions[token] = dict(
                path=str(path),
                created=time.time(),
                filename=name,
                tables=tables,
                schema=schema,
                dashboard_table=default_table,
            )
        return dict(
            token=token,
            filename=name,
            schema=schema,
            dashboard=dashboard,
            limits=dict(
                max_bytes=MAX_BYTES,
                max_rows=MAX_ROWS,
                max_cols=MAX_COLS,
                ttl_seconds=TTL_SECONDS,
                offline=True,
            ),
            note=(
                "Sandbox is separate from the UCI Online Retail ledger. "
                "Plans compile to parameterised SELECT only. Sessions expire after one hour. "
                "An auto dashboard is built from column roles on load."
            ),
        )
    except Exception:
        path.unlink(missing_ok=True)
        raise


def load_bytes(filename: str, raw: bytes) -> dict:
    return _write_session(filename, raw)


def load_b64(filename: str, content_b64: str) -> dict:
    try:
        raw = base64.b64decode(content_b64, validate=False)
    except Exception as e:
        raise ValueError("Invalid base64 payload.") from e
    return load_bytes(filename, raw)


def load_path(path: str | Path) -> dict:
    """Load a file from the project tree (tests / local demos). Rejects path escape."""
    root = Path(__file__).resolve().parent
    p = Path(path)
    if not p.is_absolute():
        p = (root / p).resolve()
    else:
        p = p.resolve()
    try:
        p.relative_to(root)
    except ValueError as e:
        raise ValueError("path must stay inside the project directory.") from e
    if not p.is_file():
        raise ValueError("File not found.")
    return load_bytes(p.name, p.read_bytes())


def get_session(token: str) -> dict:
    with _lock:
        _purge_expired()
        session = _sessions.get(token)
        if not session:
            raise ValueError("Sandbox session not found or expired. Upload a dataset again.")
        path = session["path"]
        schema = session["schema"]
        dash_table = session.get("dashboard_table") or schema["tables"][0]["name"]
        filename = session["filename"]
        created = session["created"]
    dashboard = auto_dashboard.build_dashboard(path, schema, dash_table)
    return dict(
        token=token,
        filename=filename,
        schema=schema,
        dashboard=dashboard,
        created=created,
        limits=dict(
            max_bytes=MAX_BYTES,
            max_rows=MAX_ROWS,
            max_cols=MAX_COLS,
            ttl_seconds=TTL_SECONDS,
            offline=True,
        ),
    )


def dashboard_for(token: str, table: str | None = None) -> dict:
    """Rebuild auto dashboard for a sandbox session, optionally switching table."""
    with _lock:
        _purge_expired()
        session = _sessions.get(token)
        if not session:
            raise ValueError("Sandbox session not found or expired. Upload a dataset again.")
        path = session["path"]
        schema = session["schema"]
        if table:
            names = {t["name"] for t in schema["tables"]}
            if table not in names:
                raise ValueError(f"Unknown table {table!r}.")
            session["dashboard_table"] = table
        else:
            table = session.get("dashboard_table") or schema["tables"][0]["name"]
        filename = session["filename"]
    dash = auto_dashboard.build_dashboard(path, schema, table)
    return dict(token=token, filename=filename, dashboard=dash)


def drop_session(token: str) -> dict:
    with _lock:
        session = _sessions.pop(token, None)
    if session:
        Path(session["path"]).unlink(missing_ok=True)
    return dict(ok=True)


def _column_map(schema: dict) -> dict[str, dict]:
    out = {}
    for table in schema["tables"]:
        out[table["name"]] = {c["name"]: c for c in table["columns"]}
    return out


def _default_table(schema: dict) -> str:
    if not schema["tables"]:
        raise ValueError("No tables available.")
    return schema["tables"][0]["name"]


def offline_plan(question: str, schema: dict) -> dict:
    q = question.lower().strip(" ?.")
    q = re.sub(r"(?<=\d),(?=\d{3}\b)", "", q)
    plan = DEFAULT.copy()
    plan["table"] = _default_table(schema)
    columns = _column_map(schema)[plan["table"]]
    col_names = sorted(columns, key=len, reverse=True)

    def take(pattern: str):
        nonlocal q
        m = re.search(r"\b(?:" + pattern + r")\b", q, flags=re.I)
        if m:
            q = q[: m.start()] + " " + q[m.end() :]
        return m

    m = take(r"top\s+(\d+)")
    if m:
        plan["limit"] = int(m.group(1))
        if not 1 <= plan["limit"] <= 100:
            raise ValueError("Choose a top count from 1 to 100.")

    metric_patterns = [
        ("count_distinct", r"count\s+distinct|distinct\s+count|unique|how many unique"),
        ("avg", r"average|avg|mean"),
        ("sum", r"sum|total|revenue|sales|amount"),
        ("min", r"minimum|min\b|lowest|smallest"),
        ("max", r"maximum|max\b|highest|largest"),
        ("count", r"count(?:\s+rows)?|how many|number of rows|row count"),
    ]
    metric_hit = False
    for metric, pattern in metric_patterns:
        if take(pattern):
            plan["metric"] = metric
            metric_hit = True
            break

    # Prefer explicit "by <column>" / "per <column>" for group.
    for name in col_names:
        pat = re.escape(name.lower())
        m = re.search(rf"\b(?:by|per|grouped by|group by)\s+{pat}\b", q)
        if m:
            plan["group"] = name
            q = q[: m.start()] + " " + q[m.end() :]
            break

    # Measure column: numeric preferred after metric words / "of <col>".
    numeric = [n for n, c in columns.items() if c["kind"] == "number"]
    for name in sorted(numeric, key=len, reverse=True):
        pat = re.escape(name.lower())
        m = re.search(rf"\b(?:of|on|for)\s+{pat}\b|\b{pat}\b", q)
        if m and plan["metric"] in ("sum", "avg", "min", "max", "count_distinct"):
            plan["measure"] = name
            q = q[: m.start()] + " " + q[m.end() :]
            break
    if plan["metric"] in ("sum", "avg", "min", "max") and not plan["measure"]:
        if len(numeric) == 1:
            plan["measure"] = numeric[0]
        elif numeric and plan["metric"] == "sum":
            # Heuristic: prefer columns whose names look like measures.
            for hint in ("revenue", "sales", "amount", "value", "price", "qty", "quantity", "total"):
                for name in numeric:
                    if hint in name.lower():
                        plan["measure"] = name
                        break
                if plan["measure"]:
                    break
        if not plan["measure"]:
            raise ValueError("Name a numeric measure column. " + HELP)

    if plan["metric"] == "count_distinct" and not plan["measure"]:
        # Distinct of group column or first text column.
        if plan["group"]:
            plan["measure"] = plan["group"]
            plan["group"] = ""
        else:
            text_cols = [n for n, c in columns.items() if c["kind"] == "text"]
            if text_cols:
                plan["measure"] = text_cols[0]
            else:
                plan["measure"] = next(iter(columns))

    # Equality filter against low-cardinality values.
    for name, col in sorted(columns.items(), key=lambda kv: len(kv[0]), reverse=True):
        for value in col.get("values") or []:
            token = str(value).strip()
            if len(token) < 2:
                continue
            if re.search(r"\b" + re.escape(token.lower()) + r"\b", q):
                plan["filter_col"] = name
                plan["filter_val"] = token
                q = re.sub(r"\b" + re.escape(token.lower()) + r"\b", " ", q, count=1)
                break
        if plan["filter_col"]:
            break

    # Remaining bare column mention can become group if still empty.
    if not plan["group"]:
        for name in col_names:
            if name == plan["measure"] or name == plan["filter_col"]:
                continue
            if re.search(r"\b" + re.escape(name.lower()) + r"\b", q):
                plan["group"] = name
                q = re.sub(r"\b" + re.escape(name.lower()) + r"\b", " ", q, count=1)
                break

    rest = re.sub(
        r"\b(show|me|please|the|by|for|in|from|of|what|were|was|which|are|rank|"
        r"list|total|and|with|how|many|much|did|we|have|rows?|table|data|"
        r"dataset|sum|average|avg|mean|count|top|grouped?)\b",
        " ",
        q,
        flags=re.I,
    )
    rest = re.sub(r"\s+", " ", rest).strip(" .,-")
    if rest or not (metric_hit or plan["limit"] or plan["group"] or plan["measure"]):
        raise ValueError("I could not resolve that against the uploaded schema. " + HELP)
    if plan["limit"] and not plan["group"] and plan["metric"] == "count" and not plan["measure"]:
        raise ValueError("Top-N needs a grouping column. " + HELP)
    return plan


def model_plan(question: str, schema: dict, feedback: str = "") -> dict:
    table = _default_table(schema)
    columns = list(_column_map(schema)[table])
    props = {
        "table": {"type": "string", "enum": [t["name"] for t in schema["tables"]]},
        "metric": {"type": "string", "enum": [*METRICS, "unsupported"]},
        "measure": {"type": "string", "enum": ["", *columns]},
        "group": {"type": "string", "enum": ["", *columns]},
        "filter_col": {"type": "string", "enum": ["", *columns]},
        "filter_val": {"type": "string"},
        "limit": {"type": "integer"},
    }
    format_schema = {
        "type": "object",
        "properties": props,
        "required": list(DEFAULT),
        "additionalProperties": False,
    }
    col_lines = []
    for c in schema["tables"][0]["columns"]:
        samples = ", ".join(c["samples"][:4]) or "—"
        col_lines.append(f"- {c['name']} ({c['kind']}): e.g. {samples}")
    prompt = f"""You plan a SQL aggregate for an uploaded table. Output JSON only.
Defaults: {json.dumps(DEFAULT)}
Table columns:
{chr(10).join(col_lines)}
metric count needs no measure. sum/avg/min/max need a numeric measure column.
count_distinct needs measure. group is optional. filter_col+filter_val is optional equality.
Use unsupported only when the question cannot be answered with these fields.
{feedback}
Question: {json.dumps(question)}"""
    body = dict(
        model=os.environ["OLLAMA_MODEL"],
        prompt=prompt,
        format=format_schema,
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
        with urllib.request.urlopen(
            os.getenv("RETAIL_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
            + "/api/generate",
            json.dumps(body).encode(),
            timeout=120,
        ) as r:
            payload = json.load(r)
            plan = json.loads(payload["response"])
            if plan.get("metric") == "unsupported":
                raise ValueError("Unsupported question for this schema. " + HELP)
            return {k: plan.get(k, DEFAULT[k]) for k in DEFAULT}
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as e:
        raise RuntimeError(
            "Local Ollama unavailable. Check ollama list and start Ollama, or run offline."
        ) from e


def compile_sql(plan: dict, schema: dict) -> tuple[str, list]:
    if type(plan) != dict or plan.keys() != DEFAULT.keys():
        raise ValueError("Unsupported plan. " + HELP)
    if any(type(plan[k]) != type(v) for k, v in DEFAULT.items()):
        raise ValueError("Unsupported plan types. " + HELP)
    tables = {t["name"]: t for t in schema["tables"]}
    if plan["table"] not in tables:
        raise ValueError("Unknown table.")
    columns = {c["name"]: c for c in tables[plan["table"]]["columns"]}
    metric = plan["metric"]
    if metric not in METRICS:
        raise ValueError("Unknown metric.")
    measure, group = plan["measure"], plan["group"]
    filter_col, filter_val = plan["filter_col"], plan["filter_val"]
    limit = plan["limit"]
    if not (0 <= limit <= 100):
        raise ValueError("Use at most 100 ranked results.")
    if group and group not in columns:
        raise ValueError("Unknown group column.")
    if filter_col and filter_col not in columns:
        raise ValueError("Unknown filter column.")
    if filter_col and filter_val == "":
        raise ValueError("Filter value required when filter column is set.")
    if not filter_col and filter_val:
        raise ValueError("Filter column required when filter value is set.")

    if metric == "count":
        if measure:
            raise ValueError("count does not use a measure column.")
        agg = "COUNT(*)"
    elif metric == "count_distinct":
        if measure not in columns:
            raise ValueError("count_distinct needs a column.")
        agg = f"COUNT(DISTINCT {_quote(measure)})"
    else:
        if measure not in columns:
            raise ValueError(f"{metric} needs a measure column.")
        if columns[measure]["kind"] != "number":
            raise ValueError(f"{metric} requires a numeric measure.")
        agg = f"{metric.upper()}({_quote(measure)})"

    select = f"{agg} AS value"
    if group:
        select = f"{_quote(group)} AS bucket, " + select
    else:
        select = "'Total' AS bucket, " + select

    sql = f"SELECT {select} FROM {_quote(plan['table'])}"
    args: list[Any] = []
    if filter_col:
        sql += f" WHERE {_quote(filter_col)} = ?"
        # Coerce numeric filters when the column is numeric.
        val: Any = filter_val
        if columns[filter_col]["kind"] == "number":
            try:
                val = float(filter_val) if "." in str(filter_val) else int(filter_val)
            except ValueError:
                pass
        args.append(val)
    if group:
        sql += " GROUP BY 1"
    sql += " ORDER BY 2 DESC, 1"
    if limit:
        sql += " LIMIT ?"
        args.append(limit)
    return sql, args


def propose(question: str, schema: dict) -> tuple[dict, str]:
    q = question.lower()
    if re.search(
        r"\b(join|union|delete|update|insert|drop|alter|attach|pragma|profit|forecast|median|compare|versus|except|excluding|bottom)\b",
        q,
    ):
        raise ValueError("Choose one supported aggregate on a single table. " + HELP)
    expected = None
    try:
        expected = offline_plan(question, schema)
        compile_sql(expected, schema)
    except ValueError:
        if not os.getenv("OLLAMA_MODEL"):
            raise
        expected = None
    if not os.getenv("OLLAMA_MODEL"):
        return expected, "Offline rules"
    feedback = ""
    for attempt in range(2):
        try:
            plan = model_plan(question, schema, feedback)
            compile_sql(plan, schema)
            if expected and plan != expected:
                return expected, "Ollama + rule correction"
            return plan, ("Ollama retry" if attempt else "Ollama")
        except ValueError as e:
            if expected:
                return expected, "Ollama + rule correction"
            feedback = "Previous plan invalid. " + str(e)
    raise ValueError("Please clarify the metric, columns and filters. " + HELP)


def execute(token: str, sql: str, args: list, plan: dict, route: str) -> dict:
    with _lock:
        session = _sessions.get(token)
        if not session:
            raise ValueError("Sandbox session not found or expired. Upload a dataset again.")
        path = session["path"]
        filename = session["filename"]
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        rows = db.execute(sql, args).fetchall()
    finally:
        db.close()
    if not rows:
        raise ValueError("No matching rows. Try broader filters.")
    title_bits = [plan["metric"]]
    if plan["measure"]:
        title_bits.append(plan["measure"])
    if plan["group"]:
        title_bits.append("by " + plan["group"])
    if plan["limit"]:
        title_bits.insert(0, f"Top {plan['limit']}")
    title = " ".join(title_bits)
    note = f"{filename} · table {plan['table']}"
    if plan["filter_col"]:
        note += f" · {plan['filter_col']} = {plan['filter_val']}"
    note += " · Sandbox SELECT only (read-only)."
    return dict(
        title=title,
        note=note,
        label=plan["metric"],
        rows=[[str(k), v] for k, v in rows],
        sql=[sql, "Parameters " + json.dumps(args)],
        plan=plan,
        mode=route + " / sandbox",
        filename=filename,
    )


def ask(token: str, question: str) -> dict:
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 400:
        raise ValueError("Enter a question up to 400 characters.")
    with _lock:
        _purge_expired()
        session = _sessions.get(token)
        if not session:
            raise ValueError("Sandbox session not found or expired. Upload a dataset again.")
        schema = session["schema"]
    plan, route = propose(question.strip(), schema)
    sql, args = compile_sql(plan, schema)
    return execute(token, sql, args, plan, route)
