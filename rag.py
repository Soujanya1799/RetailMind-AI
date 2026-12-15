"""V2 business-document RAG — separate from SQL analytics.

Ingest PDF / TXT / MD into a local vector store. Retrieve top chunks and
answer with citations. Default embeddings are a lightweight hashed TF-IDF
(stdlib only — no numpy required). Optional sentence-transformers, FAISS and
pypdf improve quality when installed (see rag-requirements.txt). Generation
uses Ollama when OLLAMA_MODEL is set; otherwise an extractive offline answer
is returned.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import struct
import threading
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

# --- Limits (document RAG only; SQL sandboxes are unchanged) -----------------
MAX_BYTES = 5 * 1024 * 1024
MAX_CHARS = 400_000
MAX_DOCS = 24
MAX_CHUNKS_TOTAL = 2_500
MAX_CHUNKS_PER_DOC = 400
CHUNK_CHARS = 700
CHUNK_OVERLAP = 100
DEFAULT_TOP_K = 5
MAX_TOP_K = 12
MAX_QUERY = 400
EMBED_DIM = 384
STORE_DIR = Path(os.getenv("RETAIL_RAG_DIR", "rag_store"))
ALLOWED_EXT = {".txt", ".md", ".markdown", ".pdf", ".csv", ".json", ".log"}

HELP = (
    "Upload a policy, handbook or notes file, then ask a question. "
    "Answers cite retrieved passages. This path does not run SQL."
)

_lock = threading.RLock()
_docs: dict[str, dict[str, Any]] = {}
_chunks: list[dict[str, Any]] = []
_matrix: list[list[float]] = []  # L2-normalised row vectors
_embedder_name = "hash-tfidf"
_faiss_index = None
_loaded = False


def _tokenise(text: str) -> list[str]:
    return re.findall(r"[a-z0-9][a-z0-9'_-]{1,40}", text.lower())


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


def _st_embed_batch(texts: list[str]) -> list[list[float]] | None:
    try:
        from sentence_transformers import SentenceTransformer  # type: ignore
    except Exception:
        return None
    global _embedder_name
    model_name = os.getenv("RETAIL_RAG_ST_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
    model = SentenceTransformer(model_name)
    encoded = model.encode(texts, normalize_embeddings=True)
    _embedder_name = f"sentence-transformers:{model_name}"
    return [[float(x) for x in row] for row in encoded]


def _embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    if os.getenv("RETAIL_RAG_FORCE_HASH", "").strip() not in ("1", "true", "yes"):
        st = _st_embed_batch(texts)
        if st is not None:
            return st
    global _embedder_name
    _embedder_name = "hash-tfidf"
    return [_hash_embed(t) for t in texts]


def _vector_backend() -> str:
    return "faiss" if _faiss_index is not None else "python"


def _rebuild_faiss() -> None:
    global _faiss_index
    _faiss_index = None
    if not _matrix:
        return
    try:
        import numpy as np  # type: ignore
        import faiss  # type: ignore

        arr = np.asarray(_matrix, dtype=np.float32)
        index = faiss.IndexFlatIP(arr.shape[1])
        index.add(np.ascontiguousarray(arr))
        _faiss_index = index
    except Exception:
        _faiss_index = None


def _store_paths() -> dict[str, Path]:
    root = STORE_DIR
    return {
        "root": root,
        "meta": root / "meta.json",
        "chunks": root / "chunks.jsonl",
        "vectors": root / "vectors.bin",
        "legacy_npy": root / "vectors.npy",
    }


def _save_vectors(path: Path, matrix: list[list[float]]) -> None:
    rows = len(matrix)
    cols = len(matrix[0]) if matrix else 0
    with path.open("wb") as fh:
        fh.write(struct.pack("<II", rows, cols))
        for row in matrix:
            fh.write(struct.pack(f"<{cols}f", *row))


def _load_vectors(path: Path) -> list[list[float]]:
    data = path.read_bytes()
    if len(data) < 8:
        raise ValueError("vector file too short")
    rows, cols = struct.unpack_from("<II", data, 0)
    expect = 8 + rows * cols * 4
    if len(data) != expect:
        raise ValueError("vector file size mismatch")
    out: list[list[float]] = []
    offset = 8
    for _ in range(rows):
        vals = struct.unpack_from(f"<{cols}f", data, offset)
        out.append(list(vals))
        offset += cols * 4
    return out


def _persist() -> None:
    paths = _store_paths()
    paths["root"].mkdir(parents=True, exist_ok=True)
    meta = {
        "docs": _docs,
        "embedder": _embedder_name,
        "updated": time.time(),
    }
    paths["meta"].write_text(json.dumps(meta, indent=2), encoding="utf-8")
    with paths["chunks"].open("w", encoding="utf-8") as fh:
        for chunk in _chunks:
            fh.write(json.dumps(chunk, ensure_ascii=False) + "\n")
    if _matrix:
        _save_vectors(paths["vectors"], _matrix)
    elif paths["vectors"].exists():
        paths["vectors"].unlink()
    if paths["legacy_npy"].exists():
        paths["legacy_npy"].unlink()


def _load_store() -> None:
    global _docs, _chunks, _matrix, _embedder_name, _loaded
    if _loaded:
        return
    paths = _store_paths()
    _docs = {}
    _chunks = []
    _matrix = []
    if paths["meta"].is_file() and paths["chunks"].is_file():
        try:
            meta = json.loads(paths["meta"].read_text(encoding="utf-8"))
            _docs = {str(k): v for k, v in (meta.get("docs") or {}).items()}
            _embedder_name = meta.get("embedder") or "hash-tfidf"
            lines = paths["chunks"].read_text(encoding="utf-8").splitlines()
            _chunks = [json.loads(line) for line in lines if line.strip()]
            if paths["vectors"].is_file() and _chunks:
                _matrix = _load_vectors(paths["vectors"])
                if len(_matrix) != len(_chunks):
                    _matrix = _embed_texts([c["text"] for c in _chunks])
                    _persist()
            elif _chunks:
                _matrix = _embed_texts([c["text"] for c in _chunks])
                _persist()
        except Exception:
            _docs = {}
            _chunks = []
            _matrix = []
    _rebuild_faiss()
    _loaded = True


def reset_store(*, persist: bool = True) -> dict[str, Any]:
    """Clear all documents (tests / demo reset)."""
    global _docs, _chunks, _matrix, _faiss_index, _loaded
    with _lock:
        _docs = {}
        _chunks = []
        _matrix = []
        _faiss_index = None
        _loaded = True
        if persist:
            paths = _store_paths()
            if paths["root"].exists():
                for p in paths["root"].glob("*"):
                    if p.is_file():
                        p.unlink()
        return {"ok": True, "documents": 0, "chunks": 0}


def status() -> dict[str, Any]:
    with _lock:
        _load_store()
        return {
            "documents": len(_docs),
            "chunks": len(_chunks),
            "embedder": _embedder_name,
            "vector_backend": _vector_backend(),
            "store_dir": str(STORE_DIR),
            "limits": {
                "max_bytes": MAX_BYTES,
                "max_chars": MAX_CHARS,
                "max_docs": MAX_DOCS,
                "max_chunks_total": MAX_CHUNKS_TOTAL,
                "max_chunks_per_doc": MAX_CHUNKS_PER_DOC,
                "extensions": sorted(ALLOWED_EXT),
            },
            "help": HELP,
            "note": (
                "Document RAG is separate from UCI analytics, /dataset SQL and "
                "/connections. Retrieved text never becomes executable SQL."
            ),
        }


def list_documents() -> dict[str, Any]:
    with _lock:
        _load_store()
        docs = sorted(_docs.values(), key=lambda d: d.get("uploaded_at", 0), reverse=True)
        info = status()
        info["documents"] = docs
        return info


def _decode_pdf(raw: bytes) -> str:
    import io

    try:
        from pypdf import PdfReader  # type: ignore
    except Exception as e:
        raise ValueError(
            "PDF support needs pypdf. Install with: python -m pip install -r rag-requirements.txt"
        ) from e
    reader = PdfReader(io.BytesIO(raw))
    parts: list[str] = []
    for i, page in enumerate(reader.pages):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        if text.strip():
            parts.append(f"[page {i + 1}]\n{text}")
    if not parts:
        raise ValueError("No extractable text found in PDF.")
    return "\n\n".join(parts)


def _decode_bytes(filename: str, raw: bytes) -> str:
    if len(raw) > MAX_BYTES:
        raise ValueError(f"File exceeds {MAX_BYTES // (1024 * 1024)} MB limit.")
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXT:
        raise ValueError(
            f"Unsupported type {ext or '(none)'}. Allowed: {', '.join(sorted(ALLOWED_EXT))}."
        )
    if ext == ".pdf":
        text = _decode_pdf(raw)
    else:
        for enc in ("utf-8", "utf-8-sig", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                text = ""
        else:
            raise ValueError("Could not decode text file as UTF-8.")
    text = text.replace("\x00", " ").strip()
    if not text:
        raise ValueError("Document is empty.")
    if len(text) > MAX_CHARS:
        raise ValueError(f"Document exceeds {MAX_CHARS:,} character limit.")
    return text


def _chunk_text(text: str) -> list[str]:
    # Prefer paragraph/heading boundaries, then hard-split long blocks.
    blocks = re.split(r"\n\s*\n+", text)
    pieces: list[str] = []
    buf = ""
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        if len(block) > CHUNK_CHARS * 2:
            if buf:
                pieces.append(buf)
                buf = ""
            start = 0
            while start < len(block):
                end = min(len(block), start + CHUNK_CHARS)
                pieces.append(block[start:end].strip())
                if end >= len(block):
                    break
                start = max(end - CHUNK_OVERLAP, start + 1)
            continue
        candidate = (buf + "\n\n" + block).strip() if buf else block
        if len(candidate) <= CHUNK_CHARS:
            buf = candidate
        else:
            if buf:
                pieces.append(buf)
            buf = block
    if buf:
        pieces.append(buf)
    # Drop empties / tiny crumbs.
    out = [p for p in pieces if len(p) >= 40 or len(pieces) == 1]
    if len(out) > MAX_CHUNKS_PER_DOC:
        raise ValueError(
            f"Document would produce more than {MAX_CHUNKS_PER_DOC} chunks. "
            "Shorten the file or split it."
        )
    return out or [text[:CHUNK_CHARS]]


def ingest_bytes(filename: str, raw: bytes) -> dict[str, Any]:
    text = _decode_bytes(filename, raw)
    chunks = _chunk_text(text)
    with _lock:
        _load_store()
        if len(_docs) >= MAX_DOCS:
            raise ValueError(f"At most {MAX_DOCS} documents can be stored. Drop some first.")
        if len(_chunks) + len(chunks) > MAX_CHUNKS_TOTAL:
            raise ValueError(
                f"Store would exceed {MAX_CHUNKS_TOTAL} chunks. Drop documents first."
            )
        doc_id = uuid.uuid4().hex[:12]
        vectors = _embed_texts(chunks)
        global _matrix
        for i, chunk in enumerate(chunks):
            _chunks.append(
                {
                    "id": f"{doc_id}:{i}",
                    "doc_id": doc_id,
                    "index": i,
                    "text": chunk,
                    "chars": len(chunk),
                }
            )
        if not _matrix:
            _matrix = vectors
        else:
            if vectors and _matrix and len(_matrix[0]) != len(vectors[0]):
                # Embedder changed — rebuild everything with the current embedder.
                _matrix = _embed_texts([c["text"] for c in _chunks])
            else:
                _matrix.extend(vectors)
        info = {
            "id": doc_id,
            "filename": Path(filename).name[:180],
            "bytes": len(raw),
            "chars": len(text),
            "chunks": len(chunks),
            "uploaded_at": time.time(),
            "preview": text[:240].replace("\n", " "),
        }
        _docs[doc_id] = info
        _rebuild_faiss()
        _persist()
        return {
            "document": info,
            "embedder": _embedder_name,
            "vector_backend": _vector_backend(),
            "store": {"documents": len(_docs), "chunks": len(_chunks)},
            "help": HELP,
        }


def ingest_b64(filename: str, content_b64: str) -> dict[str, Any]:
    try:
        raw = base64.b64decode(content_b64, validate=False)
    except Exception as e:
        raise ValueError("Invalid base64 upload.") from e
    return ingest_bytes(filename, raw)


def ingest_path(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        raise ValueError("File not found.")
    # Allow project-relative or absolute paths that exist (local demos/tests).
    return ingest_bytes(p.name, p.read_bytes())


def ingest_text(filename: str, text: str) -> dict[str, Any]:
    return ingest_bytes(filename or "notes.md", text.encode("utf-8"))


def drop_document(doc_id: str) -> dict[str, Any]:
    with _lock:
        _load_store()
        if doc_id not in _docs:
            raise ValueError("Unknown document id.")
        global _chunks, _matrix
        keep_idx = [i for i, c in enumerate(_chunks) if c["doc_id"] != doc_id]
        _chunks = [_chunks[i] for i in keep_idx]
        _matrix = [_matrix[i] for i in keep_idx] if keep_idx and _matrix else []
        del _docs[doc_id]
        _rebuild_faiss()
        _persist()
        return {"ok": True, "documents": len(_docs), "chunks": len(_chunks)}


def _search(query: str, top_k: int) -> list[dict[str, Any]]:
    _load_store()
    if not _chunks or not _matrix:
        raise ValueError("No documents ingested yet. Upload a PDF, TXT or MD file first.")
    qv = _embed_texts([query])[0]
    if _faiss_index is not None:
        try:
            import numpy as np  # type: ignore

            scores, idxs = _faiss_index.search(
                np.ascontiguousarray(np.asarray([qv], dtype=np.float32)), top_k
            )
            pairs = [(int(i), float(s)) for i, s in zip(idxs[0], scores[0]) if i >= 0]
        except Exception:
            pairs = []
    else:
        pairs = []
    if not pairs:
        scored = [(i, _dot(row, qv)) for i, row in enumerate(_matrix)]
        scored.sort(key=lambda x: (-x[1], x[0]))
        pairs = scored[:top_k]
    hits: list[dict[str, Any]] = []
    for rank, (idx, score) in enumerate(pairs, start=1):
        chunk = _chunks[idx]
        doc = _docs.get(chunk["doc_id"], {})
        hits.append(
            {
                "rank": rank,
                "score": round(score, 4),
                "chunk_id": chunk["id"],
                "doc_id": chunk["doc_id"],
                "filename": doc.get("filename", chunk["doc_id"]),
                "chunk_index": chunk["index"],
                "text": chunk["text"],
            }
        )
    return hits


def _extractive_answer(query: str, hits: list[dict[str, Any]]) -> str:
    q_terms = set(_tokenise(query))
    scored: list[tuple[float, str, int]] = []
    for hit in hits:
        cite = hit["rank"]
        for sent in re.split(r"(?<=[.!?])\s+|\n+", hit["text"]):
            sent = sent.strip()
            if len(sent) < 25:
                continue
            terms = set(_tokenise(sent))
            overlap = len(q_terms & terms)
            if overlap == 0 and q_terms:
                continue
            scored.append((overlap + 0.15 * min(len(sent), 240) / 240.0, sent, cite))
    if not scored:
        # Fall back to leading sentences from top chunks.
        parts = []
        for hit in hits[:3]:
            snippet = hit["text"].strip().split("\n")[0][:280]
            parts.append(f"{snippet} [{hit['rank']}]")
        return " ".join(parts)
    scored.sort(key=lambda x: (-x[0], x[2]))
    used: set[str] = set()
    lines: list[str] = []
    for _, sent, cite in scored:
        key = sent.lower()[:80]
        if key in used:
            continue
        used.add(key)
        if not sent.endswith((".", "!", "?")):
            sent += "."
        lines.append(f"{sent} [{cite}]")
        if len(lines) >= 4:
            break
    return " ".join(lines)


def _ollama_answer(query: str, hits: list[dict[str, Any]]) -> str | None:
    if not os.getenv("OLLAMA_MODEL"):
        return None
    context = "\n\n".join(
        f"[{h['rank']}] ({h['filename']} chunk {h['chunk_index']})\n{h['text']}" for h in hits
    )
    prompt = (
        "You answer using only the numbered passages. "
        "Cite sources as [1], [2], etc. If the passages lack the answer, say so.\n\n"
        f"Passages:\n{context}\n\nQuestion: {query}\nAnswer:"
    )
    payload = dict(
        model=os.environ["OLLAMA_MODEL"],
        prompt=prompt,
        stream=False,
        keep_alive="2m",
        options=dict(
            num_gpu=0,
            num_ctx=4096 if os.getenv("OLLAMA_MODEL", "").endswith(":7b") else 2048,
            num_thread=4,
            num_predict=256,
            temperature=0,
        ),
    )
    try:
        with urllib.request.urlopen(
            os.getenv("RETAIL_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
            + "/api/generate",
            json.dumps(payload).encode(),
            timeout=120,
        ) as response:
            body = json.loads(response.read().decode())
            text = (body.get("response") or "").strip()
            return text or None
    except (OSError, KeyError, TypeError, ValueError):
        return None


def ask(query: str, *, top_k: int | None = None) -> dict[str, Any]:
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= MAX_QUERY:
        raise ValueError(f"Enter a question up to {MAX_QUERY} characters.")
    k = DEFAULT_TOP_K if top_k is None else int(top_k)
    if not 1 <= k <= MAX_TOP_K:
        raise ValueError(f"top_k must be between 1 and {MAX_TOP_K}.")
    with _lock:
        hits = _search(query.strip(), k)
        wanted_ollama = bool(os.getenv("OLLAMA_MODEL"))
        answer = _ollama_answer(query.strip(), hits) if wanted_ollama else None
        if answer:
            mode = "ollama"
        else:
            answer = _extractive_answer(query.strip(), hits)
            mode = "extractive-fallback" if wanted_ollama else "extractive"
        citations = [
            {
                "n": h["rank"],
                "filename": h["filename"],
                "doc_id": h["doc_id"],
                "chunk_id": h["chunk_id"],
                "chunk_index": h["chunk_index"],
                "score": h["score"],
                "excerpt": h["text"][:320],
            }
            for h in hits
        ]
        return {
            "title": "Document answer",
            "scope": query.strip(),
            "answer": answer,
            "mode": mode,
            "citations": citations,
            "chunks": hits,
            "embedder": _embedder_name,
            "vector_backend": _vector_backend(),
            "note": (
                "Retrieved from uploaded business documents only — not from retail.db "
                "or Dataset SQL. Citations refer to passage numbers in the answer."
            ),
            "help": HELP,
        }
