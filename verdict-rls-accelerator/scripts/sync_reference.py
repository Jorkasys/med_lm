
"""Download published clinical recommendations and the ICD-10 index from Minzdrav."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verdict_rls.reference import SCHEMA, normalize_code, search_key

BASE = "https://apicr.minzdrav.gov.ru/api.ashx"
ROOT = Path(__file__).resolve().parents[1]
PUBLISHED = {0, 4}


def source(operation, payload=None, binary=False, **parameters):
    url = BASE + "?" + urlencode({"op": operation, **parameters})
    data = json.dumps(payload).encode() if payload is not None else None
    accept = "application/pdf" if binary else "application/json"
    request = Request(url, data=data, headers={"Accept": accept, "Content-Type": "application/json"})
    for delay in (1, 3, 0):
        try:
            with urlopen(request, timeout=24) as response:
                raw = response.read()
            return raw if binary else (raw, json.loads(raw))
        except (URLError, TimeoutError, OSError, ValueError) as error:
            if not delay or isinstance(error, HTTPError) and error.code in {400, 401, 403, 404}:
                raise
            time.sleep(delay)


def published_registry():
    combined = []
    page = 1
    total = None
    while total is None or len(combined) < total:
        _, response = source("GetJsonClinrecsFilterV2", {
            "filters": [], "sortOption": {"fieldName": "codeversion", "sortType": 1},
            "pageSize": 3000, "currentPage": page, "useANDoperator": True, "columns": [],
        })
        rows = response["Data"]
        expected = response["TotalRecords"]
        if not rows or (total is not None and total != expected):
            raise ValueError("The Rubricator list changed during pagination")
        combined.extend(rows)
        total = expected
        page += 1
    if len(combined) != total or len({row["Id"] for row in combined}) != total:
        raise ValueError("The Rubricator list is incomplete or contains duplicate row IDs")
    raw = json.dumps(combined, ensure_ascii=False, sort_keys=True).encode()
    records = [row for row in combined if row["Status"] in PUBLISHED and row["NPC_approved"] is True
               and row["PublishDateStr"]]
    if not records or len({row["CodeVersion"] for row in records}) != len(records):
        raise ValueError("The published list is empty or contains duplicate revisions")
    return sha256(raw).hexdigest(), records


def import_index(db, *, invalidate_changed=False):
    registry_sha, registry = published_registry()
    raw, icd = source("GetMkbRefList")
    if not icd or len({row["Id"] for row in icd}) != len(icd):
        raise ValueError("The ICD-10 index is empty or contains duplicate IDs")
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS fingerprints (revision TEXT PRIMARY KEY, digest TEXT)")
        db.execute("DELETE FROM mapping")
        db.execute("DELETE FROM guidelines")
        db.execute("DELETE FROM icd")
        db.executemany("INSERT INTO icd VALUES (?, ?, ?, ?)", (
            (row["Id"], row["ParentId"], normalize_code(row["Code"]), row["Name"]) for row in icd
        ))
        for row in registry:
            revision = row["CodeVersion"]
            if not re.fullmatch(r"\d+_\d+", revision):
                raise ValueError(f"Unexpected revision ID: {revision}")
            fingerprint = sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
            previous = db.execute("SELECT digest FROM fingerprints WHERE revision=?", (revision,)).fetchone()
            if invalidate_changed and previous and previous[0] != fingerprint:
                db.execute("DELETE FROM documents WHERE revision=?", (revision,))
                db.execute("DELETE FROM original_pdfs WHERE revision=?", (revision,))
            db.execute("INSERT OR REPLACE INTO fingerprints VALUES (?, ?)", (revision, fingerprint))
            db.execute("INSERT INTO guidelines VALUES (?, ?, ?, ?, ?, ?)", (
                revision, row["Name"].strip(), search_key(row["Name"]), row["Status"],
                row["AgeCategory"], row["PublishDateStr"],
            ))
            db.executemany("INSERT INTO mapping VALUES (?, ?, ?)", (
                (revision, item_id, code) for item_id, code in {
                    item["MkbId"]: normalize_code(item["MkbCode"]) for item in row["Mkbs"] or []
                }.items()
            ))
        db.executemany("INSERT OR REPLACE INTO metadata VALUES (?, ?)", (
            ("registry_sha256", registry_sha), ("icd_sha256", sha256(raw).hexdigest()),
            ("updated_at", datetime.now(timezone.utc).isoformat(timespec="seconds")),
        ))
    print(f"Registry: {len(registry)} published revisions, ICD-10: {len(icd)} entries", flush=True)


def fetch_document(revision):
    try:
        raw, document = source("GetClinrec2", id=revision)
        if (document["id"] != revision or document["NPC_approved"] is not True
                or not any(section.get("content") or section.get("data")
                           for section in document["obj"]["sections"])):
            raise ValueError("Unverified or empty source")
        return revision, sha256(raw).hexdigest(), gzip.compress(raw, compresslevel=3, mtime=0)
    finally:
        time.sleep(0.35)


class UnavailableSourcePDF(ValueError):
    """The upstream response contains no complete PDF file."""


def fetch_pdf(revision):
    try:
        try:
            raw = source("GetClinrecPdf", id=revision, binary=True)
        except HTTPError as error:
            if error.code not in {404, 410, 500}:
                raise
            raise UnavailableSourcePDF(f"PDF endpoint returned HTTP {error.code}") from error
        if not raw.startswith(b"%PDF-") or b"%%EOF" not in raw[-4096:]:
            raise UnavailableSourcePDF("The Rubricator did not return a complete PDF")
        return revision, sha256(raw).hexdigest(), raw
    finally:
        time.sleep(0.35)


def download(db, workers, refresh, scope, table, fetch, progress=None, unavailable_pdfs=None):
    query = "SELECT revision FROM guidelines g"
    clauses = []
    if not refresh:
        clauses.append(f"NOT EXISTS (SELECT 1 FROM {table} d WHERE d.revision=g.revision)")
    if scope == "active":
        clauses.append("status=0")
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    revisions = [row[0] for row in db.execute(query + " ORDER BY status, published DESC, revision")]
    if progress:
        progress(0, len(revisions), 0)
    failures = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        tasks = {pool.submit(fetch, revision): revision for revision in revisions}
        for done, task in enumerate(as_completed(tasks), 1):
            try:
                document = task.result()
            except UnavailableSourcePDF as error:
                if unavailable_pdfs is None:
                    failures += 1
                else:
                    unavailable_pdfs[tasks[task]] = str(error)
                print(f"{tasks[task]}: {error}", flush=True)
            except Exception as error:
                failures += 1
                print(f"{tasks[task]}: {type(error).__name__}: {error}", flush=True)
            else:
                with db:
                    db.execute(f"INSERT OR REPLACE INTO {table} VALUES (?, ?, ?)", document)
            if done % 25 == 0 or done == len(revisions):
                if progress:
                    progress(done, len(revisions), failures)
                print(f"{table}: {done}/{len(revisions)} processed. Errors: {failures}", flush=True)
    return bool(failures)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / ".verdict" / "reference.sqlite3")
    parser.add_argument("--workers", type=int, choices=range(1, 7), default=4)
    parser.add_argument("--format", choices=("both", "json", "pdf"), default="both")
    parser.add_argument("--scope", choices=("all", "active"), default="all")
    parser.add_argument("--metadata-only", action="store_true")
    parser.add_argument("--resume", action="store_true", help="Continue from the already downloaded registry")
    parser.add_argument("--refresh-texts", action="store_true", help="Fetch texts again even if already present")
    args = parser.parse_args()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(args.db, timeout=30)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        if not args.resume:
            import_index(db)
        elif not db.execute("SELECT 1 FROM metadata WHERE key='registry_sha256'").fetchone():
            parser.error("--resume requires an imported registry")
        if args.metadata_only:
            return 0
        failures = False
        for key, table, fetch in (("json", "documents", fetch_document), ("pdf", "original_pdfs", fetch_pdf)):
            if args.format in {"both", key}:
                failures |= download(db, args.workers, args.refresh_texts, args.scope, table, fetch)
        return failures


if __name__ == "__main__":
    raise SystemExit(main())
