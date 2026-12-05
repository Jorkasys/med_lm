"""Build the next offline snapshot, then publish it in one SQLite transaction."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import sys

from sync_reference import SCHEMA, download, fetch_document, fetch_pdf, import_index


def now():
    return datetime.now(timezone.utc)


def write_status(path, **values):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(values, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def publish(path, candidate, *, complete=True):
    with closing(sqlite3.connect(path, timeout=60)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        db.execute("ATTACH DATABASE ? AS incoming", (str(candidate),))
        with db:
            # Keep withdrawn editions addressable for historical reports.
            db.execute("UPDATE guidelines SET status=4")
            db.execute("DELETE FROM mapping WHERE revision IN (SELECT revision FROM incoming.guidelines)")
            db.execute("DELETE FROM icd")
            db.execute("INSERT INTO icd SELECT * FROM incoming.icd")
            for table in ("guidelines", "mapping", "metadata"):
                db.execute(f"INSERT OR REPLACE INTO {table} SELECT * FROM incoming.{table}")
            if complete:
                db.execute("INSERT OR REPLACE INTO metadata VALUES (?, ?)", ("last_complete_at", now().isoformat()))
            for table in ("documents", "original_pdfs"):
                db.execute(f"""INSERT OR REPLACE INTO {table}
                    SELECT i.* FROM incoming.{table} i LEFT JOIN main.{table} d USING (revision)
                    WHERE d.sha256 IS NULL OR d.sha256 != i.sha256""")


def update(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    state = path.with_suffix(".sync.json")
    candidate = path.with_suffix(".incoming.sqlite3")
    with closing(sqlite3.connect(path.with_suffix(".lock.sqlite3"), timeout=0)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            if error.sqlite_errorcode == sqlite3.SQLITE_BUSY:
                return
            raise
        if state.exists():
            previous = json.loads(state.read_text(encoding="utf-8"))
            if path.exists() and previous["phase"] in {"ready", "partial_pdf"} and (
                now() - datetime.fromisoformat(previous["at"]) < timedelta(days=1)
            ):
                return
        started = now().isoformat()

        def report(phase, **details):
            write_status(state, phase=phase, at=started, **details)

        try:
            report("index")
            with closing(sqlite3.connect(candidate, timeout=30)) as db:
                db.execute("PRAGMA journal_mode=WAL")
                if path.exists() and not db.execute("SELECT 1 FROM sqlite_master WHERE name='metadata'").fetchone():
                    with closing(sqlite3.connect(path)) as current:
                        current.backup(db)
                db.executescript(SCHEMA)
                import_index(db, invalidate_changed=True)
                if not path.exists():
                    publish(path, candidate, complete=False)
                unavailable_pdfs = {}
                for table, fetch in (("documents", fetch_document), ("original_pdfs", fetch_pdf)):
                    def progress(done, total, failures):
                        report(table, done=done, total=total, errors=failures)
                    if download(db, 4, False, "all", table, fetch, progress, unavailable_pdfs):
                        raise ValueError(f"Incomplete download: {table}")
                with db:
                    db.execute("INSERT OR REPLACE INTO metadata VALUES (?, ?)",
                               ("unavailable_pdfs_json", json.dumps(unavailable_pdfs, sort_keys=True)))
            report("publishing")
            publish(path, candidate, complete=not unavailable_pdfs)
            write_status(state, phase="partial_pdf" if unavailable_pdfs else "ready",
                         at=now().isoformat(), unavailable_pdfs=sorted(unavailable_pdfs))
        except Exception as error:
            report("failed", error=str(error))
            raise


if __name__ == "__main__":
    update(Path(sys.argv[1]).resolve())
