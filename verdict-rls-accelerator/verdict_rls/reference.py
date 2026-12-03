
"""Offline reference documents and the Rubricator's ICD-10 index."""
from contextlib import closing, contextmanager
import gzip
import json
from pathlib import Path
import re
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS icd (
    id INTEGER PRIMARY KEY, parent_id INTEGER, code TEXT NOT NULL, name TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS icd_parent ON icd (parent_id);
CREATE INDEX IF NOT EXISTS icd_code ON icd (code);
CREATE TABLE IF NOT EXISTS guidelines (
    revision TEXT PRIMARY KEY, title TEXT NOT NULL, search_title TEXT NOT NULL,
    status INTEGER NOT NULL, age INTEGER NOT NULL, published TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mapping (
    revision TEXT NOT NULL REFERENCES guidelines (revision),
    icd_id INTEGER NOT NULL, code TEXT NOT NULL, PRIMARY KEY (revision, icd_id)
);
CREATE INDEX IF NOT EXISTS mapping_code ON mapping (code, revision);
CREATE TABLE IF NOT EXISTS documents (
    revision TEXT PRIMARY KEY, sha256 TEXT NOT NULL, payload BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS original_pdfs (
    revision TEXT PRIMARY KEY, sha256 TEXT NOT NULL, payload BLOB NOT NULL
);
"""

ICD_TRANSLATION = str.maketrans("АВСЕНКМОРТХУ", "ABCEHKMOPTXY")


def normalize_code(value):
    return value.strip().upper().translate(ICD_TRANSLATION).replace("–", "-").replace("—", "-")


def search_key(value):
    return " ".join(value.casefold().replace("ё", "е").split())


class Reference:
    def __init__(self, path):
        self.path = Path(path).resolve()

    @contextmanager
    def read(self):
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            yield db

    def summary(self):
        blank = {"updated_at": None, "registry_sha256": None, "icd_sha256": None, "icd_entries": 0,
                 "active": 0, "archive": 0, "active_texts": 0, "archive_texts": 0,
                 "active_pdfs": 0, "archive_pdfs": 0}
        if not self.path.is_file():
            return blank
        with self.read() as db:
            data = dict(db.execute("SELECT key, value FROM metadata"))
            for status, label in ((0, "active"), (4, "archive")):
                count, texts, pdfs = db.execute(
                    """SELECT count(*), count(d.revision), count(p.revision) FROM guidelines g
                       LEFT JOIN documents d USING (revision) LEFT JOIN original_pdfs p USING (revision) WHERE g.status=?""",
                    (status,),
                ).fetchone()
                blank[label] = count
                blank[label + "_texts"] = texts
                blank[label + "_pdfs"] = pdfs
            data["icd_entries"] = db.execute("SELECT count(*) FROM icd").fetchone()[0]
            return blank | data

    def search(self, query, scope, limit, offset):
        result = {"total": 0, "items": []}
        if not self.path.is_file():
            return result
        terms = search_key(query)
        code = normalize_code(query).replace(",", ".")
        with self.read() as db:
            clauses = []
            parameters = []
            if scope != "all":
                clauses.append("g.status=?")
                parameters.append(0 if scope == "active" else 4)
            if re.fullmatch(r"[A-Z]\d{2}(?:\.[A-Z0-9]{1,4})?(?:-[A-Z]\d{2})?", code):
                clauses.append("""EXISTS (
                    WITH RECURSIVE descendants(id) AS (
                        SELECT id FROM icd WHERE code=?
                        UNION SELECT i.id FROM icd i JOIN descendants x ON i.parent_id=x.id
                    ),
                    parents(id, parent_id) AS (
                        SELECT id,parent_id FROM icd WHERE code=?
                        UNION SELECT i.id,i.parent_id FROM icd i JOIN parents p ON i.id=p.parent_id
                    )
                    SELECT 1 FROM mapping m WHERE m.revision=g.revision AND (
                        m.code=? OR m.icd_id IN (SELECT id FROM descendants) OR
                        m.icd_id IN (SELECT id FROM parents)
                    )
                )""")
                parameters.extend((code, code, code))
            elif terms:
                for word in terms.split():
                    clauses.append("(instr(g.search_title, ?) OR instr(g.revision, ?))")
                    parameters.extend((word, word))
            where = " WHERE " + " AND ".join(clauses) if clauses else ""
            result["total"] = db.execute("SELECT count(*) FROM guidelines g" + where, parameters).fetchone()[0]
            rows = db.execute(
                """SELECT g.revision,g.title,g.status,g.age,g.published,d.sha256 IS NOT NULL AS offline,p.sha256 IS NOT NULL AS offline_pdf
                   FROM guidelines g LEFT JOIN documents d USING (revision) LEFT JOIN original_pdfs p USING (revision)""" + where +
                " ORDER BY g.status, g.published DESC, g.revision LIMIT ? OFFSET ?", (*parameters, limit, offset)
            )
            for row in rows:
                item = dict(row)
                item["offline"] = bool(item["offline"])
                item["offline_pdf"] = bool(item["offline_pdf"])
                item["icd10"] = [entry[0] for entry in db.execute(
                    "SELECT DISTINCT code FROM mapping WHERE revision=? ORDER BY code", (row["revision"],)
                )]
                result["items"].append(item)
            return result

    def icd(self, parent_id):
        if not self.path.is_file():
            return []
        with self.read() as db:
            rows = db.execute(
                """SELECT i.id, i.code, i.name, EXISTS (
                       SELECT 1 FROM icd child WHERE child.parent_id=i.id
                   ) AS has_children FROM icd i WHERE i.parent_id IS ? ORDER BY i.id""", (parent_id,)
            )
            return [dict(row) for row in rows]

    def document(self, revision):
        if not self.path.is_file():
            return None
        with self.read() as db:
            row = db.execute(
                "SELECT d.sha256, d.payload, g.status FROM documents d JOIN guidelines g USING (revision) WHERE d.revision=?",
                (revision,),
            ).fetchone()
        if row is None:
            return None
        return row["sha256"], gzip.decompress(row["payload"]), row["status"]

    def pdf(self, revision):
        if not self.path.is_file():
            return None
        with self.read() as db:
            row = db.execute(
                "SELECT p.sha256, p.payload FROM original_pdfs p JOIN guidelines g USING (revision) WHERE p.revision=?",
                (revision,),
            ).fetchone()
        return (row["sha256"], row["payload"]) if row is not None else None

    def has_pdf(self, revision):
        with self.read() as db:
            return db.execute("SELECT 1 FROM original_pdfs WHERE revision=?", (revision,)).fetchone() is not None

    def sections(self, revision):
        resource = self.document(revision)
        if resource is None:
            return None
        sha256, raw, status = resource
        document = json.loads(raw)
        sections = document["obj"]["sections"]
        return sha256, document["name"], sections, status
