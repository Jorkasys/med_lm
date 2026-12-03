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

    def test_input_options_follow_requested_catalog(self):
        before = self.client.get("/health").json()
        response = self.client.get("/api/v1/input-options")
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["catalog_version"], before["catalog_version"])
        self.assertTrue(any("метформин" in entry["label"].lower() for entry in result["medications"]))
        pinned = self.client.get("/api/v1/input-options", params={"version": before["catalog_version"]})
        self.assertEqual(pinned.json(), result)
        unknown = self.client.get("/api/v1/input-options", params={"version": "unavailable"})
        self.assertEqual(unknown.status_code, 404)
        self.assertEqual(self.client.get("/health").json(), before)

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


    def test_31_age_and_baseline_pressure_select_different_recommendations(self):
        self.patient["context"].update(initiating_antihypertensive=True, frailty=False)
        self.set_drugs()
        result = self.run_analysis()
        self.assertIn("ah.start_adult", rules(result, "applicable_recommendations"))
        self.assertNotIn("ah.start_older", rules(result, "applicable_recommendations"))
        self.patient["age_years"] = 80
        result = self.run_analysis()
        self.assertNotIn("ah.start_adult", rules(result, "applicable_recommendations"))
        self.assertNotIn("ah.start_older", rules(result, "applicable_recommendations"))
        next(row for row in self.patient["observations"] if row["code"] == "sbp")["value"] = 160
        self.assertIn("ah.start_older", rules(self.run_analysis(), "gaps"))

    def test_32_hba1c_is_compared_to_the_individual_target(self):
        self.patient["context"]["initiating_glucose_lowering"] = True
        self.assertIn("dm.metformin_start", rules(self.run_analysis(), "applicable_recommendations"))
        hba1c = next(row for row in self.patient["observations"] if row["code"] == "hba1c")
        hba1c["value"] = 8.0
        result = self.run_analysis()
        self.assertNotIn("dm.metformin_start", rules(result, "applicable_recommendations"))
        item = next(f for f in result["applicable_recommendations"] if f["rule_ids"] == ["dm.initial_combination"])
        self.assertEqual("7", item["facts"]["derived.hba1c_above_target"]["target_percent"])
        self.patient["context"].pop("hba1c_target")
        self.assertIn("dm.initial_combination", rules(self.run_analysis(), "missing_data"))

    def test_33_kalemia_changes_the_prescription_and_comorbidity_findings(self):
        self.patient["diagnoses"].append({"icd10": "N18.3", "stage": "G3b"})
        self.patient["context"]["raas_contraindications_reviewed_absent"] = True
        self.assertEqual([], self.run_analysis()["conflicts"])
        next(row for row in self.patient["observations"] if row["code"] == "potassium")["value"] = 5.5
        result = self.run_analysis()
        self.assertIn("restriction", reason(result))
        rule_pair = {"ah.raas_potassium", "ckd.raas"}
        conflict = next(f for f in result["conflicts"] if set(f["rule_ids"]) == rule_pair)
        self.assertEqual({"62_3", "469_3"}, {source["source_id"] for source in conflict["evidence"]})
        self.assertNotIn("ckd.raas", rules(result, "gaps"))

    def test_34_sex_and_pregnancy_context_are_evaluated(self):
        self.patient["context"]["pregnant"] = None
        self.assertIn("dm.metformin", rules(self.run_analysis(), "applicable_recommendations"))
        self.patient["sex"] = "female"
        self.assertIn("dm.metformin", rules(self.run_analysis(), "missing_data"))
        self.patient["context"]["pregnant"] = True
        result = self.run_analysis()
        self.assertIn("dm.metformin_maternity", rules(result, "applicable_recommendations"))
        self.assertNotIn("dm.metformin", rules(result, "applicable_recommendations"))

    def test_35_instrumental_lvef_changes_heart_failure_applicability(self):
        self.add_hf()
        row = next(item for item in self.patient["observations"] if item["code"] == "lvef")
        row["kind"] = "instrumental"
        result = self.run_analysis()
        item = next(f for f in result["applicable_recommendations"] if f["rule_ids"] == ["hf.sglt2"])
        self.assertEqual("instrumental", item["facts"]["observation.lvef"]["kind"])
        row["value"] = 50
        self.assertNotIn("hf.sglt2", rules(self.run_analysis(), "applicable_recommendations"))

    def test_36_cadence_can_deviate_even_when_the_daily_amount_matches(self):
        self.set_drugs(prescription("Дапаглифлозин", dose(5, basis="per_dose", frequency=2), phase="continue"))
        result = self.run_analysis()
        medication = result["medications"][0]
        self.assertEqual("deviates", medication["regimen_status"])
        f = next(f for f in medication["findings"] if f["code"] == "regimen_deviation")
        self.assertEqual(["administrations_per_day"], f["facts"]["deviations"])
        self.assertEqual("10", f["facts"]["daily_mg"])
        self.assertEqual(2, len(f["evidence"]))

    def test_37_unequal_morning_and_evening_doses_are_summed(self):
        schedule = {"doses": [
            {"amount": 500, "unit": "mg", "basis": "per_dose", "administrations_per_day": 1},
            {"amount": 700, "unit": "mg", "basis": "per_dose", "administrations_per_day": 1},
        ]}
        self.set_drugs(prescription("Глюкофаж", schedule))
        result = self.run_analysis()
        note = next(f for f in result["medications"][0]["findings"] if f["code"] == "regimen_deviation")
        self.assertEqual("1200", note["facts"]["daily_mg"])
        schedule["administrations_per_day"] = 3
        self.assertEqual("insufficient_data", self.run_analysis()["medications"][0]["regimen_status"])

    def test_38_reports_exact_missing_components_for_each_alternative(self):
        self.set_drugs(prescription("Амлодипин"))
        result = self.run_analysis()
        item = next(f for f in result["gaps"] if f["rule_ids"] == ["ah.start_combo"])
        schemes = {tuple(row["alternative"]): row["missing_components"]
                   for row in item["facts"]["missing_by_alternative"]}
        self.assertEqual(["acei"], schemes[("acei", "dihydropyridine")])
        self.assertEqual(["arb"], schemes[("arb", "dihydropyridine")])

    def test_39_classifies_no_basis_separately_and_names_the_review_scope(self):
        result = self.run_analysis()
        self.assertEqual("not_found", result["medications"][2]["indication_status"])
        note = result["unconfirmed_medications"][0]
        self.assertEqual("search_scope", note["evidence_role"])
        self.assertEqual({"62_3", "290_2"}, set(note["facts"]["reviewed_sections"]))
        self.set_drugs(prescription("Нераспознанное название"))
        result = self.run_analysis()
        self.assertEqual("insufficient_data", result["medications"][0]["indication_status"])
        self.assertEqual([], result["unconfirmed_medications"])

    def test_40_evidence_is_resolvable_and_clinical_findings_require_it(self):
        self.patient["medication_list_complete"] = False
        result = self.run_analysis()
        conclusions = result["gaps"] + result["conflicts"] + result["lifestyle"] + result["missing_data"]
        conclusions += result["applicable_recommendations"] + result["unconfirmed_medications"]
        conclusions += [f for row in result["medications"] for f in row["findings"]]
        for finding in conclusions:
            if finding["evidence_role"] == "input_issue":
                self.assertEqual([], finding["evidence"])
                continue
            self.assertTrue(finding["evidence"], finding)
            for evidence in finding["evidence"]:
                url = "/api/v1/sources/" + evidence["source_id"] + "/passages/" + evidence["passage_key"]
                saved = self.client.get(url, params={"version": result["catalog_version"]})
                self.assertEqual(200, saved.status_code)
                self.assertIn(evidence["quote"], saved.json()["passage"]["text"])
                self.assertEqual(evidence["snapshot_sha256"], saved.json()["sha256"])

    def test_41_avoided_double_raas_does_not_forbid_single_raas(self):
        self.set_drugs(prescription("Валсартан"))
        self.assertNotIn("restriction", reason(self.run_analysis()))
        self.set_drugs(prescription("Валсартан"), {**prescription("Лозартан"), "id": "test-rx2"})
        report = self.run_analysis()
        self.assertTrue(all("restriction" in reason(report, i) for i in range(2)))

    def test_42_partial_composition_is_visible_in_unconfirmed_list(self):
        self.set_drugs(prescription("Дапаглифлозин + метформин", dose(500, ingredient="metformin")))
        result = self.run_analysis()
        self.assertEqual("partial", result["medications"][0]["indication_status"])
        self.assertEqual(["dapagliflozin"], result["unconfirmed_medications"][0]["facts"]["uncovered_ingredients"])

    def test_43_regimen_conflict_uses_overlap_and_respects_phase(self):
        from verdict_rls.catalog import RegimenRule
        from verdict_rls.engine import regimen_conflict

        catalog = read_catalog(ROOT / "data/catalog.json")
        left = next(rule for rule in catalog.rules if rule.id == "dm.dapagliflozin_schedule")
        right = next(rule for rule in catalog.rules if rule.id == "hf.dapa_dose")
        self.assertEqual([], regimen_conflict(left, right))
        right = right.model_copy(update={"regimen": RegimenRule(ingredient="dapagliflozin", daily_mg_max=4)})
        self.assertEqual(["daily_mg"], regimen_conflict(left, right))
        left = left.model_copy(update={"medication_phase": "start"})
        right = right.model_copy(update={"medication_phase": "continue"})
        self.assertEqual([], regimen_conflict(left, right))


    def test_44_catalog_rejects_non_numeric_fields_in_numeric_predicates(self):
        from verdict_rls.catalog import Condition

        for field in ("sex", "diagnosis.stage", "context.pregnant"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                Condition(field=field, op="gte", value=10)


    def test_45_incomplete_therapy_does_not_hide_a_possible_basis_for_a_component(self):
        self.set_drugs(prescription("Амлодипин"))
        self.patient["medication_list_complete"] = False
        result = self.run_analysis()
        self.assertEqual("insufficient_data", result["medications"][0]["indication_status"])
        self.assertEqual([], result["unconfirmed_medications"])
        self.patient["medication_list_complete"] = True
        result = self.run_analysis()
        self.assertEqual("not_found", result["medications"][0]["indication_status"])


if __name__ == "__main__":
    unittest.main()
