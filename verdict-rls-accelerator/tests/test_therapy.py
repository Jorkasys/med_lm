
from contextlib import closing
from copy import deepcopy
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from fastapi.testclient import TestClient

from verdict_rls.app import create_app
from verdict_rls.catalog import ROOT, RegimenRule, Repository, read_catalog
from verdict_rls.engine import analyze
from verdict_rls.models import PatientCase
from verdict_rls.reference import Reference, SCHEMA
from verdict_rls.therapy import Interaction, extended_analysis, select_therapy, suggestions
from verdict_rls.workbench import Draft, compare_revision, graph_candidates, preview

URL = "/api/v1/analyses/extended"
BASE = read_catalog(ROOT / "data" / "versions" / "2026.12-pilot.3.json")
DIGEST = "fc53b35f9a76804c3ca6ce7580da1980f606efe9d95e36816f7f1df3eb41ab00"
THERAPY, GRAPH_DIGEST = select_therapy(BASE, DIGEST)
DEMO = json.loads((ROOT / "examples/therapy.json").read_bytes())
DRAFT = json.loads((ROOT / "examples/rule-draft.json").read_bytes())


class TherapyAcceptance(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)
        self.client = TestClient(create_app(self.path / "clinical.sqlite3", self.path / "ref.sqlite3", seed=BASE))
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def analysis(self, request=DEMO):
        response = self.client.post(URL, json=request)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def prepare_reference(self):
        quote = DRAFT["fragments"][0]["quote"]
        document = {"name": "Сахарный диабет 2 типа", "mkbs": [{"MkbCode": "E11"}], "obj": {"sections": [
            {"id": "doc_3", "title": "3. Лечение", "content": "<p>" + quote + "</p>"}]}}
        raw = json.dumps(document, ensure_ascii=False).encode()
        checksum = sha256(raw).hexdigest()
        changed = json.dumps(document | {"obj": {"sections": [
            {"id": "doc_3", "title": "3. Лечение", "content": "<p>Другой текст.</p>"}]}}).encode()
        with closing(sqlite3.connect(self.path / "ref.sqlite3")) as db, db:
            db.executescript(SCHEMA)
            db.executemany("INSERT INTO guidelines VALUES (?, ?, ?, ?, ?, ?)", [
                ("290_2", "Тестовая редакция", "тестовая редакция", 0, 1, "2024-01-01"),
                ("290_3", "Новая редакция", "новая редакция", 0, 1, "2025-01-01"),
            ])
            db.executemany("INSERT INTO documents VALUES (?, ?, ?)", [
                ("290_2", checksum, gzip.compress(raw)), ("290_3", sha256(changed).hexdigest(), gzip.compress(changed)),
            ])
        modified = deepcopy(DRAFT)
        modified["source_sha256"] = checksum
        base = BASE.model_copy(update={"sources": [source.model_copy(update={"upstream_sha256": checksum})
                                                   if source.id == "290_2" else source for source in BASE.sources]})
        return Reference(self.path / "ref.sqlite3"), base, Draft.model_validate(modified)

    def test_expanded_report_preserves_the_original_version_and_demo(self):
        payload = self.client.get("/api/v1/demo").json()
        old = self.client.post("/api/v1/analyses", json=payload).json()
        result = self.analysis(payload)
        self.assertEqual(old, result["analysis"])
        self.assertEqual(result["analysis"]["catalog_sha256"], DIGEST)
        self.assertEqual(result["therapy_sha256"], GRAPH_DIGEST)
        pinned = dict(payload, therapy_version=result["therapy_version"])
        self.assertEqual(result, self.analysis(pinned))
        self.assertEqual(self.client.post(URL, json=dict(payload, therapy_version="missing")).status_code, 404)

    def test_group_scope_deduplication_and_exact_options(self):
        report = self.analysis()
        self.assertTrue(report["medication_list_complete"])
        pair = next(item for item in report["interactions"] if item["ingredients"] == ["enalapril", "valsartan"])
        self.assertEqual(pair["state"], "supported")
        self.assertEqual(pair["medication_ids"], ["amlo-val", "enalapril", "valsartan"])
        self.assertEqual({value["evidence"][0]["source_id"] for value in pair["findings"]}, {"62_3", "290_2"})
        self.assertEqual(report["duplicates"][0]["ingredient"], "valsartan")
        metformin = next(item for item in report["graph"]["ingredients"] if item["id"] == "metformin")
        self.assertEqual(metformin["label"], "Метформин")
        options = next(item for item in report["medication_options"] if item["medication_id"] == "biguanide")
        self.assertEqual([item["product"] for item in options["exact"]], ["glucophage_500"])
        self.assertTrue(options["exact"][0]["evidence"])

    def test_unknown_ingredient_and_missing_conditions_are_distinct(self):
        patient = deepcopy(DEMO["patient"])
        patient["medications"].append({"id": "unknown", "name": "Неопознанное назначение ZYX"})
        del patient["age_years"]
        report = self.analysis({"patient": patient})
        pair = next(item for item in report["interactions"] if item["ingredients"] == ["enalapril", "valsartan"])
        self.assertEqual(pair["state"], "insufficient_data")
        self.assertIn("age_years", pair["findings"][0]["missing_fields"])
        self.assertEqual(report["unresolved_medications"], ["unknown"])
        self.assertTrue(any(item["state"] == "not_found" for item in report["interactions"]))

    def test_direction_routes_doses_conflict_and_inside_one_product(self):
        seed = THERAPY.interactions[0]
        content = dict(seed.model_dump(mode="json"), id="test.direction", pair=("amlodipine", "valsartan"),
                       diagnoses=[], direction="left_to_right", routes=("oral", "oral"),
                       minimum_daily_mg=(5, None), effect_change="increases")
        test = Interaction.model_validate(content)
        other = test.model_copy(update={"id": "test.opposite", "effect_change": "decreases"})
        patient = PatientCase.model_validate({"age_years": 68, "medications": [
            {"id": "combined", "name": "Амлодипин + валсартан", "regimen": {
              "route": "oral", "doses": [{"ingredient": "amlodipine", "amount": 5, "unit": "mg", "basis": "per_day"}]}}]})
        bundle = THERAPY.model_copy(update={"interactions": [test, other]})
        pair, = extended_analysis(patient, BASE, DIGEST, bundle, GRAPH_DIGEST).interactions
        self.assertEqual(pair.state, "conflicting_sources")
        self.assertTrue(pair.within_same_medication)
        self.assertFalse(pair.between_medications)
        self.assertEqual(pair.findings[0]["direction"], "left_to_right")
        patient.medications[0].regimen.route = None
        pair, = extended_analysis(patient, BASE, DIGEST, bundle, GRAPH_DIGEST).interactions
        self.assertEqual(pair.state, "insufficient_data")
        self.assertIn("medications.combined.regimen.route", pair.findings[0]["missing_fields"])

    def test_candidates_and_fuzzy_lookup_are_for_review_not_a_clinical_result(self):
        self.assertTrue(graph_candidates(BASE, THERAPY))
        self.assertIn("Метформин, обычное высвобождение", suggestions("metformn", BASE.products))
        payload = {"patient": {"medications": [{"id": "misspelled", "name": "metformn"}]}}
        self.assertEqual(self.analysis(payload)["unresolved_medications"], ["misspelled"])
        self.assertEqual(self.client.get("/api/v1/editor/candidates").status_code, 404)

    def test_draft_runs_updates_and_fingerprint(self):
        reference, base, draft = self.prepare_reference()
        result, candidate = preview(reference, base, draft)
        staged, _ = preview(reference, base, draft, "2026.12-test")
        self.assertTrue(result["ready_for_review"], result["trials"])
        self.assertEqual(result["draft_sha256"], staged["draft_sha256"])
        self.assertEqual(candidate.version, "draft")
        compare = compare_revision(reference, draft, "290_3")
        self.assertEqual(compare["fragments"][0]["state"], "changed_or_missing")
        with self.assertRaises(ValueError):
            preview(reference, base, draft.model_copy(update={"source_sha256": "0"*64}))

    def test_per_administration_bound_uses_actual_dose(self):
        old = next(rule for rule in BASE.rules if rule.id == "dm.metformin_dose")
        rule = old.model_copy(update={"regimen": RegimenRule(ingredient="metformin", single_mg_max=500)})
        catalogue = BASE.model_copy(update={"rules": [rule if item.id == rule.id else item for item in BASE.rules]})
        patient = PatientCase.model_validate(DRAFT["trials"][0]["patient"])
        findings = analyze(patient, catalogue, DIGEST).medications[0].findings
        self.assertTrue(any("single_mg" in item.facts.get("deviations", []) for item in findings))
        patient.medications[0].regimen.doses[0].basis = "per_day"
        findings = analyze(patient, catalogue, DIGEST).medications[0].findings
        self.assertTrue(any(item.code == "regimen_unknown" for item in findings))

    def test_catalogue_review_record_and_compatibility_after_rule_only_update(self):
        path = self.path / "catalog.sqlite3"
        repo = Repository(path)
        repo.initialize(BASE)
        candidate = BASE.model_copy(update={"version":"next"})
        digest = repo.install(candidate, review={"reviewer":"Учебная запись", "rule_id":"dm.metformin_dose"})
        loaded, _ = repo.get("next")
        self.assertNotEqual(digest, DIGEST)
        self.assertEqual(select_therapy(loaded, digest)[0].version, THERAPY.version)
        with closing(sqlite3.connect(path)) as db:
            stored, = db.execute("SELECT attestation FROM rule_reviews WHERE version='next'").fetchone()
        self.assertEqual(json.loads(stored)["rule_id"], "dm.metformin_dose")
