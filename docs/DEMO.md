# RetailMind in three minutes

## Before recording

Use a clean browser profile. Start the app, open the dashboard and check /health. Keep the same browser profile to demonstrate persistence. Open Monitor and Reports in separate tabs. If using Qwen, run a warm-up query. Use offline rules if inference would delay the demo, and keep the selected mode visible.

## Walkthrough

| Time | Action | What to say |
| --- | --- | --- |
| 0:00–0:20 | Show the sales overview and market filter. | “A retailer recorded 541,909 transaction lines. I wanted to explain why sales grew even when the average order got smaller.” |
| 0:20–0:55 | Click Expand. Ask “Top 10 products by revenue”, “Only Germany”, then “Compare it with France”. | “The system remembers the business question and uses Germany's ranking for both markets. POST is postage. I keep it visible because dropping it changes the definition of gross sales.” |
| 0:55–1:25 | Open EDA & investigations, choose Investigate sales and expand Agent activity. | “October to November 2011 sales rose by £354,517.03. Order count rose 35.7% while average order value fell 3.7%. A verification step checks that both country and product totals match the ledger.” |
| 1:25–1:55 | Open Predictions and choose Backtest. | “A four-week average beat the more complex models during validation. It still underestimated the test total by 40.8%. The application shows that miss next to the projection.” |
| 1:55–2:25 | In Reports choose Management review and show the PDF. | “The workbook, slides and PDF come from the same calculations. Historical modelling is labelled separately from the two-month comparison.” |
| 2:25–3:00 | Open Monitor → Model evaluation. Show first plan, final match and timing. | “The 7B model got six of eight initial plans right. The rules corrected two. Every evaluation prompt was covered by the rule parser, so the next test should use unseen wording.” |

## If the interviewer asks for live verification

Open a terminal in the project environment and run `python smoke.py` while the server is running. Then show tests/test_conversation.py for independent SQL checks, tests/test_team.py for the withheld-report path, and evaluate.py for the reference aggregation.

## V2 FastAPI OpenAPI (optional add-on)

1. `python api.py` (UI can stay on `python app.py` in another terminal).
2. Open http://127.0.0.1:8766/docs — show tagged routes (health, ask, dataset, connections, rag, memory).
3. Try `GET /health`, then `POST /connections/ask` with `{"id":"uci","q":"Top 3 Country by sum of Quantity","model":""}`.
4. Confirm http://127.0.0.1:8765 still serves the browser UI.
5. Details: [V2_FASTAPI.md](V2_FASTAPI.md).

Say: “Same validated analytics modules, now with interactive OpenAPI — the dashboard server is unchanged.”

## V2 Semantic memory (optional add-on)

1. Open Overview and ask `Monthly orders in Germany` (Offline rules).
2. Ask a related follow-up such as `How many German orders were there early on?`.
3. Open http://127.0.0.1:8765/memory — confirm the stored insight and **Search memories**.
4. Details: [V2_MEMORY.md](V2_MEMORY.md).

Say: “Past SQL answers are embedded locally and recalled on related questions — separate from browser follow-up plans and document RAG.”

## V2 MCP server (optional add-on)

1. `python -m pip install -r mcp-requirements.txt`
2. Show Cursor MCP config pointing at `mcp_server.py` (see [V2_MCP.md](V2_MCP.md)).
3. Call `health`, then `ask_sql` with `Top 3 Country by sum of Quantity`, then `rag_ingest` on `examples/return_policy.md` + `rag_ask`.
4. Confirm the browser at `/dataset` and `/docs` still works independently.

Say: “Same validated SQL and local RAG, but callable as MCP tools from the IDE — the web UI is unchanged.”

## V2 Document RAG (optional add-on)

1. Open http://127.0.0.1:8765/docs (nav: **Documents**).
2. Click **Use sample policy**.
3. Ask `What is the return window for electronics?` with **Offline extractive**.
4. Show the **14 days** answer and numbered citation excerpts.
5. Details: [V2_RAG.md](V2_RAG.md).

Say: “This retrieves passages from uploaded handbooks — not SQL against the retail ledger.”

## V2 Auto dashboard (optional add-on)

1. Open `/dataset` and click **Use sample.csv**.
2. Scroll to **Auto dashboard**: confirm row/Revenue KPIs and Month/Region charts.
3. Ask `Top 5 Region by sum of Revenue` on the same page to show Text-to-SQL still works.
4. Details: [V2_AUTO_DASHBOARD.md](V2_AUTO_DASHBOARD.md).

## V2 Dataset SQL (optional add-on)

1. Open http://127.0.0.1:8765/dataset (nav: **Dataset SQL**).
2. Click **Use sample.csv** (or upload your own CSV/SQLite).
3. With **Offline rules**, ask `Top 5 Region by sum of Revenue`, then expand **Inspect SQL**.
4. Optionally upload a small SQLite file and repeat with column names from the schema panel.

Say: “Same plan → validate → parameterised SQL pipeline as UCI Overview, but the schema comes from the upload. The retail ledger is untouched.”

## V2 Connections (optional add-on)

1. Open http://127.0.0.1:8765/connections (nav: **Connections**).
2. Select **UCI Online Retail**, ask `Top 5 Country by sum of Quantity`, expand **Inspect SQL**.
3. Optionally **Add connection** → SQLite path to a second `.sqlite` file, select it, ask using its column names.
4. For MSSQL, point at a server configured via `.env` / `connections.local.json` (see [V2_CONNECTIONS.md](V2_CONNECTIONS.md)); live server is optional for demos.

Say: “Multiple registered databases, same safety model. Passwords stay in environment variables, not in the repo.”
