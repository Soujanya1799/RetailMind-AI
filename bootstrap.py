"""Restore the included database atomically on a clean checkout."""

import gzip
import hashlib
import os
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parent
EXPECTED = "54ab2d114103a48e8b6b41999bed0ec5444093dc4dbaa64e2043946a5adc0ace"


def restore(root=ROOT):
    target = root / "retail.db"
    if target.exists():
        return target
    digest = hashlib.sha256()
    tmp = None
    try:
        with (
            gzip.open(root / "data" / "retail.db.gz", "rb") as src,
            tempfile.NamedTemporaryFile(dir=root, delete=False) as out,
        ):
            tmp = Path(out.name)
            while block := src.read(1024 * 1024):
                digest.update(block)
                out.write(block)
        if digest.hexdigest() != EXPECTED:
            raise ValueError(
                "Database checksum mismatch. Restore data/retail.db.gz from the release."
            )
        if not target.exists():
            os.replace(tmp, target)
        return target
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    print(restore())
