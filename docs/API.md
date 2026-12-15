# Local API

Base URL `http://127.0.0.1:8765`. POST requests require `Content-Type: application/json`. Use a JSON object unless otherwise specified. Requests are synchronous. The API is intended for trusted local use. No authentication is provided.

## GET routes

| Route | Response |
| --- | --- |
| /health | 200 and {"status":"ok"} when the ledger, snapshot and homepage exist. 503 otherwise. Model availability is separate. |
| /config | markets array and default model |
| /snapshot.json | Precomputed weekly series, risk, segments, flags and item pairs |
| /metrics | Latest 1,000 local events, benchmark cases and resource readings |
| /, /research, /predictions, /reports, /monitor | Browser pages |

## POST requests

| Path | Example body | Result |
| --- | --- | --- |
| /overview | {"start":"2011-11-01","end":"2011-11-30","country":"France"} | Inclusive date range. Use an empty country for all markets. Returns totals, series, stock codes and market rows. |
| /ask | {"q":"Monthly orders in Germany","model":""} | Standalone analysis with columns, notes and SQL where applicable |
| /chat | {"q":"Top 10 products by revenue","model":"","memory":{}} | Answer and compact memory for the next turn |
| / | "Run EDA" | Research interface using the launcher's default model |
| /report | {"a":"2011-10","b":"2011-11","market":"","template":"management","ai":false} | Preview, sheet list, page descriptions and a temporary ticket |
| /report | {"ticket":"replace-with-preview-ticket","ext":"pdf"} | Binary attachment. Also accepts pptx, xlsx and zip. |

Model values are an empty string for rules, qwen2.5:1.5b or qwen2.5:7b. Queries must be 1–400 characters. Retail requests are capped at 12,288 bytes. Check for an error field even when HTTP status is 200. A clarify field indicates a follow-up is required. Report failures return HTTP 400. Preview tickets expire after 15 minutes or eviction from a six-entry cache.

## Reproduce a two-turn request

Run in a second Python process while the app is running.

~~~python
import json
from urllib.request import Request, urlopen

def post(path, payload):
    request = Request("http://127.0.0.1:8765" + path,
                      data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=180) as response:
        obj = json.load(response)
    if "error" in obj:
        raise ValueError(obj["error"])
    return obj

first = post("/chat", {"model": "", "q": "Top 5 products in Germany by sales"})
second = post("/chat", {"model": "", "q": "Compare it with France",
                         "memory": first["memory"]})
print(second["aligned"])  # code, Germany, France, France minus Germany
~~~

Browser uploads and their summaries do not use the retail API. The optional chat appendix is sent only when selected in Reports.
