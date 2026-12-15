#!/usr/bin/env python3
"""Download / rebuild the UCI Online Retail SQLite database.

Keeps the GitHub repo small: prefer committing data/retail.db.gz + checksums,
not the raw XLSX or uncompressed DB.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import sqlite3
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from retailmind.config import (  # noqa: E402
    CHECKSUMS,
    DATA_DIR,
    DB_GZ,
    DB_PATH,
    UCI_CITATION,
    UCI_ONLINE_RETAIL_URL,
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download_uci_xlsx(dest: Path) -> Path:
    import urllib.request

    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading UCI Online Retail from {UCI_ONLINE_RETAIL_URL} …")
    with urllib.request.urlopen(UCI_ONLINE_RETAIL_URL, timeout=120) as resp:
        blob = resp.read()
    # Archive is a zip containing Online Retail.xlsx
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        names = [n for n in zf.namelist() if n.lower().endswith((".xlsx", ".xls"))]
        if not names:
            raise RuntimeError("No Excel file found in UCI zip")
        data = zf.read(names[0])
    dest.write_bytes(data)
    print(f"Wrote {dest} ({len(data):,} bytes)")
    return dest


def build_sqlite_from_xlsx(xlsx: Path, db_path: Path) -> Path:
    import pandas as pd

    print(f"Reading {xlsx} …")
    df = pd.read_excel(xlsx, engine="openpyxl")
    df.columns = [
        "InvoiceNo",
        "StockCode",
        "Description",
        "Quantity",
        "InvoiceDate",
        "UnitPrice",
        "CustomerID",
        "Country",
    ]
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
    df["pence"] = (df["Quantity"] * df["UnitPrice"] * 100).round().astype("Int64")
    # Store pence as nullable int → SQLite INTEGER / NULL
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    df.to_sql("lines", conn, index=False, if_exists="replace")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_lines_date ON lines(InvoiceDate)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_lines_country ON lines(Country)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_lines_stock ON lines(StockCode)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_lines_customer ON lines(CustomerID)")
    conn.commit()
    n = conn.execute("SELECT COUNT(*) FROM lines").fetchone()[0]
    conn.close()
    print(f"Built {db_path} with {n:,} rows")
    print(f"Citation: {UCI_CITATION}")
    return db_path


def compress_db(db_path: Path, gz_path: Path) -> Path:
    with open(db_path, "rb") as src, gzip.open(gz_path, "wb", compresslevel=9) as dst:
        while True:
            chunk = src.read(1024 * 1024)
            if not chunk:
                break
            dst.write(chunk)
    digest = sha256_file(gz_path)
    CHECKSUMS.write_text(
        "# SHA-256 checksums for RetailMind packaged data\n"
        "# Verify: sha256sum -c data/CHECKSUMS.sha256\n"
        f"{digest}  data/retail.db.gz\n"
    )
    print(f"Compressed → {gz_path} sha256={digest}")
    return gz_path


def decompress_packaged() -> Path:
    from retailmind.db.connection import ensure_database

    return ensure_database(force=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Download UCI zip and rebuild DB")
    parser.add_argument("--xlsx", type=Path, help="Build DB from an existing Excel file")
    parser.add_argument("--decompress-only", action="store_true", help="Only gunzip packaged DB")
    parser.add_argument("--out-db", type=Path, default=DB_PATH)
    parser.add_argument("--out-gz", type=Path, default=DB_GZ)
    args = parser.parse_args()

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    if args.decompress_only:
        print(decompress_packaged())
        return

    xlsx = args.xlsx
    if args.download:
        xlsx = download_uci_xlsx(DATA_DIR / "Online Retail.xlsx")
    if xlsx:
        build_sqlite_from_xlsx(xlsx, args.out_db)
        compress_db(args.out_db, args.out_gz)
        return

    # Default: decompress packaged artefact
    print(decompress_packaged())


if __name__ == "__main__":
    main()
