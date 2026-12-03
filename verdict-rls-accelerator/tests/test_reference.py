
from contextlib import closing
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from fastapi.testclient import TestClient

from verdict_rls.app import create_app
from verdict_rls.reference import SCHEMA


class ReferenceAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name)
        cls.raw = json.dumps({
            "name": "Тестовая редакция",
            "obj": {"sections": [{"id": "test", "title": "Раздел", "content": (
                '<table><tr><td colspan="2">Точный текст</td></tr></table>'
                '<script>alert(1)</script><img src="https://invalid.example/image.png" onerror="alert(1)">'
            )}]},
        }, ensure_ascii=False).encode()
        cls.pdf = b"%PDF-1.6\n%%EOF\n"
        with closing(sqlite3.connect(path / "reference.sqlite3")) as db, db:
            db.executescript(SCHEMA)
            db.executemany("INSERT INTO icd VALUES (?, ?, ?, ?)", [
                (1, None, "A00-B99", "Класс"), (2, 1, "A00", "Родитель"), (3, 2, "A00.9", "Подкод"),
            ])
            db.executemany("INSERT INTO guidelines VALUES (?, ?, ?, ?, ?, ?)", [
                ("999_2", "Тестовый ребёнок", "тестовый ребенок", 0, 2, "2024-01-01T00:00:00"),
                ("999_1", "Тестовый архив", "тестовый архив", 4, 2, "2023-01-01T00:00:00"),
            ])
            db.executemany("INSERT INTO mapping VALUES (?, ?, ?)", [("999_2", 3, "A00.9"), ("999_1", 2, "A00")])
            db.execute("INSERT INTO documents VALUES (?, ?, ?)", ("999_2", sha256(cls.raw).hexdigest(), gzip.compress(cls.raw)))
            db.execute("INSERT INTO original_pdfs VALUES (?, ?, ?)", ("999_2", sha256(cls.pdf).hexdigest(), cls.pdf))
        cls.client = TestClient(create_app(path / "catalog.sqlite3", path / "reference.sqlite3"))
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.temp.cleanup()

    def find(self, query, scope="active", **parameters):
        response = self.client.get("/api/v1/reference/guidelines", params={"query": query, "scope": scope, **parameters})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_title_icd_subtree_and_archive_are_searchable(self):
        for query in ("ребёнок", "ребенок", "A00", "A00-B99", "А00.9", "999_2"):
            with self.subTest(query=query):
                item, = self.find(query)["items"]
                self.assertEqual(item["revision"], "999_2")
                self.assertTrue(item["offline"])
                self.assertTrue(item["offline_pdf"])
                self.assertFalse(item["analysis_coverage"])
        combined = self.find("A00.9", "all", limit=1, offset=1)
        self.assertEqual(combined["total"], 2)
        self.assertEqual(combined["items"][0]["revision"], "999_1")
        self.assertEqual(self.find("X99")["total"], 0)

    def test_original_and_offline_reader(self):
        original = self.client.get("/api/v1/reference/guidelines/999_2/document")
        self.assertEqual(original.content, self.raw)
        self.assertEqual(original.headers["ETag"].strip('"'), sha256(self.raw).hexdigest())
        page = self.client.get("/guidelines/999_2")
        self.assertEqual(page.status_code, 200)
        self.assertIn('<td colspan="2">Точный текст</td>', page.text)
        self.assertNotIn("alert", page.text)
        self.assertNotIn("invalid.example", page.text)
        pdf = self.client.get("/api/v1/reference/guidelines/999_2/pdf")
        self.assertEqual(pdf.content, self.pdf)
        self.assertIn("application/pdf", pdf.headers["Content-Type"])
        self.assertIn("Открыть оригинал PDF", page.text)
        self.assertIn("default-src 'none'", page.headers["Content-Security-Policy"])
        self.assertEqual(self.client.get("/guidelines/999_1").status_code, 404)

    def test_status_and_classifier(self):
        status = self.client.get("/api/v1/reference/summary").json()
        self.assertEqual((status["active"], status["archive"], status["active_texts"], status["archive_texts"]), (1, 1, 1, 0))
        root, = self.client.get("/api/v1/reference/icd").json()
        self.assertEqual(root["code"], "A00-B99")
        child, = self.client.get("/api/v1/reference/icd", params={"parent_id": root["id"]}).json()
        self.assertEqual(child["code"], "A00")
