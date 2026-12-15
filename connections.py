"""V2 item 2 — multiple database connections (SQLite + MSSQL).

Connection metadata lives in a local JSON file (default connections.local.json).
Passwords are never written to that file: they come from environment variables
named by each connection's password_env field, or from an in-memory session
override set via the API (not persisted).

Text-to-SQL reuses sandbox plan → validate → parameterised SELECT. Identifiers
always come from the inspected schema whitelist.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from typing import Any

import sandbox

ROOT = Path(__file__).resolve().parent
DEFAULT_FILE = "connections.local.json"
EXAMPLE_FILE = "connections.example.json"
MAX_TABLES = 40
MAX_COLS = sandbox.MAX_COLS
SAMPLE_LIMIT = sandbox.SAMPLE_LIMIT
DISTINCT_CAP = sandbox.DISTINCT_CAP
IDENT = sandbox.IDENT

_lock = threading.Lock()
_memory_secrets: dict[str, str] = {}
_runtime: dict[str, dict[str, Any]] = {}  # unsaved / UI-added connections


def _load_dotenv() -> None:
    """Load .env into os.environ without overwriting existing values."""
    path = ROOT / ".env"
    if not path.is_file():
        return
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()


def connections_path() -> Path:
    name = os.getenv("RETAIL_CONNECTIONS_FILE", DEFAULT_FILE).strip() or DEFAULT_FILE
    path = Path(name)
    if not path.is_absolute():
        path = ROOT / path
    return path.resolve()


def _safe_id(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", value):
        raise ValueError("Connection id: start with a letter; use letters, digits, _ or -.")
    return value


def _safe_ident(name: str, label: str = "identifier") -> str:
    return sandbox._safe_ident(name, label)


def _quote(name: str, dialect: str) -> str:
    safe = _safe_ident(name).replace('"', "").replace("]", "")
    if dialect == "mssql":
        return "[" + safe + "]"
    return '"' + safe + '"'


def _builtin_uci() -> dict[str, Any]:
    return dict(
        id="uci",
        name="UCI Online Retail (SQLite)",
        driver="sqlite",
        path="retail.db",
        readonly=True,
        builtin=True,
        description="Bundled analytics ledger used by Overview and investigations.",
    )


def _read_file_entries() -> list[dict[str, Any]]:
    path = connections_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise ValueError(f"Could not read connections file: {e}") from e
    entries = data.get("connections") if isinstance(data, dict) else data
    if entries is None:
        return []
    if not isinstance(entries, list):
        raise ValueError("connections file must contain a list or {\"connections\": [...]}.")
    out = []
    for item in entries:
        if not isinstance(item, dict):
            raise ValueError("Each connection must be an object.")
        out.append(_normalise_entry(item, persistable=True))
    return out


def _normalise_entry(raw: dict[str, Any], persistable: bool = False) -> dict[str, Any]:
    cid = _safe_id(str(raw.get("id") or "").strip())
    name = str(raw.get("name") or cid).strip()[:120] or cid
    driver = str(raw.get("driver") or "").strip().lower()
    if driver not in ("sqlite", "mssql"):
        raise ValueError("driver must be sqlite or mssql.")
    entry: dict[str, Any] = dict(
        id=cid,
        name=name,
        driver=driver,
        readonly=bool(raw.get("readonly", True)),
        builtin=bool(raw.get("builtin", False)),
        description=str(raw.get("description") or "")[:240],
    )
    if driver == "sqlite":
        path = str(raw.get("path") or "").strip()
        if not path:
            raise ValueError("SQLite connections need a path.")
        entry["path"] = path
    else:
        entry["host"] = str(raw.get("host") or "127.0.0.1").strip() or "127.0.0.1"
        try:
            entry["port"] = int(raw.get("port") or 1433)
        except (TypeError, ValueError) as e:
            raise ValueError("MSSQL port must be an integer.") from e
        if not 1 <= entry["port"] <= 65535:
            raise ValueError("MSSQL port out of range.")
        entry["database"] = str(raw.get("database") or "").strip()
        if not entry["database"]:
            raise ValueError("MSSQL connections need a database name.")
        entry["user"] = str(raw.get("user") or "").strip()
        if not entry["user"]:
            raise ValueError("MSSQL connections need a user.")
        password_env = str(raw.get("password_env") or f"RETAIL_CONN_{cid.upper()}_PASSWORD").strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", password_env):
            raise ValueError("password_env must be a valid environment variable name.")
        entry["password_env"] = password_env
        lib = str(raw.get("driver_lib") or "pymssql").strip().lower()
        if lib not in ("pymssql", "pyodbc"):
            raise ValueError("driver_lib must be pymssql or pyodbc.")
        entry["driver_lib"] = lib
        entry["odbc_driver"] = str(
            raw.get("odbc_driver") or "ODBC Driver 18 for SQL Server"
        ).strip()
        # Never keep plaintext password on a persistable entry.
        if not persistable and raw.get("password"):
            _memory_secrets[cid] = str(raw["password"])
    return entry


def _all_entries() -> list[dict[str, Any]]:
    with _lock:
        merged: dict[str, dict[str, Any]] = {_builtin_uci()["id"]: _builtin_uci()}
        for item in _read_file_entries():
            if item["id"] == "uci":
                continue
            merged[item["id"]] = item
        for item in _runtime.values():
            merged[item["id"]] = item
        return list(merged.values())


def list_connections() -> dict[str, Any]:
    rows = []
    for entry in _all_entries():
        rows.append(_public(entry))
    return dict(
        connections=rows,
        file=str(connections_path().relative_to(ROOT))
        if connections_path().is_relative_to(ROOT)
        else str(connections_path()),
        file_exists=connections_path().is_file(),
        example=EXAMPLE_FILE,
        drivers=["sqlite", "mssql"],
        mssql_libs=["pymssql", "pyodbc"],
    )


def _public(entry: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in entry.items() if k != "password"}
    if entry["driver"] == "mssql":
        out["password_configured"] = bool(_resolve_password(entry))
        out["password_env"] = entry.get("password_env")
    return out


def get_connection(connection_id: str) -> dict[str, Any]:
    cid = _safe_id(connection_id)
    for entry in _all_entries():
        if entry["id"] == cid:
            return entry
    raise ValueError(f"Unknown connection '{cid}'.")


def _resolve_password(entry: dict[str, Any]) -> str:
    cid = entry["id"]
    if cid in _memory_secrets and _memory_secrets[cid]:
        return _memory_secrets[cid]
    env_name = entry.get("password_env") or ""
    if env_name:
        return os.environ.get(env_name, "")
    return ""


def _sqlite_path(entry: dict[str, Any]) -> Path:
    raw = Path(entry["path"])
    path = raw if raw.is_absolute() else (ROOT / raw)
    path = path.resolve()
    if not path.is_file():
        raise ValueError(f"SQLite file not found: {entry['path']}")
    # Allow project-relative paths and absolute paths the operator configured.
    return path


def _connect_sqlite(entry: dict[str, Any]):
    path = _sqlite_path(entry)
    uri = path.as_uri() + ("?mode=ro" if entry.get("readonly", True) else "")
    db = sqlite3.connect(uri, uri=True)
    if entry.get("readonly", True):
        db.execute("PRAGMA query_only=ON")
    return db


def _connect_mssql(entry: dict[str, Any]):
    password = _resolve_password(entry)
    if not password:
        raise ValueError(
            f"MSSQL password missing. Set environment variable "
            f"{entry.get('password_env')} (see .env.example) or pass a session password."
        )
    lib = entry.get("driver_lib") or "pymssql"
    host, port = entry["host"], entry["port"]
    database, user = entry["database"], entry["user"]
    if lib == "pymssql":
        try:
            import pymssql  # type: ignore
        except ImportError as e:
            raise RuntimeError(
                "pymssql is not installed. pip install -r db-requirements.txt"
            ) from e
        return pymssql.connect(
            server=host,
            port=port,
            user=user,
            password=password,
            database=database,
            login_timeout=8,
            timeout=30,
        )
    try:
        import pyodbc  # type: ignore
    except ImportError as e:
        raise RuntimeError(
            "pyodbc is not installed. pip install -r db-requirements.txt "
            "and install an ODBC Driver for SQL Server."
        ) from e
    odbc = entry.get("odbc_driver") or "ODBC Driver 18 for SQL Server"
    # Encrypt optional for local docker; TrustServerCertificate for self-signed demos.
    conn_str = (
        f"DRIVER={{{odbc}}};SERVER={host},{port};DATABASE={database};"
        f"UID={user};PWD={password};Encrypt=yes;TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str, timeout=8)


def connect(entry: dict[str, Any]):
    if entry["driver"] == "sqlite":
        return _connect_sqlite(entry)
    if entry["driver"] == "mssql":
        return _connect_mssql(entry)
    raise ValueError("Unsupported driver.")


def test_connection(connection_id: str) -> dict[str, Any]:
    entry = get_connection(connection_id)
    db = connect(entry)
    try:
        cur = db.cursor()
        if entry["driver"] == "sqlite":
            cur.execute("SELECT 1")
        else:
            cur.execute("SELECT 1 AS ok")
        cur.fetchone()
        return dict(ok=True, id=entry["id"], driver=entry["driver"])
    finally:
        db.close()


def _kind(sql_type: str, samples: list) -> str:
    return sandbox._kind(sql_type, samples)


def _inspect_sqlite(db: sqlite3.Connection) -> dict[str, Any]:
    tables = [
        r[0]
        for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY 1"
        )
    ]
    if not tables:
        raise ValueError("Database has no user tables.")
    if len(tables) > MAX_TABLES:
        tables = tables[:MAX_TABLES]
    out = []
    for name in tables:
        _safe_ident(name, "table name")
        cols_meta = list(db.execute(f"PRAGMA table_info({_quote(name, 'sqlite')})"))
        if len(cols_meta) > MAX_COLS:
            raise ValueError(f"Table {name} has more than {MAX_COLS} columns.")
        row_count = db.execute(f"SELECT COUNT(*) FROM {_quote(name, 'sqlite')}").fetchone()[0]
        sample_rows = db.execute(
            f"SELECT * FROM {_quote(name, 'sqlite')} LIMIT {SAMPLE_LIMIT}"
        ).fetchall()
        columns = []
        for cid, cname, ctype, *_ in cols_meta:
            _safe_ident(cname, "column name")
            idx = cid  # pragma cid is 0-based ordinal
            samples = []
            for row in sample_rows:
                if idx < len(row) and row[idx] is not None and row[idx] != "":
                    samples.append(str(row[idx])[:80])
                if len(samples) >= SAMPLE_LIMIT:
                    break
            values: list[str] = []
            try:
                distinct = db.execute(
                    f"SELECT DISTINCT {_quote(cname, 'sqlite')} FROM {_quote(name, 'sqlite')} "
                    f"WHERE {_quote(cname, 'sqlite')} IS NOT NULL LIMIT {DISTINCT_CAP + 1}"
                ).fetchall()
                if len(distinct) <= DISTINCT_CAP:
                    values = [str(r[0])[:80] for r in distinct if r[0] is not None and str(r[0]).strip()]
            except sqlite3.Error:
                values = []
            columns.append(
                dict(
                    name=cname,
                    sql_type=ctype or "",
                    kind=_kind(ctype or "", samples),
                    samples=samples[:SAMPLE_LIMIT],
                    values=values,
                )
            )
        out.append(dict(name=name, row_count=int(row_count), columns=columns))
    return dict(tables=out)


def _fetch_all(cur) -> list:
    return list(cur.fetchall())


def _inspect_mssql(db) -> dict[str, Any]:
    cur = db.cursor()
    cur.execute(
        """
        SELECT TABLE_SCHEMA, TABLE_NAME
        FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_TYPE = 'BASE TABLE'
        ORDER BY TABLE_SCHEMA, TABLE_NAME
        """
    )
    raw_tables = _fetch_all(cur)
    if not raw_tables:
        raise ValueError("Database has no user tables.")
    if len(raw_tables) > MAX_TABLES:
        raw_tables = raw_tables[:MAX_TABLES]
    out = []
    for schema_name, table_name in raw_tables:
        _safe_ident(schema_name, "schema name")
        _safe_ident(table_name, "table name")
        # Present as schema_table for sandbox single-identifier plans.
        alias = table_name if schema_name.lower() == "dbo" else f"{schema_name}_{table_name}"
        alias = _safe_ident(alias, "table name")
        col_sql = (
            "SELECT COLUMN_NAME, DATA_TYPE FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA = {p} AND TABLE_NAME = {p} ORDER BY ORDINAL_POSITION"
        ).format(p="%s" if _param_style(db) == "%s" else "?")
        cur.execute(col_sql, (schema_name, table_name))
        cols_meta = _fetch_all(cur)
        if len(cols_meta) > MAX_COLS:
            raise ValueError(f"Table {alias} has more than {MAX_COLS} columns.")
        full = f"{_quote(schema_name, 'mssql')}.{_quote(table_name, 'mssql')}"
        cur.execute(f"SELECT COUNT(*) FROM {full}")
        row_count = _fetch_all(cur)[0][0]
        cur.execute(f"SELECT TOP ({SAMPLE_LIMIT}) * FROM {full}")
        sample_rows = _fetch_all(cur)
        columns = []
        for idx, (cname, ctype) in enumerate(cols_meta):
            _safe_ident(cname, "column name")
            samples = []
            for row in sample_rows:
                if idx < len(row) and row[idx] is not None and row[idx] != "":
                    samples.append(str(row[idx])[:80])
                if len(samples) >= SAMPLE_LIMIT:
                    break
            values: list[str] = []
            try:
                qcol = _quote(cname, "mssql")
                cur.execute(
                    f"SELECT DISTINCT TOP ({DISTINCT_CAP + 1}) {qcol} FROM {full} WHERE {qcol} IS NOT NULL"
                )
                distinct = _fetch_all(cur)
                if len(distinct) <= DISTINCT_CAP:
                    values = [str(r[0])[:80] for r in distinct if r[0] is not None and str(r[0]).strip()]
            except Exception:
                values = []
            columns.append(
                dict(
                    name=cname,
                    sql_type=ctype or "",
                    kind=_kind(ctype or "", samples),
                    samples=samples[:SAMPLE_LIMIT],
                    values=values,
                    physical=dict(schema=schema_name, table=table_name),
                )
            )
        out.append(
            dict(
                name=alias,
                row_count=int(row_count),
                columns=columns,
                physical=dict(schema=schema_name, table=table_name),
            )
        )
    return dict(tables=out)


def _param_style(db) -> str:
    # pymssql uses %s; sqlite/pyodbc use ?
    mod = type(db).__module__
    if "pymssql" in mod:
        return "%s"
    return "?"


def inspect_schema(connection_id: str) -> dict[str, Any]:
    entry = get_connection(connection_id)
    db = connect(entry)
    try:
        if entry["driver"] == "sqlite":
            schema = _inspect_sqlite(db)
        else:
            schema = _inspect_mssql(db)
    finally:
        db.close()
    return dict(
        id=entry["id"],
        name=entry["name"],
        driver=entry["driver"],
        schema=schema,
        readonly=bool(entry.get("readonly", True)),
    )


def compile_sql(plan: dict, schema: dict, dialect: str) -> tuple[str, list]:
    """Compile a sandbox plan for sqlite or mssql dialects."""
    if type(plan) != dict or plan.keys() != sandbox.DEFAULT.keys():
        raise ValueError("Unsupported plan. " + sandbox.HELP)
    if any(type(plan[k]) != type(v) for k, v in sandbox.DEFAULT.items()):
        raise ValueError("Unsupported plan types. " + sandbox.HELP)
    tables = {t["name"]: t for t in schema["tables"]}
    if plan["table"] not in tables:
        raise ValueError("Unknown table.")
    table_meta = tables[plan["table"]]
    columns = {c["name"]: c for c in table_meta["columns"]}
    metric = plan["metric"]
    if metric not in sandbox.METRICS:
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

    q = lambda n: _quote(n, dialect)
    if metric == "count":
        if measure:
            raise ValueError("count does not use a measure column.")
        agg = "COUNT(*)"
    elif metric == "count_distinct":
        if measure not in columns:
            raise ValueError("count_distinct needs a column.")
        agg = f"COUNT(DISTINCT {q(measure)})"
    else:
        if measure not in columns:
            raise ValueError(f"{metric} needs a measure column.")
        if columns[measure]["kind"] != "number":
            raise ValueError(f"{metric} requires a numeric measure.")
        agg = f"{metric.upper()}({q(measure)})"

    select = f"{agg} AS value"
    if group:
        select = f"{q(group)} AS bucket, " + select
    else:
        select = "'Total' AS bucket, " + select

    # Physical name for MSSQL dbo.Table vs alias.
    if dialect == "mssql" and table_meta.get("physical"):
        phys = table_meta["physical"]
        from_clause = f"{q(phys['schema'])}.{q(phys['table'])}"
    else:
        from_clause = q(plan["table"])

    args: list[Any] = []
    where = ""
    if filter_col:
        where = f" WHERE {q(filter_col)} = ?"
        val: Any = filter_val
        if columns[filter_col]["kind"] == "number":
            try:
                val = float(filter_val) if "." in str(filter_val) else int(filter_val)
            except ValueError:
                pass
        args.append(val)

    if dialect == "mssql" and limit:
        # TOP before select list; still parameterised via substitution after validation.
        sql = f"SELECT TOP ({int(limit)}) {select} FROM {from_clause}{where}"
        if group:
            sql += " GROUP BY 1"
        sql += " ORDER BY 2 DESC, 1"
    else:
        sql = f"SELECT {select} FROM {from_clause}{where}"
        if group:
            sql += " GROUP BY 1"
        sql += " ORDER BY 2 DESC, 1"
        if limit:
            sql += " LIMIT ?"
            args.append(limit)
    return sql, args


def _adapt_params(sql: str, args: list, style: str) -> tuple[str, list]:
    if style == "?":
        return sql, args
    # pymssql: replace ? placeholders with %s
    out = []
    i = 0
    for ch in sql:
        if ch == "?":
            out.append("%s")
            i += 1
        else:
            out.append(ch)
    if i != len(args):
        raise ValueError("Parameter count mismatch.")
    return "".join(out), args


def ask(connection_id: str, question: str) -> dict[str, Any]:
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 400:
        raise ValueError("Enter a question up to 400 characters.")
    entry = get_connection(connection_id)
    info = inspect_schema(connection_id)
    schema = info["schema"]
    plan, route = sandbox.propose(question.strip(), schema)
    dialect = "mssql" if entry["driver"] == "mssql" else "sqlite"
    sql, args = compile_sql(plan, schema, dialect)
    db = connect(entry)
    try:
        style = _param_style(db) if entry["driver"] == "mssql" else "?"
        exec_sql, exec_args = _adapt_params(sql, args, style)
        cur = db.cursor()
        cur.execute(exec_sql, exec_args)
        rows = _fetch_all(cur)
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
    note = f"{entry['name']} · {entry['driver']} · table {plan['table']}"
    if plan["filter_col"]:
        note += f" · {plan['filter_col']} = {plan['filter_val']}"
    note += " · Connection SELECT only (read-only preferred)."
    return dict(
        title=title,
        note=note,
        label=plan["metric"],
        rows=[[str(k), v] for k, v in rows],
        sql=[sql, "Parameters " + json.dumps(args)],
        plan=plan,
        mode=route + " / connection:" + entry["id"],
        connection=_public(entry),
    )


def add_connection(payload: dict[str, Any], persist: bool = False) -> dict[str, Any]:
    """Register a connection. Passwords are kept in memory only; file writes omit them."""
    entry = _normalise_entry(payload, persistable=False)
    if entry["id"] == "uci":
        raise ValueError("Connection id 'uci' is reserved.")
    # Capture password into memory before stripping.
    if entry["driver"] == "mssql" and payload.get("password"):
        with _lock:
            _memory_secrets[entry["id"]] = str(payload["password"])
    with _lock:
        _runtime[entry["id"]] = entry
        if persist:
            _persist_runtime_locked()
    # Smoke-test connectivity when possible.
    try:
        test_connection(entry["id"])
        ok = True
        error = ""
    except Exception as e:
        ok = False
        error = str(e)
    return dict(connection=_public(get_connection(entry["id"])), tested=ok, error=error)


def _persist_runtime_locked() -> None:
    """Write file + runtime non-builtin entries to the connections file (no passwords)."""
    path = connections_path()
    # Merge file entries with runtime, runtime wins.
    merged: dict[str, dict[str, Any]] = {}
    if path.is_file():
        try:
            for item in _read_file_entries():
                merged[item["id"]] = item
        except ValueError:
            pass
    for item in _runtime.values():
        merged[item["id"]] = item
    serialisable = []
    for item in merged.values():
        if item.get("builtin"):
            continue
        row = {k: v for k, v in item.items() if k not in ("password", "builtin")}
        serialisable.append(row)
    path.write_text(json.dumps({"connections": serialisable}, indent=2) + "\n", encoding="utf-8")


def remove_connection(connection_id: str, persist: bool = False) -> dict[str, Any]:
    cid = _safe_id(connection_id)
    if cid == "uci":
        raise ValueError("Cannot remove the built-in UCI connection.")
    with _lock:
        _runtime.pop(cid, None)
        _memory_secrets.pop(cid, None)
        if persist:
            path = connections_path()
            kept = [e for e in _read_file_entries() if e["id"] != cid]
            # Also drop from file if present.
            path.write_text(json.dumps({"connections": kept}, indent=2) + "\n", encoding="utf-8")
            # If only removing runtime and not in file, still ok.
    return dict(ok=True, id=cid)


def set_session_password(connection_id: str, password: str) -> dict[str, Any]:
    """Hold a password in process memory only (never written to disk)."""
    entry = get_connection(connection_id)
    if entry["driver"] != "mssql":
        raise ValueError("Session passwords apply to MSSQL connections only.")
    if not isinstance(password, str) or not password:
        raise ValueError("Password required.")
    with _lock:
        _memory_secrets[entry["id"]] = password
    return dict(ok=True, id=entry["id"], password_configured=True)


def reset_registry_for_tests() -> None:
    """Clear runtime state between unit tests."""
    with _lock:
        _runtime.clear()
        _memory_secrets.clear()
