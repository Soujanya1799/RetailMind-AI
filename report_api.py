from collections import OrderedDict
import time, secrets, json, threading
import reports

cache = OrderedDict()
lock = threading.Lock()


def handle(handler, payload, query_lock):
    if "ticket" in payload:
        with lock:
            entry = cache.get(payload["ticket"])
        if not entry or time.monotonic() - entry[0] > 900:
            raise ValueError("Preview expired. Update preview again.")
        kind = payload["ext"]
        data = reports.export(entry[1], kind)
        mime = {
            "pdf": "application/pdf",
            "zip": "application/zip",
            "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        }[kind]
        handler.send_response(200)
        handler.send_header("Content-Type", mime)
        handler.send_header("Content-Disposition", "attachment; filename=RetailMind." + kind)
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(data)
        return
    with query_lock:
        r = reports.build(payload)
    ticket = secrets.token_urlsafe()
    with lock:
        cache[ticket] = (time.monotonic(), r)
        while len(cache) > 6:
            cache.popitem(last=False)

    def expire():
        with lock:
            cache.pop(ticket, None)

    timer = threading.Timer(900, expire)
    timer.daemon = True
    timer.start()
    d = {k: r[k] for k in ("title", "scope", "growth", "delta", "summary", "action", "mode")}
    d.update(ticket=ticket, pages=[p["tag"] for p in r["pages"]], tabs=list(r["sheets"]))
    handler.send(json.dumps(d).encode(), "application/json")
