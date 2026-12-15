# RetailMind | Version 2 • Document RAG (item 4)

Open `/docs`. Upload business documents (PDF, TXT, Markdown and a few text-like types), retrieve relevant passages from a **local vector store**, and answer with **citations**. This path is intentionally separate from UCI Overview SQL, Dataset SQL (`/dataset`) and Connections (`/connections`).

## Demo

1. Start the app (`python app.py`) and open http://127.0.0.1:8765/docs.
2. Click **Use sample policy** (loads `examples/return_policy.md`).
3. With **Offline extractive**, ask: `What is the return window for electronics?`
4. Confirm the answer mentions **14 days** and lists numbered citations with excerpts.
5. Optional: install `pip install -r rag-requirements.txt` for PDF parsing; choose a Qwen model if Ollama is running for generative answers (falls back to extractive if unreachable).

## How it works

1. **Ingest** — decode UTF-8 text (or PDF via optional `pypdf`), chunk on paragraph boundaries (~700 characters with overlap), embed, and append to the store under `rag_store/` (configurable via `RETAIL_RAG_DIR`).
2. **Embed** — default **hash TF-IDF** vectors (stdlib only, no download). If `sentence-transformers` is installed and `RETAIL_RAG_FORCE_HASH` is unset, MiniLM embeddings are used. Vector search uses **FAISS** when available, otherwise pure-Python inner product on L2-normalised vectors.
3. **Ask** — retrieve top-k chunks (default 5). With `OLLAMA_MODEL` set, Qwen generates an answer that must cite passage numbers; on failure or offline mode, an **extractive** answer is built from overlapping sentences and tagged `[1]`, `[2]`, …

## Limits

| Limit | Value |
| --- | --- |
| File size | 5 MB |
| Characters per document | 400,000 |
| Documents in store | 24 |
| Chunks per document | 400 |
| Chunks total | 2,500 |
| Query length | 400 characters |
| Extensions | `.pdf` `.txt` `.md` `.markdown` `.csv` `.json` `.log` |

## API

| Method | Path | Body | Result |
| --- | --- | --- | --- |
| GET | `/docs` | — | Browser UI |
| GET | `/docs/list` | — | Documents + store status |
| POST | `/docs/ingest` | `content_b64` + `filename`, or `text`, or project `path` | Document metadata |
| POST | `/docs/ask` | `q`, optional `model`, `top_k` | `answer`, `citations`, `mode` |
| POST | `/docs/drop` | `id` or `{ "all": true }` | Store counts |

## Separation from SQL analytics

- No reads or writes to `retail.db`, sandbox temp DBs or connection registries.
- Retrieved text is never compiled or executed as SQL.
- UCI Overview, `/dataset`, `/connections` and auto-dashboard behaviour are unchanged.

## Tests

```bash
OLLAMA_MODEL= RETAIL_RAG_FORCE_HASH=1 python -m unittest tests.test_rag -v
```

## Out of scope (this item)

HITL approval flows, authentication and Kannada localisation. FastAPI OpenAPI is a separate process (`/rag/*` there) — see [V2_FASTAPI.md](V2_FASTAPI.md).
