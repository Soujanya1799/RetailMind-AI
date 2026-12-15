# RetailMind | Version 2 • Semantic long-term memory (item 6)

Open `/memory`. Insights from past Overview chat, Dataset SQL and Connections answers are stored in a **local SQLite** semantic store with embeddings. New questions **retrieve** related memories and attach them to the response (`recalled`). This is intentionally separate from Phase 7 browser follow-up memory and from Document RAG (`/docs`).

## Demo

1. Start the app (`python app.py`) and open http://127.0.0.1:8765/.
2. Ask (Offline rules): `Monthly orders in Germany`.
3. Ask again: `How many German orders were there early on?` — the note should mention **Recalled memories**.
4. Open http://127.0.0.1:8765/memory — confirm the stored insight, then use **Search memories** with a related probe.
5. Optional: run a Dataset SQL ask on `/dataset` and confirm a `sandbox` source appears. Use **Clear all** to wipe the store.

## How it works

1. **Store** — after a successful `/chat`, `/ask`, `/sandbox/ask` or `/connections/ask`, a compact insight string (title, question, top rows, short note) is embedded and written to `memory_store/memories.sqlite` (path via `RETAIL_MEMORY_DIR`). A small `meta.json` records embedder name and counts.
2. **Embed** — default **hash TF-IDF** vectors (stdlib only). If `sentence-transformers` is installed and `RETAIL_MEMORY_FORCE_HASH` / `RETAIL_RAG_FORCE_HASH` is unset, MiniLM embeddings are used (`RETAIL_MEMORY_ST_MODEL`).
3. **Retrieve** — cosine (inner product on L2-normalised vectors) over stored memories; default top-3 above a low score floor. Hits are returned as `recalled` and summarised into `note`.

## Limits

| Limit | Value |
| --- | --- |
| Memories retained | 500 (oldest dropped) |
| Insight length | 1,200 characters |
| Query length | 400 characters |
| Default top-k | 3 (max 10) |

## API

| Method | Path | Body | Result |
| --- | --- | --- | --- |
| GET | `/memory` | — | Browser UI |
| GET | `/memory/list` | — | Memories + store status |
| POST | `/memory/search` | `q`, optional `top_k` | Ranked memories with scores |
| POST | `/memory/drop` | `id` or `{ "all": true }` | Counts |
| POST | `/memory/clear` | `{ "all": true }` | Empty store |
| POST | `/memory/remember` | `q` / `question`, `insight`, optional `source` | Manual insert (tests / tooling) |

Successful analytics responses may also include `recalled`, `memory_stored` and an updated `note`.

## Separation

- Does not modify `retail.db`, sandbox temp DBs, connection registries or `rag_store/`.
- Document RAG answers (citations-only) are not written into semantic memory.
- Phase 7 `memory` field on `/chat` (browser plan for follow-ups) is unchanged.

## Tests

```bash
OLLAMA_MODEL= RETAIL_MEMORY_FORCE_HASH=1 python -m unittest tests.test_memory -v
```

## Out of scope (this item)

HITL approval flows, authentication and Kannada localisation. MCP tool surface left unchanged. FastAPI OpenAPI lives in a parallel process — see [V2_FASTAPI.md](V2_FASTAPI.md).
