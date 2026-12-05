import gzip
from pathlib import Path
from contextlib import closing
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

from verdict_rls.reference import Reference
from verdict_rls.reference_update import sync_status

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sync_reference as sync
import update_reference as worker


class ReferenceUpdateTests(unittest.TestCase):
    def test_interruption_resume_archive_and_daily_interval(self):
        with tempfile.TemporaryDirectory() as folder:
            live = Path(folder) / "reference.sqlite3"
            revision = "123_1"

            def index(db, **kwargs):
                with db:
                    db.execute("DELETE FROM guidelines")
                    db.execute("INSERT INTO guidelines VALUES (?, 'Example','example',0,1,'2026-01-01')", (revision,))
                    db.execute("INSERT OR REPLACE INTO metadata VALUES ('updated_at','today')")

            def document(key):
                return key, "hash", gzip.compress(key.encode())

            with patch.object(worker, "import_index", side_effect=index) as load, (
                patch.object(worker, "fetch_document", side_effect=document)
            ), patch.object(worker, "fetch_pdf", side_effect=lambda key: (key, "pdf", b"PDF")) as pdf:
                worker.update(live)
                worker.update(live)
                self.assertEqual(load.call_count, 1)
                self.assertEqual(Reference(live).document(revision)[1], b"123_1")
                # Force a scheduled run after the first snapshot.
                live.with_suffix(".sync.json").unlink()
                revision = "123_2"
                pdf.side_effect = TimeoutError("network disconnected")
                with self.assertRaises(ValueError):
                    worker.update(live)
                self.assertEqual(sync_status(live)["phase"], "failed")
                self.assertEqual(Reference(live).search("", "active", 10, 0)["items"][0]["revision"], "123_1")
                pdf.side_effect = lambda key: (key, "pdf", b"PDF")
                worker.update(live)
                self.assertEqual(Reference(live).document("123_1")[2], 4)
                self.assertEqual(Reference(live).document("123_2")[2], 0)
                self.assertEqual(sync_status(live)["phase"], "ready")
                live.with_suffix(".sync.json").unlink()
                revision = "123_3"
                pdf.side_effect = sync.UnavailableSourcePDF("PDF endpoint returned HTTP 500")
                worker.update(live)
                self.assertEqual(Reference(live).document(revision)[1], b"123_3")
                self.assertIsNone(Reference(live).pdf(revision))
                self.assertEqual(sync_status(live)["phase"], "partial_pdf")
                self.assertEqual(sync_status(live)["unavailable_pdfs"], [revision])
                self.assertIn(revision, Reference(live).summary()["unavailable_pdfs_json"])

    def test_second_worker_skips_locked_update(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reference.sqlite3"
            with closing(sqlite3.connect(path.with_suffix(".lock.sqlite3"))) as lock:
                lock.execute("BEGIN IMMEDIATE")
                with patch.object(worker, "import_index") as fetch:
                    worker.update(path)
                    fetch.assert_not_called()
            self.assertFalse(path.exists())

    def test_changed_registry_entry_refetches_only_affected_revision(self):
        index = [{"Id": 1, "ParentId": None, "Code": "I10", "Name": "I10"}]
        rows = [{"CodeVersion": revision, "Name": "Title", "Status": 0, "AgeCategory": 1,
                 "PublishDateStr": "2026-01-01", "Mkbs": []} for revision in ["1_1", "2_1"]]
        with closing(sqlite3.connect(":memory:")) as db, (
            patch.object(sync, "published_registry", return_value=("digest", rows))
        ), patch.object(sync, "source", return_value=(b"index", index)):
            db.executescript(sync.SCHEMA)
            sync.import_index(db, invalidate_changed=True)
            for table in ("documents", "original_pdfs"):
                db.executemany(f"INSERT INTO {table} VALUES (?, 'hash', ?)",
                               [(r["CodeVersion"], b"payload") for r in rows])
            rows[1]["PublishDateStr"] = "2026-01-02"
            sync.import_index(db, invalidate_changed=True)
            for table in ("documents", "original_pdfs"):
                self.assertEqual(db.execute(f"SELECT revision FROM {table}").fetchall(), [("1_1",)])
