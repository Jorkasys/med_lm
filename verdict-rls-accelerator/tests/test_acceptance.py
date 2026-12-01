from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from verdict_rls.app import create_app
from verdict_rls.catalog import Catalog, Repository, ROOT, read_catalog

DEMO = json.loads((ROOT / "examples/patient.json").read_bytes())
DMT = json.loads((ROOT / "examples/dmt.json").read_bytes())
URL = "/api/v1/analyses"


def observation(code, value, unit, measured="2026-11-29"):
    return {"code": code, "value": value, "unit": unit, "measured_on": measured}


def dose(amount, unit="mg", basis="per_day", frequency=None, ingredient=None):
    return {"doses": [{"amount": amount, "unit": unit, "basis": basis, "ingredient": ingredient}],
            "administrations_per_day": frequency}


def prescription(name, regimen=None, **extra):
    return {"id": "test-rx", "name": name, "regimen": regimen, **extra}


def verdicts(report):
    return [item["verdict"] for item in report["medications"]]


def rules(report, section):
    return {rule for item in report[section] for rule in item["rule_ids"]}


def reason(report, index=0):
    return {finding["code"] for finding in report["medications"][index]["findings"]}


class Acceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.temp.name) / "catalog.sqlite3"
        cls.client = TestClient(create_app(cls.db))
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.temp.cleanup()

    def setUp(self):
        self.payload = deepcopy(DEMO)
        self.patient = self.payload["patient"]

    def run_analysis(self):
        response = self.client.post(URL, json=self.payload)
        self.assertEqual(200, response.status_code, response.text)
        return response.json()

    def set_drugs(self, *rows):
        self.patient["medications"] = list(rows)

    def set_renal(self, value, unit="mL/min/1.73m2", measured="2026-11-29"):
        self.patient["observations"] = [row for row in self.patient["observations"] if row["code"] != "egfr"]
        if value is not None:
            self.patient["observations"].append(observation("egfr", value, unit, measured))

    def add_hf(self):
        self.patient["diagnoses"].append({"icd10": "I50.9"})
        self.patient["observations"].append(observation("lvef", 38, "%"))
        self.patient["context"].update(symptomatic_hf=True, confirmed_hf=True,
                                       stable_chronic_care=True, sglt2_contraindications_reviewed_absent=True)

    def test_01_demo_three_verdicts(self):
        report = self.run_analysis()
        self.assertEqual(["conforms", "deviates", "undetermined"], verdicts(report))
        self.assertIn("no_basis_in_reviewed_sections", reason(report, 2))

    def test_02_citations_link_to_frozen_passages(self):
        report = self.run_analysis()
        for check in report["checks"]:
            self.assertTrue(check["evidence"])
            for source in check["evidence"]:
                document = self.client.get("/api/v1/sources/" + source["source_id"],
                                           params={"version": report["catalog_version"]}).json()
                self.assertEqual(document["upstream_sha256"], source["snapshot_sha256"])
                self.assertTrue(any(source["quote"] in fragment["text"] for fragment in document["passages"]))

    def test_03_supported_fixed_combination(self):
        row = self.run_analysis()["medications"][0]
        self.assertEqual({"amlodipine", "valsartan"}, set(row["ingredients"]))
        self.assertEqual("conforms", row["verdict"])

    def test_04_alternative_with_two_products(self):
        self.set_drugs(prescription("Лозартан"), {**prescription("Индапамид"), "id": "rx-other"})
        report = self.run_analysis()
        self.assertEqual(["conforms", "conforms"], verdicts(report))
        self.assertNotIn("ah.start_combo", rules(report, "gaps"))

    def test_05_complete_empty_therapy(self):
        self.set_drugs()
        self.assertEqual({"ah.start_combo", "dm.metformin"}, rules(self.run_analysis(), "gaps"))

    def test_06_omitted_therapy(self):
        self.patient.pop("medications")
        report = self.run_analysis()
        self.assertEqual([], report["gaps"])
        self.assertIn("incomplete_medications", {f["code"] for f in report["missing_data"]})

    def test_07_partial_therapy(self):
        self.patient["medication_list_complete"] = False
        self.set_drugs()
        report = self.run_analysis()
        self.assertEqual([], report["gaps"])
        self.assertIn("dm.metformin", rules(report, "missing_data"))

    def test_08_optional_therapy_does_not_create_gap(self):
        self.patient["context"]["initiating_glucose_lowering"] = True
        self.set_drugs()
        self.assertNotIn("dm.metformin_start", rules(self.run_analysis(), "gaps"))

    def test_09_consider_or_routine_repeat(self):
        self.set_drugs(prescription("Глюкофаж Лонг", dose(1, "g")))
        self.patient["context"]["initiating_glucose_lowering"] = True
        report = self.run_analysis()
        self.assertEqual(["conforms"], verdicts(report))
        self.assertIn("regimen_conforms", reason(report))

    def test_10_daily_dose_is_not_multiplied(self):
        self.set_drugs(prescription("Глюкофаж", dose(1000, frequency=2)))
        self.assertIn("regimen_conforms", reason(self.run_analysis()))

    def test_11_per_dose_is_multiplied(self):
        self.set_drugs(prescription("Глюкофаж", dose(600, basis="per_dose", frequency=2)))
        report = self.run_analysis()
        item = next(f for f in report["medications"][0]["findings"] if f["code"] == "regimen_deviation")
        self.assertEqual("1200", item["facts"]["daily_mg"])

    def test_12_missing_frequency(self):
        self.set_drugs(prescription("Глюкофаж", dose(500, basis="per_dose")))
        self.assertIn("regimen_unknown", reason(self.run_analysis()))

    def test_13_unknown_unit(self):
        self.set_drugs(prescription("Глюкофаж", dose(2, "tablets")))
        report = self.run_analysis()
        self.assertEqual(["undetermined"], verdicts(report))
        self.assertIn("regimen_unknown", reason(report))

    def test_14_ambiguous_brand_or_form(self):
        self.set_drugs(prescription("Метформин", dose(1000)))
        self.assertEqual("ambiguous", self.run_analysis()["medications"][0]["resolution"])

    def test_15_fuzzy_result_is_candidate_only(self):
        self.set_drugs(prescription("Амладепин"))
        row = self.run_analysis()["medications"][0]
        self.assertEqual("unknown", row["resolution"])
        self.assertIn("Амлодипин", row["candidates"])

    def test_16_unknown_identifier_overrides_name(self):
        self.set_drugs(prescription("Валсартан", rls_substance_id=999999))
        self.assertIn("unmapped_identifier", reason(self.run_analysis()))

    def test_17_unknown_diagnosis_is_visible(self):
        self.patient["diagnoses"].append({"icd10": "M54.5"})
        report = self.run_analysis()
        self.assertEqual(["M54.5"], report["unsupported_diagnoses"])
        finding = next(f for f in report["medications"][2]["findings"] if f["code"] == "no_basis_in_reviewed_sections")
        self.assertFalse(finding["facts"]["full_guidelines_reviewed"])
        self.assertTrue(finding["evidence"])

    def test_18_lifestyle_completion_and_separation(self):
        self.patient["lifestyle_completed"] = ["dm.nutrition"]
        result = {item["rule_ids"][0]: item["completed"] for item in self.run_analysis()["lifestyle"]}
        self.assertIs(result["dm.nutrition"], True)
        self.assertIs(result["ah.salt"], False)

    def test_19_missing_measurement_and_repeat(self):
        self.set_renal(None)
        before = self.run_analysis()
        self.set_renal(42)
        after = self.run_analysis()
        self.assertEqual("undetermined", verdicts(before)[1])
        self.assertEqual("deviates", verdicts(after)[1])
        self.assertEqual(before["medications"][0], after["medications"][0])
        self.assertEqual(before["lifestyle"], after["lifestyle"])

    def test_20_bad_or_contradictory_observation_units(self):
        self.set_renal(42, "mL/min")
        first = self.run_analysis()
        self.set_renal(42)
        self.patient["observations"].append(observation("egfr", 50, "mL/min/1.73m2"))
        second = self.run_analysis()
        for report in (first, second):
            self.assertIn("medication_condition_unknown", reason(report, 1))

    def test_21_future_observation_is_not_used(self):
        self.set_renal(55, measured="2026-12-05")
        self.assertEqual("undetermined", verdicts(self.run_analysis())[1])

    def test_22_age_exception_for_start_combination(self):
        self.patient["age_years"] = 82
        self.set_drugs()
        self.assertNotIn("ah.start_combo", rules(self.run_analysis(), "gaps"))
        self.patient["diagnoses"][0]["grade"] = "1"
        self.assertIn("ah.grade_one_lifestyle", rules(self.run_analysis(), "lifestyle"))

    def test_23_ckd_stage_matched_and_missing(self):
        self.patient["diagnoses"].append({"icd10": "N18.3"})
        self.patient["context"]["raas_contraindications_reviewed_absent"] = True
        self.assertIn("ckd.raas", rules(self.run_analysis(), "missing_data"))
        self.patient["diagnoses"][-1]["stage"] = "G3b"
        self.assertIn("ckd.activity", rules(self.run_analysis(), "lifestyle"))

    def test_24_comorbid_restriction_has_two_sources_and_phase(self):
        self.add_hf()
        self.set_renal(23)
        self.set_drugs(prescription("Дапаглифлозин", dose(10), phase="start"))
        report = self.run_analysis()
        self.assertEqual(["deviates"], verdicts(report))
        self.assertEqual({"290_2", "156_2"}, {source["source_id"] for source in report["conflicts"][0]["evidence"]})
        self.patient["medications"][0]["phase"] = "continue"
        continued = self.run_analysis()
        self.assertEqual([], continued["conflicts"])
        self.assertIn("regimen_conforms", reason(continued))

    def test_25_published_rls_contract(self):
        response = self.client.post("/api/v1/rls-dmt/analyses", json=DMT)
        self.assertEqual(200, response.status_code)
        data = response.json()
        self.assertEqual("arrhythmia", data["mapped_terms"]["17"])
        self.assertEqual("tachycardia", data["mapped_terms"]["374"])
        self.assertEqual(["I49", "I95.2", "N19"], data["analysis"]["diagnoses"])
        self.assertEqual(6, len(data["analysis"]["medications"]))

    def test_26_dmt_unknown_codes_and_position_validation(self):
        payload = deepcopy(DMT)
        payload["payload"]["mkbIds"].append(91391)
        payload["payload"]["terms"].append({"termId": 91392})
        response = self.client.post("/api/v1/rls-dmt/analyses", json=payload)
        self.assertIn("91391", " ".join(response.json()["warnings"]))
        self.assertIn("91392", " ".join(response.json()["warnings"]))
        payload["extensions"] = {"regimen_by_position": {"8": dose(10)}}
        self.assertEqual(422, self.client.post("/api/v1/rls-dmt/analyses", json=payload).status_code)

    def test_27_replay_and_rollback(self):
        first = self.run_analysis()
        repository = Repository(self.db)
        seed = read_catalog(ROOT / "data/catalog.json")
        modified = seed.model_copy(deep=True)
        modified.version = "test-release"
        modified.rules[0].title += " (новая редакция)"
        from verdict_rls.catalog import IdentifierMapping
        modified.identifiers.append(IdentifierMapping(system="esklp_klp", code="SYNTHETIC-E1",
                                                      product="amlo_val", source="Технический тест"))
        digest = repository.install(modified)
        self.assertIn(modified.rules[0].id, repository.diff(seed.version, modified.version)["changed"])
        with self.assertRaises(ValueError):
            repository.activate(modified.version, "0" * 64)
        try:
            repository.activate(modified.version, digest)
            self.assertEqual(modified.version, self.run_analysis()["catalog_version"])
            saved = deepcopy(self.patient["medications"])
            self.set_drugs(prescription("Название уступает коду", esklp_klp="SYNTHETIC-E1"))
            self.assertEqual(["conforms"], verdicts(self.run_analysis()))
            self.patient["medications"] = saved
            self.payload["catalog_version"] = seed.version
            self.assertEqual(first, self.run_analysis())
        finally:
            _, old_digest = repository.get(seed.version)
            repository.activate(seed.version, old_digest)

    def test_28_malformed_json_and_unknown_version(self):
        failed = self.client.post(URL, content='{"patient":', headers={"Content-Type": "application/json"})
        self.assertEqual(422, failed.status_code)
        self.assertNotIn("input", failed.json()["detail"][0])
        self.payload["catalog_version"] = "unknown"
        self.assertEqual(404, self.client.post(URL, json=self.payload).status_code)

    def test_29_unverifiable_citations_fail_import(self):
        data = read_catalog(ROOT / "data/catalog.json").model_dump()
        data["rules"][0]["citations"][0]["quote"] = "Синтетическая фраза, отсутствующая в источнике"
        with self.assertRaisesRegex(ValueError, "отсутствует"):
            Catalog.model_validate(data)

    def test_30_openapi_interface_and_demo_files(self):
        self.assertEqual(200, self.client.get("/").status_code)
        self.assertEqual(200, self.client.get("/static/app.js").status_code)
        self.assertEqual(DEMO, self.client.get("/api/v1/demo").json())
        self.assertIn(URL, self.client.get("/openapi.json").json()["paths"])


if __name__ == "__main__":
    unittest.main()
