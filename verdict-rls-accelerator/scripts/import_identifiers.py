"""Merge a reviewed ЕСКЛП/РЛС crosswalk into a new candidate catalogue."""
import argparse
import csv
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verdict_rls.catalog import Catalog, IdentifierMapping, read_catalog

COLUMNS = {"system", "code", "product", "source"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("crosswalk", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--dictionary-version", required=True)
    args = parser.parse_args()
    base = read_catalog(args.catalog)
    if base.version == args.version or base.dictionary_version == args.dictionary_version:
        parser.error("Укажите новые версии для базы и справочника")
    mappings = {(row.system, row.code, row.product): row for row in base.identifiers}
    with args.crosswalk.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if set(reader.fieldnames or []) != COLUMNS:
            parser.error("Столбцы CSV: system,code,product,source")
        for record in reader:
            row = IdentifierMapping.model_validate(record)
            mappings[row.system, row.code, row.product] = row
    if not mappings:
        parser.error("Таблица не содержит сопоставлений")
    data = base.model_dump(mode="json")
    data.update(version=args.version, dictionary_version=args.dictionary_version, clinical_review="prototype",
                identifiers=[row.model_dump() for row in mappings.values()])
    validated = Catalog.model_validate(data)
    args.output.write_text(json.dumps(validated.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")


if __name__ == "__main__":
    main()
