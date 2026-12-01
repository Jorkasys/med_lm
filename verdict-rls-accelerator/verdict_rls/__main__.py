import argparse
import json
import os

from .catalog import ROOT, Repository, read_catalog


def main():
    parser = argparse.ArgumentParser(description="Управление версиями базы ВЕРДИКТ")
    parser.add_argument("--db", default=os.environ.get("VERDICT_DB", ROOT / ".verdict" / "catalog.sqlite3"))
    commands = parser.add_subparsers(dest="command", required=True)
    stage = commands.add_parser("stage")
    stage.add_argument("catalog")
    diff = commands.add_parser("diff")
    diff.add_argument("old")
    diff.add_argument("new")
    activate = commands.add_parser("activate")
    activate.add_argument("version")
    activate.add_argument("sha256")
    commands.add_parser("status")
    args = parser.parse_args()
    repository = Repository(args.db)
    repository.initialize(read_catalog(ROOT / "data" / "catalog.json"))
    if args.command == "stage":
        print(repository.install(read_catalog(args.catalog)))
    elif args.command == "diff":
        print(json.dumps(repository.diff(args.old, args.new), ensure_ascii=False))
    elif args.command == "activate":
        repository.activate(args.version, args.sha256)
    else:
        catalog, digest = repository.get()
        print(catalog.version, digest)


if __name__ == "__main__":
    main()
