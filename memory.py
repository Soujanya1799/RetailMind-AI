"""V2 semantic long-term memory — insights from past Q&A / SQL results.

Stores compact insight summaries with local embeddings in SQLite (plus a small
JSON meta sidecar). When the user asks a new question, relevant past memories
are retrieved by cosine similarity. Distinct from Phase 7 browser conversational
memory (follow-up plans in localStorage) and from document RAG (`rag.py`).

Default embeddings are hashed TF-IDF (stdlib only). Optional sentence-transformers
improve quality when installed (see memory-requirements.txt / rag-requirements.txt).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import struct
import threading
import time
import uuid
from pathlib import Path
from typing import Any

# --- Limits ------------------------------------------------------------------
MAX_MEMORIES = 500
MAX_QUESTION = 400
MAX_INSIGHT = 1_200
MAX_PREVIEW_ROWS = 5
DEFAULT_TOP_K = 3
MAX_TOP_K = 10
MIN_SCORE = 0.05
EMBED_DIM = 384
STORE_DIR = Path(os.getenv("RETAIL_MEMORY_DIR", "memory_store"))
DB_NAME = "memories.sqlite"
META_NAME = "meta.json"

HELP = (
    "Past Q&A and SQL results are summarised into a local semantic store. "
    "New questions retrieve related memories. Separate from Documents (RAG) "
    "and from browser chat follow-up memory."
)

_lock = threading.RLock()
_embedder_name = "hash-tfidf"
_loaded = False


def _tokenise(text: str) -> list[str]:
    return re.findall(r"[a-z0-9][a-z0-9'_-]{1,40}", text.lower())


def _stems(tok: str) -> set[str]:
    """Light stems so germany↔german and orders↔order match in lexical boost."""
    out = {tok}
    if tok.endswith("ies") and len(tok) > 4:
        out.add(tok[:-3] + "y")
    for suf in ("ing", "ers", "ied", "ly", "es", "s", "y"):
        if tok.endswith(suf) and len(tok) - len(suf) >= 3:
            out.add(tok[: -len(suf)])
    return out


def _term_set(text: str) -> set[str]:
    terms: set[str] = set()
    for tok in _tokenise(text):
        terms |= _stems(tok)
    return terms


def _hash_embed(text: str, dim: int = EMBED_DIM) -> list[float]:
    """Lightweight local embedding: hashed unigram/bigram TF with L2 norm."""
    vec = [0.0] * dim
    toks = _tokenise(text)
    if not toks:
        return vec
    df: dict[str, float] = {}
    for i, tok in enumerate(toks):
        df[tok] = df.get(tok, 0.0) + 1.0
        if i + 1 < len(toks):
            big = tok + "_" + toks[i + 1]
            df[big] = df.get(big, 0.0) + 0.6
    n = float(len(toks))
    scale = math.sqrt(1.0 + n / 40.0)
    for term, count in df.items():
        h = int(hashlib.md5(term.encode()).hexdigest(), 16)
        idx = h % dim
        sign = 1.0 if (h >> 8) & 1 else -1.0
        tf = 1.0 + math.log(count)
        vec[idx] += sign * tf / scale
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _pack_vector(vec: list[float]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *vec)


def _unpack_vector(blob: bytes) -> list[float]:
    n = len(blob) // 4
    return list(struct.unpack(f"<{n}f", blob))


def _st_embed_batch(texts: list[str]) -> list[list[float]] | None:
    try:
        from sentence_transformers import SentenceTransformer  # type: ignore
    except Exception:
        return None
    global _embedder_name
    model_name = os.getenv(
        "RETAIL_MEMORY_ST_MODEL",
        os.getenv("RETAIL_RAG_ST_MODEL", "sentence-transformers/all-MiniLM-L6-v2"),
    )
    model = SentenceTransformer(model_name)
    encoded = model.encode(texts, normalize_embeddings=True)
    _embedder_name = f"sentence-transformers:{model_name}"
    return [[float(x) for x in row] for row in encoded]


def _force_hash() -> bool:
    return os.getenv("RETAIL_MEMORY_FORCE_HASH", "").strip().lower() in (
        "1",
        "true",
        "yes",
    ) or os.getenv("RETAIL_RAG_FORCE_HASH", "").strip().lower() in ("1", "true", "yes")


def _embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    if not _force_hash():
        st = _st_embed_batch(texts)
        if st is not None:
            return st
    global _embedder_name
    _embedder_name = "hash-tfidf"
    return [_hash_embed(t) for t in texts]


def _store_paths() -> dict[str, Path]:
    root = STORE_DIR
    return {"root": root, "db": root / DB_NAME, "meta": root / META_NAME}


def _connect() -> sqlite3.Connection:
    paths = _store_paths()
    paths["root"].mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(paths["db"]), check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS memories (
            id TEXT PRIMARY KEY,
            created_at REAL NOT NULL,
            source TEXT NOT NULL,
            question TEXT NOT NULL,
            insight TEXT NOT NULL,
            title TEXT,
            scope TEXT,
            preview TEXT,
            embedder TEXT NOT NULL,
            vector BLOB NOT NULL
        )
        """
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_memories_created ON memories(created_at DESC)"
    )
    return db


def _write_meta(extra: dict[str, Any] | None = None) -> None:
    paths = _store_paths()
    paths["root"].mkdir(parents=True, exist_ok=True)
    payload = {
        "embedder": _embedder_name,
        "updated": time.time(),
        "max_memories": MAX_MEMORIES,
        "store": str(paths["root"]),
    }
    if extra:
        payload.update(extra)
    paths["meta"].write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _ensure_loaded() -> None:
    global _loaded, _embedder_name
    if _loaded:
        return
    paths = _store_paths()
    if paths["meta"].is_file():
        try:
            meta = json.loads(paths["meta"].read_text(encoding="utf-8"))
            _embedder_name = str(meta.get("embedder") or _embedder_name)
        except (OSError, ValueError, TypeError):
            pass
    _connect().close()
    _loaded = True


def _fmt_cell(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, float):
        if abs(value) >= 1000:
            return f"{value:,.2f}"
        return f"{value:.4g}"
    if isinstance(value, int):
        return f"{value:,}"
    text = str(value).strip()
    return text[:80] if text else "—"


def _summarise_rows(rows: Any) -> str:
    if not isinstance(rows, list) or not rows:
        return ""
    lines: list[str] = []
    for row in rows[:MAX_PREVIEW_ROWS]:
        if isinstance(row, (list, tuple)) and len(row) >= 2:
            lines.append(f"{_fmt_cell(row[0])} → {_fmt_cell(row[1])}")
        elif isinstance(row, (list, tuple)) and row:
            lines.append(", ".join(_fmt_cell(c) for c in row[:4]))
        else:
            lines.append(_fmt_cell(row))
    more = len(rows) - len(lines)
    if more > 0:
        lines.append(f"… +{more} more")
    return "; ".join(lines)


def build_insight(question: str, result: dict[str, Any]) -> str | None:
    """Turn a successful analytics result into a compact memory string."""
    if not isinstance(result, dict):
        return None
    if result.get("error") or result.get("clarify"):
        return None
    # Document RAG answers are not SQL insights — skip (kept in rag_store).
    if "citations" in result and result.get("answer") and "sql" not in result:
        return None
    title = str(result.get("title") or "").strip()
    scope = str(result.get("scope") or question).strip()
    note = str(result.get("note") or "").strip()
    rows = result.get("rows") or result.get("aligned") or []
    preview = _summarise_rows(rows)
    answer = str(result.get("answer") or "").strip()
    parts: list[str] = []
    if title:
        parts.append(title)
    q = question.strip()
    if q and q.lower() not in (title or "").lower():
        parts.append(f"Q: {q}")
    if scope and scope.lower() not in {q.lower(), (title or "").lower()}:
        parts.append(f"Scope: {scope[:200]}")
    if preview:
        parts.append(f"Results: {preview}")
    elif answer:
        parts.append(f"Answer: {answer[:400]}")
    if note:
        # Keep note short; strip memory echoes to avoid runaway growth.
        clean = re.sub(r"(?i)recalled memor(?:y|ies):.*", "", note).strip()
        if clean:
            parts.append(clean[:220])
    insight = " | ".join(p for p in parts if p).strip()
    if len(insight) < 24:
        return None
    return insight[:MAX_INSIGHT]


def _row_to_dict(row: sqlite3.Row, *, include_vector: bool = False) -> dict[str, Any]:
    item = {
        "id": row["id"],
        "created_at": row["created_at"],
        "source": row["source"],
        "question": row["question"],
        "insight": row["insight"],
        "title": row["title"] or "",
        "scope": row["scope"] or "",
        "preview": row["preview"] or "",
        "embedder": row["embedder"],
    }
    if include_vector:
        item["vector"] = _unpack_vector(row["vector"])
    return item


def status() -> dict[str, Any]:
    with _lock:
        _ensure_loaded()
        db = _connect()
        try:
            count = db.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        finally:
            db.close()
        return {
            "memories": count,
            "embedder": _embedder_name,
            "store": str(_store_paths()["root"]),
            "limits": {
                "max_memories": MAX_MEMORIES,
                "max_insight": MAX_INSIGHT,
                "default_top_k": DEFAULT_TOP_K,
            },
            "help": HELP,
        }


def list_memories(*, limit: int = 100) -> dict[str, Any]:
    limit = max(1, min(int(limit), MAX_MEMORIES))
    with _lock:
        _ensure_loaded()
        db = _connect()
        try:
            rows = db.execute(
                "SELECT * FROM memories ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            items = [_row_to_dict(r) for r in rows]
            total = db.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        finally:
            db.close()
        return {
            "memories": items,
            "total": total,
            "embedder": _embedder_name,
            "store": status()["store"],
            "limits": status()["limits"],
            "help": HELP,
        }


def remember(
    question: str,
    insight: str,
    *,
    source: str = "manual",
    title: str = "",
    scope: str = "",
    preview: str = "",
) -> dict[str, Any]:
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= MAX_QUESTION:
        raise ValueError(f"Question must be 1–{MAX_QUESTION} characters.")
    insight = (insight or "").strip()
    if not 12 <= len(insight) <= MAX_INSIGHT:
        raise ValueError(f"Insight must be 12–{MAX_INSIGHT} characters.")
    source = (source or "manual").strip()[:40] or "manual"
    with _lock:
        _ensure_loaded()
        vector = _embed_texts([f"{question.strip()}\n{insight}"])[0]
        mid = uuid.uuid4().hex[:12]
        now = time.time()
        db = _connect()
        try:
            db.execute(
                """
                INSERT INTO memories
                (id, created_at, source, question, insight, title, scope, preview, embedder, vector)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mid,
                    now,
                    source,
                    question.strip(),
                    insight[:MAX_INSIGHT],
                    (title or "")[:200],
                    (scope or "")[:400],
                    (preview or "")[:600],
                    _embedder_name,
                    _pack_vector(vector),
                ),
            )
            # Cap store size (drop oldest).
            count = db.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            if count > MAX_MEMORIES:
                overflow = count - MAX_MEMORIES
                old = db.execute(
                    "SELECT id FROM memories ORDER BY created_at ASC LIMIT ?",
                    (overflow,),
                ).fetchall()
                db.executemany(
                    "DELETE FROM memories WHERE id = ?",
                    [(r["id"],) for r in old],
                )
            db.commit()
            total = db.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        finally:
            db.close()
        _write_meta({"memories": total})
        return {
            "memory": {
                "id": mid,
                "created_at": now,
                "source": source,
                "question": question.strip(),
                "insight": insight[:MAX_INSIGHT],
                "title": (title or "")[:200],
                "scope": (scope or "")[:400],
                "preview": (preview or "")[:600],
                "embedder": _embedder_name,
            },
            "total": total,
            "embedder": _embedder_name,
            "help": HELP,
        }


def remember_from_result(
    question: str, result: dict[str, Any], *, source: str = "uci"
) -> dict[str, Any] | None:
    insight = build_insight(question, result)
    if not insight:
        return None
    preview = _summarise_rows(result.get("rows") or result.get("aligned") or [])
    return remember(
        question,
        insight,
        source=source,
        title=str(result.get("title") or "")[:200],
        scope=str(result.get("scope") or question)[:400],
        preview=preview,
    )


def retrieve(query: str, *, top_k: int | None = None) -> dict[str, Any]:
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= MAX_QUESTION:
        raise ValueError(f"Enter a question up to {MAX_QUESTION} characters.")
    k = DEFAULT_TOP_K if top_k is None else int(top_k)
    if not 1 <= k <= MAX_TOP_K:
        raise ValueError(f"top_k must be between 1 and {MAX_TOP_K}.")
    with _lock:
        _ensure_loaded()
        db = _connect()
        try:
            rows = db.execute("SELECT * FROM memories").fetchall()
        finally:
            db.close()
        if not rows:
            return {
                "query": query.strip(),
                "memories": [],
                "embedder": _embedder_name,
                "help": HELP,
            }
        q_text = query.strip()
        qv = _embed_texts([q_text])[0]
        q_terms = _term_set(q_text)
        scored: list[tuple[float, dict[str, Any]]] = []
        for row in rows:
            vec = _unpack_vector(row["vector"])
            # Guard dim mismatch if embedder changed.
            if len(vec) != len(qv):
                continue
            cosine = _dot(vec, qv)
            # Lexical boost helps hash embeddings on paraphrases (german↔germany).
            blob = " ".join(
                [
                    row["question"] or "",
                    row["insight"] or "",
                    row["title"] or "",
                    row["scope"] or "",
                ]
            )
            m_terms = _term_set(blob)
            overlap = len(q_terms & m_terms)
            lexical = (overlap / max(1, len(q_terms))) if q_terms else 0.0
            score = 0.65 * cosine + 0.35 * lexical
            if score < MIN_SCORE:
                continue
            item = _row_to_dict(row)
            item["score"] = round(float(score), 4)
            item["cosine"] = round(float(cosine), 4)
            scored.append((score, item))
        scored.sort(key=lambda x: (-x[0], -x[1]["created_at"]))
        hits = [item for _, item in scored[:k]]
        return {
            "query": q_text,
            "memories": hits,
            "embedder": _embedder_name,
            "total_candidates": len(rows),
            "help": HELP,
        }


def drop_memory(memory_id: str) -> dict[str, Any]:
    if not memory_id or not isinstance(memory_id, str):
        raise ValueError("Provide a memory id.")
    with _lock:
        _ensure_loaded()
        db = _connect()
        try:
            cur = db.execute("DELETE FROM memories WHERE id = ?", (memory_id.strip(),))
            if cur.rowcount == 0:
                raise ValueError("Unknown memory id.")
            db.commit()
            total = db.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        finally:
            db.close()
        _write_meta({"memories": total})
        return {"ok": True, "memories": total}


def clear_all() -> dict[str, Any]:
    with _lock:
        _ensure_loaded()
        db = _connect()
        try:
            db.execute("DELETE FROM memories")
            db.commit()
        finally:
            db.close()
        _write_meta({"memories": 0})
        return {"ok": True, "memories": 0, "embedder": _embedder_name, "help": HELP}


def reset_store() -> dict[str, Any]:
    """Remove DB + meta files (tests / hard reset)."""
    global _loaded
    with _lock:
        paths = _store_paths()
        for key in ("db", "meta"):
            p = paths[key]
            if p.exists():
                p.unlink()
        if paths["root"].exists():
            try:
                next(paths["root"].iterdir())
            except StopIteration:
                paths["root"].rmdir()
            except OSError:
                pass
        _loaded = False
        _write_meta({"memories": 0})
        return {"ok": True, "memories": 0}


def _format_recalled_note(hits: list[dict[str, Any]]) -> str:
    if not hits:
        return ""
    bits = []
    for i, m in enumerate(hits, start=1):
        snippet = (m.get("insight") or m.get("question") or "")[:140]
        bits.append(f"[{i}] {snippet}")
    return "Recalled memories: " + " · ".join(bits)


def enrich_result(
    question: str,
    result: dict[str, Any],
    *,
    source: str = "uci",
    store: bool = True,
    top_k: int | None = None,
) -> dict[str, Any]:
    """Retrieve related memories, optionally persist this result, attach fields.

    Errors and clarify responses still get `recalled` hits (useful when a
    paraphrase fails the planner) but are never written into the store.
    """
    if not isinstance(result, dict):
        return result
    try:
        recalled = retrieve(question, top_k=top_k).get("memories") or []
    except Exception:
        recalled = []
    skip_store = bool(result.get("error") or result.get("clarify"))
    stored = None
    if store and not skip_store:
        try:
            stored = remember_from_result(question, result, source=source)
        except Exception:
            stored = None
    result = dict(result)
    result["recalled"] = recalled
    result["memory_embedder"] = _embedder_name
    if stored:
        result["memory_stored"] = {
            "id": stored["memory"]["id"],
            "total": stored["total"],
        }
    hint = _format_recalled_note(recalled)
    if hint:
        note = str(result.get("note") or "")
        result["note"] = (note + " " + hint).strip() if note else hint
    return result
