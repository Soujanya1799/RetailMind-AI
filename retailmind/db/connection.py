"""SQLite connection and packaged-database bootstrap."""

from __future__ import annotations

import gzip
import hashlib
import shutil
import sqlite3
from pathlib import Path

from retailmind.config import CHECKSUMS, DB_GZ, DB_PATH, DATA_DIR


def _expected_gz_checksum() -> str | None:
    if not CHECKSUMS.exists():
        return None
    for line in CHECKSUMS.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[-1].endswith("retail.db.gz"):
            return parts[0]
    return None


def verify_gzip_checksum(path: Path = DB_GZ) -> bool:
    expected = _expected_gz_checksum()
    if expected is None:
        return True
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != expected:
        raise ValueError(
            f"Checksum mismatch for {path}: expected {expected}, got {digest}"
        )
    return True


def decompress_database(force: bool = False) -> Path:
    """Ensure retail.db exists by decompressing the packaged gzip archive."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists() and not force:
        return DB_PATH
    if not DB_GZ.exists():
        raise FileNotFoundError(
            f"Missing {DB_GZ}. Run: python -m scripts.prepare_data --download"
        )
    verify_gzip_checksum(DB_GZ)
    with gzip.open(DB_GZ, "rb") as src, open(DB_PATH, "wb") as dst:
        shutil.copyfileobj(src, dst)
    return DB_PATH


def ensure_database(force: bool = False) -> Path:
    return decompress_database(force=force)


def get_connection(db_path: Path | None = None, readonly: bool = True) -> sqlite3.Connection:
    path = Path(db_path) if db_path else ensure_database()
    if not path.exists():
        raise FileNotFoundError(path)
    if readonly:
        uri = f"file:{path.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
    else:
        conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON" if readonly else "PRAGMA query_only = OFF")
    return conn
