
"""Check and install an evidence-linked graph from authorized local source copies."""
import argparse
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from verdict_rls.catalog import ROOT, Repository, read_catalog
from verdict_rls.reference import Reference
from verdict_rls.therapy import compatibility_signature, read_therapy, stage_files, therapy_directory, verified_sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "install"))
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--sources-dir", type=Path, help="Local authorized originals for external instructions and RLS")
    parser.add_argument("--catalog-version")
    parser.add_argument("--db", type=Path, default=Path(os.getenv("VERDICT_DB", ROOT / ".verdict" / "catalog.sqlite3")))
    parser.add_argument("--reference-db", type=Path, default=Path(os.getenv("VERDICT_REFERENCE_DB", ROOT / ".verdict" / "reference.sqlite3")))
    args = parser.parse_args()
    bundle, digest = read_therapy(args.catalog)
    repository = Repository(args.db)
    repository.initialize(read_catalog(ROOT / "data" / "catalog.json"))
    base, base_sha = repository.get(args.catalog_version)
    if base_sha != bundle.compatible_sha256:
        parser.error("Хеш основного каталога расходится с заявленной версией")
    if bundle.compatibility_sha256 and bundle.compatibility_sha256 != compatibility_signature(base, bundle):
        parser.error("Хеш справочных зависимостей расходится")
    bundle.validate_catalog(base)
    verified_sources(bundle, Reference(args.reference_db), args.sources_dir)
    if args.action == "install":
        target = therapy_directory() / f"{bundle.version}.json"
        for path in stage_files():
            if path.stem == bundle.version and read_therapy(path)[1] != digest:
                parser.error("Этот идентификатор версии уже занят")
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_file():
            descriptor, path = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
            try:
                with os.fdopen(descriptor, "wb") as stream:
                    stream.write(args.catalog.read_bytes())
                # A non-replacing hard link makes publication atomic and prevents concurrent overwrites.
                os.link(path, target)
            finally:
                Path(path).unlink(missing_ok=True)
        print(target)
    print(bundle.version, digest)


if __name__ == "__main__":
    main()
