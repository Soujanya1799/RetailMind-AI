"""Runtime configuration for RetailMind AI."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("RETAILMIND_DATA_DIR", ROOT / "data"))
DB_GZ = DATA_DIR / "retail.db.gz"
DB_PATH = Path(os.environ.get("RETAILMIND_DB", DATA_DIR / "retail.db"))
EXPORT_DIR = Path(os.environ.get("RETAILMIND_EXPORT_DIR", ROOT / "exports"))
CHECKSUMS = DATA_DIR / "CHECKSUMS.sha256"

# Optional local LLM (never required for core path)
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:1.5b")
USE_LLM = os.environ.get("RETAILMIND_USE_LLM", "auto").lower()  # auto|always|never

HOST = os.environ.get("RETAILMIND_HOST", "0.0.0.0")
PORT = int(os.environ.get("RETAILMIND_PORT", "8000"))

UCI_ONLINE_RETAIL_URL = (
    "https://archive.ics.uci.edu/static/public/352/online+retail.zip"
)
UCI_LICENSE = "CC BY 4.0"
UCI_CITATION = (
    "Daqing Chen, Sai Laing Sain, Kun Guo. Online Retail. "
    "UCI Machine Learning Repository, 2015. https://doi.org/10.24432/C5BW33"
)

# Analysis defaults
AS_OF_DATE = "2011-12-09"
CURRENCY = "GBP"
TABLE_NAME = "lines"
