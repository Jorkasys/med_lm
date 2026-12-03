
"""Preview or stage a reviewed draft. Use the existing catalog CLI to activate it."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from verdict_rls.catalog import ROOT, Repository, read_catalog
from verdict_rls.reference import Reference
from verdict_rls.workbench import Draft, Review, preview


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("draft", type=Path)
    parser.add_argument("--version", help="Target version name for the staged catalogue")
    parser.add_argument("--review", type=Path, help="Local reviewer attestation with the displayed draft digest")
    parser.add_argument("--db", type=Path, default=Path(os.getenv("VERDICT_DB", ROOT / ".verdict" / "catalog.sqlite3")))
    parser.add_argument("--reference-db", type=Path, default=Path(os.getenv("VERDICT_REFERENCE_DB", ROOT / ".verdict" / "reference.sqlite3")))
    args = parser.parse_args()
    draft = Draft.model_validate_json(args.draft.read_bytes())
    repo = Repository(args.db)
    repo.initialize(read_catalog(ROOT / "data" / "catalog.json"))
    base, _ = repo.get(draft.catalog_version)
    result, candidate = preview(Reference(args.reference_db), base, draft, args.version)
    output = dict(result, rule=result["rule"].model_dump(mode="json"),
                  evidence=[item.model_dump(mode="json") for item in result["evidence"]])
    if args.review:
        if not args.version:
            parser.error("--review требует указать --version")
        review = Review.model_validate_json(args.review.read_bytes())
        if not result["ready_for_review"] or review.draft_sha256 != result["draft_sha256"]:
            parser.error("Нужны прошедшие сценарии и подтверждение для точного хеша черновика")
        output["staged"] = candidate.version
        output["catalog_sha256"] = repo.install(candidate, review=review.model_dump(mode="json") |
                                                {"rule_id": result["rule"].id})
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
