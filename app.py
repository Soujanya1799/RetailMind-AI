import telemetry as monitor
import sqlite3, json, os, re, webbrowser, urllib.request
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.chdir(Path(__file__).resolve().parent)
examples = {
    "drivers": "What drove the change in sales from October to November 2011?",
    "month": "Show monthly gross sales",
    "country": "Rank countries by sales",
    "product": "Which stock codes generated the most sales?",
    "cancel": "Where was the cancelled value highest?",
    "quality": "Check data quality and missing values",
}
from analyst import ask
from team import investigate, MONTHS
import sandbox
import connections
import rag
import memory


def analyse(q):
    from insights import prediction

    answer = prediction(q)
    if answer:
        return answer
    if q.strip().lower().rstrip("?.") in (
        "run eda",
        "eda",
        "explore data",
        "exploratory data analysis",
        "run exploratory data analysis",
    ):
        from eda import explore

        return explore()
    if (
        re.search(r"\b(compare|drove|versus|vs|investigate|why)\b", q.lower())
        or sum(m in q.lower().split() for m in MONTHS) >= 2
    ):
        return investigate(q)
    key = next((k for k, v in examples.items() if v == q), None)
    if not key:
        return ask(q)
    trace = []

    def run(sql):
        trace.append(sql)
        return db.execute(sql).fetchall()

    db = sqlite3.connect("file:retail.db?mode=ro", uri=True, factory=monitor.Connection)
    sale = "Quantity>0 AND UnitPrice>0 AND InvoiceNo NOT LIKE 'C%'"
    note = "Gross sales in GBP • positive quantity and price, excluding C invoices. All recorded lines retained."
    label = "GBP"
    try:
        if key == "quality":
            vals = run(
                "SELECT count(*),sum(CustomerID IS NULL),sum(Description IS NULL),sum(UnitPrice<=0),sum(Quantity<0) FROM lines"
            )[0]
            rows = list(
                zip(
                    [
                        "Total lines",
                        "Missing customer ID",
                        "Missing description",
                        "Nonpositive price",
                        "Negative quantity",
                    ],
                    vals,
                )
            )
            title = "Workbook audit"
            note = "Counts overlap. Missing customer IDs are retained in sales totals."
            label = "Lines"
        else:
            group = dict(
                month="substr(InvoiceDate,1,7)",
                country="Country",
                product="StockCode",
                cancel="Country",
            )[key]
            order = "1" if key == "month" else "2 DESC,1"
            if key == "cancel":
                sale = "InvoiceNo LIKE 'C%' AND Quantity<0 AND UnitPrice>0"
                note = "Absolute GBP value of negative lines on C invoices with positive prices. All dates."
            rows = run(
                f"SELECT {group},sum(abs(pence)) FROM lines WHERE {sale} GROUP BY 1 ORDER BY {order}"
            )
            title = examples[key].rstrip("?")
            if key == "month":
                note += " December 2011 ends on the 9th and is incomplete."
            if key == "product":
                note += " Includes non-merchandise codes such as postage."
        return dict(
            title=title,
            scope=examples[key],
            note=note,
            label=label,
            rows=[[k, v if label == "Lines" else v / 100] for k, v in rows],
            sql=trace,
        )
    finally:
        db.close()


from threading import Lock

query_lock = Lock()
DEFAULT_MODEL = os.getenv("OLLAMA_MODEL", "")

from dashboard import overview, markets, MODELS


class Handler(BaseHTTPRequestHandler):
    def send(self, data, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/health":
            try:
                with monitor.closing(sqlite3.connect("file:retail.db?mode=ro", uri=True)) as db:
                    ready = (
                        db.execute("SELECT 1 FROM lines LIMIT 1").fetchone()
                        and Path("snapshot.json").is_file()
                        and Path("web/index.html").is_file()
                    )
            except sqlite3.Error:
                ready = False
            if not ready:
                return self.send_error(503, "Application data unavailable")
            return self.send(b'{"status":"ok"}', "application/json")
        if path == "/metrics":
            return self.send(json.dumps(monitor.dashboard()).encode(), "application/json")
        if path == "/config":
            return self.send(
                json.dumps(dict(markets=markets(), model=DEFAULT_MODEL)).encode(),
                "application/json",
            )
        if path == "/sandbox":
            from urllib.parse import parse_qs, urlsplit

            qs = parse_qs(urlsplit(self.path).query)
            try:
                result = sandbox.get_session(qs.get("token", [""])[0])
            except Exception as e:
                return self.send(json.dumps({"error": str(e)}).encode(), "application/json")
            return self.send(json.dumps(result).encode(), "application/json")
        if path == "/connections/list":
            try:
                result = connections.list_connections()
            except Exception as e:
                return self.send(json.dumps({"error": str(e)}).encode(), "application/json")
            return self.send(json.dumps(result).encode(), "application/json")
        if path == "/docs/list":
            try:
                result = rag.list_documents()
            except Exception as e:
                return self.send(json.dumps({"error": str(e)}).encode(), "application/json")
            return self.send(json.dumps(result).encode(), "application/json")
        if path == "/memory/list":
            try:
                result = memory.list_memories()
            except Exception as e:
                return self.send(json.dumps({"error": str(e)}).encode(), "application/json")
            return self.send(json.dumps(result).encode(), "application/json")
        if path.startswith("/connections/") and path != "/connections.js":
            from urllib.parse import unquote, urlsplit

            parts = [p for p in urlsplit(self.path).path.split("/") if p]
            # /connections/{id}/schema or /connections/{id}/test
            try:
                if len(parts) == 3 and parts[2] == "schema":
                    result = connections.inspect_schema(unquote(parts[1]))
                elif len(parts) == 3 and parts[2] == "test":
                    result = connections.test_connection(unquote(parts[1]))
                else:
                    return self.send_error(404)
            except Exception as e:
                return self.send(json.dumps({"error": str(e)}).encode(), "application/json")
            return self.send(json.dumps(result).encode(), "application/json")
        files = {
            "/monitor": "monitor.html",
            "/monitor.js": "monitor.js",
            "/reports": "report.html",
            "/report.js": "report.js",
            "/threads.js": "threads.js",
            "/predictions": "predictions.html",
            "/predict.js": "predict.js",
            "/dataset": "dataset.html",
            "/dataset.js": "dataset.js",
            "/connections": "connections.html",
            "/connections.js": "connections.js",
            "/docs": "docs.html",
            "/docs.js": "docs.js",
            "/memory": "memory.html",
            "/memory.js": "memory.js",
            "/snapshot.json": "snapshot.json",
            "/": "index.html",
            "/research": "research.html",
            "/style.css": "style.css",
            "/main.js": "main.js",
            "/plot.js": "plot.js",
            "/excel.js": "excel.js",
            "/csv.js": "csv.js",
        }
        if path not in files:
            return self.send_error(404)
        self.send(
            (Path(".") if path == "/snapshot.json" else Path("web"))
            .joinpath(files[path])
            .read_bytes(),
            {".json": "application/json", ".css": "text/css", ".js": "application/javascript"}.get(
                Path(path).suffix, "text/html"
            ),
        )

    def do_POST(self):
        with monitor.request(self.path):
            self._process()

    def _process(self):
        if self.headers.get("Content-Type") != "application/json":
            monitor.note(status="rejected", error="ContentType")
            return self.send_error(400)
        if self.path == "/report":
            try:
                import report_api

                length = int(self.headers["Content-Length"])
                if not 0 < length <= 2000000:
                    raise ValueError("Please select a shorter conversation.")
                return report_api.handle(self, json.loads(self.rfile.read(length)), query_lock)
            except Exception as e:
                monitor.fail(e)
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(dict(error=str(e))).encode())
                return
        try:
            if self.path in (
                "/sandbox/load",
                "/sandbox/ask",
                "/sandbox/drop",
                "/sandbox/dashboard",
            ):
                length = int(self.headers["Content-Length"])
                # Uploads may be larger (base64 of up to 10 MB).
                limit = sandbox.MAX_BYTES * 2 + 65536 if self.path == "/sandbox/load" else 12288
                if not 0 < length <= limit:
                    raise ValueError("Request body too large.")
                payload = json.loads(self.rfile.read(length))
                with query_lock:
                    if self.path == "/sandbox/load":
                        if payload.get("path"):
                            # Trusted local path for tests / CLI only.
                            result = sandbox.load_path(payload["path"])
                        elif payload.get("content_b64") is not None:
                            result = sandbox.load_b64(
                                payload.get("filename") or "upload.csv",
                                payload["content_b64"],
                            )
                        elif payload.get("csv_text") is not None:
                            result = sandbox.load_bytes(
                                payload.get("filename") or "upload.csv",
                                str(payload["csv_text"]).encode("utf-8"),
                            )
                        else:
                            raise ValueError("Provide content_b64, csv_text or path.")
                    elif self.path == "/sandbox/ask":
                        model = payload.get("model", "")
                        if model not in MODELS:
                            raise ValueError("Unsupported model")
                        old = os.environ.get("OLLAMA_MODEL")
                        try:
                            os.environ["OLLAMA_MODEL"] = model
                            result = sandbox.ask(payload["token"], payload["q"])
                            result = memory.enrich_result(
                                payload["q"], result, source="sandbox"
                            )
                        finally:
                            if old is None:
                                os.environ.pop("OLLAMA_MODEL", None)
                            else:
                                os.environ["OLLAMA_MODEL"] = old
                    elif self.path == "/sandbox/dashboard":
                        result = sandbox.dashboard_for(
                            payload.get("token", ""),
                            payload.get("table"),
                        )
                    else:
                        result = sandbox.drop_session(payload.get("token", ""))
                return self.send(json.dumps(result).encode(), "application/json")
            if self.path in (
                "/connections/add",
                "/connections/remove",
                "/connections/ask",
                "/connections/password",
            ):
                length = int(self.headers["Content-Length"])
                if not 0 < length <= 12288:
                    raise ValueError("Request body too large.")
                payload = json.loads(self.rfile.read(length))
                with query_lock:
                    if self.path == "/connections/add":
                        result = connections.add_connection(
                            payload, persist=bool(payload.get("persist"))
                        )
                    elif self.path == "/connections/remove":
                        result = connections.remove_connection(
                            payload.get("id", ""), persist=bool(payload.get("persist"))
                        )
                    elif self.path == "/connections/password":
                        result = connections.set_session_password(
                            payload.get("id", ""), payload.get("password", "")
                        )
                    else:
                        model = payload.get("model", "")
                        if model not in MODELS:
                            raise ValueError("Unsupported model")
                        old = os.environ.get("OLLAMA_MODEL")
                        try:
                            os.environ["OLLAMA_MODEL"] = model
                            result = connections.ask(payload["id"], payload["q"])
                            result = memory.enrich_result(
                                payload["q"], result, source="connections"
                            )
                        finally:
                            if old is None:
                                os.environ.pop("OLLAMA_MODEL", None)
                            else:
                                os.environ["OLLAMA_MODEL"] = old
                return self.send(json.dumps(result).encode(), "application/json")
            if self.path in (
                "/memory/clear",
                "/memory/drop",
                "/memory/search",
                "/memory/remember",
            ):
                length = int(self.headers["Content-Length"])
                if not 0 < length <= 12288:
                    raise ValueError("Request body too large.")
                payload = json.loads(self.rfile.read(length))
                with query_lock:
                    if self.path == "/memory/clear" or (
                        self.path == "/memory/drop" and payload.get("all")
                    ):
                        result = memory.clear_all()
                    elif self.path == "/memory/drop":
                        result = memory.drop_memory(payload.get("id", ""))
                    elif self.path == "/memory/search":
                        result = memory.retrieve(
                            payload.get("q", ""), top_k=payload.get("top_k")
                        )
                    else:
                        result = memory.remember(
                            payload.get("q") or payload.get("question", ""),
                            payload.get("insight", ""),
                            source=payload.get("source", "manual"),
                            title=payload.get("title", ""),
                            scope=payload.get("scope", ""),
                            preview=payload.get("preview", ""),
                        )
                return self.send(json.dumps(result).encode(), "application/json")
            if self.path in ("/docs/ingest", "/docs/ask", "/docs/drop"):
                length = int(self.headers["Content-Length"])
                limit = rag.MAX_BYTES * 2 + 65536 if self.path == "/docs/ingest" else 12288
                if not 0 < length <= limit:
                    raise ValueError("Request body too large.")
                payload = json.loads(self.rfile.read(length))
                with query_lock:
                    if self.path == "/docs/ingest":
                        if payload.get("path"):
                            result = rag.ingest_path(payload["path"])
                        elif payload.get("content_b64") is not None:
                            result = rag.ingest_b64(
                                payload.get("filename") or "upload.txt",
                                payload["content_b64"],
                            )
                        elif payload.get("text") is not None:
                            result = rag.ingest_text(
                                payload.get("filename") or "notes.md",
                                str(payload["text"]),
                            )
                        else:
                            raise ValueError("Provide content_b64, text or path.")
                    elif self.path == "/docs/drop":
                        if payload.get("all"):
                            result = rag.reset_store()
                        else:
                            result = rag.drop_document(payload.get("id", ""))
                    else:
                        model = payload.get("model", "")
                        if model not in MODELS:
                            raise ValueError("Unsupported model")
                        old = os.environ.get("OLLAMA_MODEL")
                        try:
                            os.environ["OLLAMA_MODEL"] = model
                            result = rag.ask(payload["q"], top_k=payload.get("top_k"))
                        finally:
                            if old is None:
                                os.environ.pop("OLLAMA_MODEL", None)
                            else:
                                os.environ["OLLAMA_MODEL"] = old
                return self.send(json.dumps(result).encode(), "application/json")
            payload = json.loads(self.rfile.read(min(int(self.headers["Content-Length"]), 12288)))
            if self.path == "/overview":
                result = overview(payload["start"], payload["end"], payload["country"])
            else:
                q = payload if isinstance(payload, str) else payload["q"]
                if not isinstance(q, str) or not 1 <= len(q.strip()) <= 400:
                    raise ValueError("Enter a question up to 400 characters.")
                with query_lock:
                    if isinstance(payload, str):
                        result = analyse(q)
                    else:
                        model = payload["model"]
                        if model not in MODELS:
                            raise ValueError("Unsupported model")
                        old = os.environ.get("OLLAMA_MODEL")
                        try:
                            os.environ["OLLAMA_MODEL"] = model
                            from conversation import respond

                            try:
                                result = (
                                    respond(q, payload.get("memory", {}), analyse)
                                    if self.path == "/chat"
                                    else analyse(q)
                                )
                            except Exception as ask_exc:
                                # Still attach recalled memories on planner failures.
                                result = {"error": str(ask_exc)}
                            if self.path in ("/chat", "/ask"):
                                result = memory.enrich_result(
                                    q,
                                    result,
                                    source="uci_chat" if self.path == "/chat" else "uci_ask",
                                )
                        finally:
                            if old is None:
                                os.environ.pop("OLLAMA_MODEL", None)
                            else:
                                os.environ["OLLAMA_MODEL"] = old
            if isinstance(result, dict) and result.get("error"):
                monitor.fail(Exception(result["error"]))
            else:
                monitor.check_result(result)
        except Exception as e:
            monitor.fail(e)
            result = {"error": str(e)}
        self.send(json.dumps(result).encode(), "application/json")


if __name__ == "__main__":
    host = os.getenv("RETAIL_BIND", "127.0.0.1")
    port = int(os.getenv("RETAIL_PORT", "8765"))
    with ThreadingHTTPServer((host, port), Handler) as server:
        url = f"http://127.0.0.1:{port}"
        print(f"RetailMind on {host}:{port} - Ctrl+C to stop", flush=True)
        if os.getenv("RETAIL_BROWSER", "1") == "1":
            webbrowser.open(url)
        server.serve_forever()
