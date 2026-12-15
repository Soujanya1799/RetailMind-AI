# Version 2 · Item 2 — Multiple database connections

## Goal

Register several databases (SQLite files and Microsoft SQL Server), inspect schema, and run the same structured Text-to-SQL path used by Dataset SQL — without putting passwords in git and without changing the UCI Overview or `/dataset` upload sandbox.

## Security model

| Piece | Where it lives |
| --- | --- |
| Connection metadata (host, db name, SQLite path, `password_env`) | `connections.local.json` (gitignored) or in-memory via the UI |
| Passwords | `.env` / process environment, or a session password held in memory only |
| Example template | `connections.example.json` (safe to commit; no secrets) |

Copy the example and adjust:

```bash
cp connections.example.json connections.local.json
cp .env.example .env   # if you do not already have .env
```

Set secrets only in `.env`:

```bash
RETAIL_CONNECTIONS_FILE=connections.local.json
RETAIL_CONN_MSSQL_LOCAL_PASSWORD=your-strong-password
```

`.env` and `connections.local.json` are gitignored. The UI **Add connection** form can save metadata with **Save metadata to connections.local.json**; the password field is never written to that file.

## Drivers

| Driver | Package | Notes |
| --- | --- | --- |
| `sqlite` | stdlib | Path is project-relative or absolute. Opened read-only (`mode=ro` + `query_only`) when `readonly` is true. |
| `mssql` + `pymssql` | `db-requirements.txt` | Default. `pip install -r db-requirements.txt` |
| `mssql` + `pyodbc` | optional in `db-requirements.txt` | Needs a system [ODBC Driver for SQL Server](https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server). |

Built-in connection `uci` always points at the restored `retail.db` ledger.

## UI and API

Open http://127.0.0.1:8765/connections

1. Select **UCI Online Retail** or add a SQLite / MSSQL connection.
2. Inspect tables, column kinds and samples.
3. Ask with **Offline rules** (or local Qwen). Example on UCI: `Top 5 Country by sum of Quantity`.
4. Expand **Inspect SQL** for the compiled parameterised `SELECT`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/connections/list` | Registry (no secrets) |
| GET | `/connections/{id}/schema` | Schema inspect |
| GET | `/connections/{id}/test` | Connectivity probe |
| POST | `/connections/add` | Register (optional `persist`, optional session `password`) |
| POST | `/connections/remove` | Drop non-builtin |
| POST | `/connections/password` | Set in-memory MSSQL password |
| POST | `/connections/ask` | Plan → validate → parameterised SQL |

Dataset SQL (`/dataset`, `/sandbox/*`) is unchanged. Overview still uses `retail.db` only.

## Optional MSSQL with Docker

```bash
# From the repo root — loopback only
export MSSQL_SA_PASSWORD='RetailMind_Demo_1'
docker compose -f compose.mssql.yaml up -d
```

After the container is healthy, create a demo database/table (any SQL client), for example:

```sql
CREATE DATABASE RetailDemo;
GO
USE RetailDemo;
CREATE TABLE Sales (Region nvarchar(40), Revenue int);
INSERT INTO Sales VALUES (N'East', 10), (N'West', 4), (N'East', 20);
```

Then in `.env`:

```bash
RETAIL_CONN_MSSQL_LOCAL_PASSWORD=RetailMind_Demo_1
```

And ensure `connections.local.json` has the `mssql_local` entry from the example (or add it in the UI).

Live MSSQL is **optional**. Unit tests mock the driver so CI does not need Docker.

## Text-to-SQL behaviour

Reuses `sandbox.propose` / offline rules. Compiles dialect-aware SQL:

- SQLite: `"Ident"` + `LIMIT ?`
- MSSQL: `[Ident]` + `SELECT TOP (n)` (limit bounds-checked 1–100)

Same aggregate metrics as Dataset SQL (`count`, `sum`, `avg`, `min`, `max`, `count_distinct`), single-table, equality filter, no joins/DDL/DML. Prefer naming columns from the schema panel.

## Tests

```bash
OLLAMA_MODEL= python -m unittest tests.test_connections -v
```

## Out of scope

V2 items 3–9, write SQL on connections, multi-table joins, and changing UCI chat/investigations to a non-SQLite primary store.
