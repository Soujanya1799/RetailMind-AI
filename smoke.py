"""External checks for a running local deployment. No Ollama model needed."""

import json
import sys
import time
from urllib.request import Request, urlopen


def smoke(base):
    def fetch(path, body=None):
        raw = json.dumps(body).encode() if body is not None else None
        req = Request(
            base.rstrip("/") + path, data=raw, headers={"Content-Type": "application/json"}
        )
        with urlopen(req, timeout=15) as response:
            return response.read()

    for i in range(30):
        try:
            if json.loads(fetch("/health"))["status"] == "ok":
                break
        except OSError:
            if i == 29:
                raise
        time.sleep(1)
    else:
        raise RuntimeError("Health check failed")
    for route in ["/", "/research", "/monitor", "/predictions", "/reports"]:
        if b"<html" not in fetch(route).lower():
            raise RuntimeError(route)
    ans = json.loads(
        fetch("/chat", {"model": "", "q": "Top 5 products in France in November 2011 by sales"})
    )
    if ans.get("rows", [None])[0] != ["23084", 2737.12]:
        raise RuntimeError("Unexpected sales result")
    preview = json.loads(fetch("/report", {"template": "brief", "market": "France"}))
    if not fetch("/report", {"ticket": preview["ticket"], "ext": "pdf"}).startswith(b"%PDF"):
        raise RuntimeError("Report export failed")
    if not json.loads(fetch("/metrics"))["events"]:
        raise RuntimeError("No telemetry recorded")
    print("Health, five pages, sales, PDF and telemetry verified.")


if __name__ == "__main__":
    smoke(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765")
