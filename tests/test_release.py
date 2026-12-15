import gzip
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from unittest.mock import patch

import app, bootstrap, smoke, telemetry


class Release(unittest.TestCase):
    def test_corrupt_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "data").mkdir()
            (root / "data/retail.db.gz").write_bytes(gzip.compress(b"wrong file"))
            with self.assertRaises(ValueError):
                bootstrap.restore(root)
            self.assertFalse((root / "retail.db").exists())

    def test_existing_file(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "retail.db").write_bytes(b"existing")
            self.assertEqual(bootstrap.restore(root).read_bytes(), b"existing")

    def test_http(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(telemetry, "DB", Path(folder) / "events.sqlite"),
        ):
            with app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as server:
                worker = Thread(target=server.serve_forever, daemon=True)
                worker.start()
                try:
                    smoke.smoke("http://127.0.0.1:" + str(server.server_port))
                finally:
                    server.shutdown()
                    worker.join()
