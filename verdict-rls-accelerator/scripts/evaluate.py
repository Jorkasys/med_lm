"""Evaluate a held-out JSONL set against an installed catalogue version."""
import argparse
import json
import math
import os
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verdict_rls.catalog import ROOT, Repository, read_catalog
from verdict_rls.engine import analyze
from verdict_rls.models import PatientCase


def proportion(numerator, denominator):
    if not denominator:
        return {"n": numerator, "total": denominator, "estimate": None, "wilson_95": None}
    p = numerator / denominator
    z = 1.959964
    center = p + z * z / (2 * denominator)
    radius = z * math.sqrt((p * (1 - p) + z * z / (4 * denominator)) / denominator)
    scale = 1 + z * z / denominator
    return {"n": numerator, "total": denominator, "estimate": p,
            "wilson_95": [max(0, (center - radius) / scale), min(1, (center + radius) / scale)]}


def case_latency(samples):
    ordered = sorted(samples)
    return {"n": len(ordered), "p50_ms": round(median(ordered), 2),
            "p95_ms": round(ordered[math.ceil(0.95 * len(ordered)) - 1], 2),
            "max_ms": round(ordered[-1], 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", type=Path)
    parser.add_argument("--catalog-version")
    parser.add_argument("--db", default=os.environ.get("VERDICT_DB", ROOT / ".verdict" / "catalog.sqlite3"))
    args = parser.parse_args()
    repository = Repository(args.db)
    repository.initialize(read_catalog(ROOT / "data/catalog.json"))
    catalog, digest = repository.get(args.catalog_version)
    trials = labeled = answered = errors = positives = hits = false_gaps = 0
    citations_with_support = findings_total = 0
    seen = set()
    latency = []
    with args.labels.open(encoding="utf-8-sig") as file:
        for line in file:
            item = json.loads(line)
            patient = PatientCase.model_validate(item["patient"])
            if not patient.case_id or patient.case_id in seen:
                parser.error("Каждый случай должен содержать собственный уникальный case_id")
            seen.add(patient.case_id)
            expected = item["verdicts"]
            expected_gaps = set(item["gap_rule_ids"])
            if set(expected) != {row.id for row in patient.medications or []} or any(
                label not in {"conforms", "deviates", "undetermined"} for label in expected.values()
            ):
                parser.error(f"Укажите один экспертный вердикт для каждого назначения в {patient.case_id}")
            if not expected_gaps <= {rule.id for rule in catalog.rules if rule.kind == "recommend"}:
                parser.error(f"Неизвестный идентификатор пропуска в {patient.case_id}")
            start = perf_counter()
            result = analyze(patient, catalog, digest)
            latency.append((perf_counter() - start) * 1000)
            trials += 1
            for row in result.medications:
                labeled += 1
                answered += row.verdict != "undetermined"
                errors += row.verdict != "undetermined" and row.verdict != expected[row.id]
            predicted = {rule for finding in result.gaps for rule in finding.rule_ids}
            positives += len(expected_gaps)
            hits += len(predicted & expected_gaps)
            false_gaps += len(predicted - expected_gaps)
            findings = result.gaps + result.lifestyle + result.conflicts + [
                finding for row in result.medications for finding in row.findings if finding.rule_ids
            ]
            findings_total += len(findings)
            citations_with_support += sum(bool(finding.evidence) for finding in findings)
    if not trials:
        parser.error("Пустая выборка")
    print(json.dumps({
        "catalog_version": catalog.version, "sha256": digest, "cases": trials,
        "error_among_determinate": proportion(errors, answered),
        "coverage": proportion(answered, labeled),
        "gap_recall": proportion(hits, positives),
        "gap_precision": proportion(hits, hits + false_gaps),
        "evidence_presence": proportion(citations_with_support, findings_total),
        "engine_latency": case_latency(latency),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
