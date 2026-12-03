
import json
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from verdict_rls.app import create_app
from verdict_rls.catalog import ROOT


class ExpandedRelease(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name)
        cls.client = TestClient(create_app(path / "catalog.sqlite3", path / "reference.sqlite3"))
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.temp.cleanup()

    def analyze(self, patient, version=None):
        data = {"patient": patient}
        if version:
            data["catalog_version"] = version
        response = self.client.post("/api/v1/analyses/extended", json=data)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_release_and_archived_version(self):
        status = self.client.get("/api/v1/knowledge/status").json()
        self.assertEqual(status["catalog_version"], "2026.12.1")
        self.assertEqual(len(status["guidelines"]), 9)
        self.assertEqual((status["rules"], status["interaction_rules"]), (62, 9))
        self.assertGreaterEqual(status["products"], 75)
        old = self.client.get("/api/v1/knowledge/status", params={"version": "2026.12-pilot.3"}).json()
        self.assertEqual((old["rules"], old["interaction_rules"]), (28, 6))
        self.assertEqual(old["catalog_sha256"], "fc53b35f9a76804c3ca6ce7580da1980f606efe9d95e36816f7f1df3eb41ab00")

    def test_gout_uses_exact_code_and_supports_febuxostat(self):
        demo = self.client.get("/api/v1/demo/gout").json()["patient"]
        result = self.analyze(demo)
        self.assertEqual(result["analysis"]["medications"][0]["indication_status"], "supported")
        pair = next(item for item in result["interactions"] if item["ingredients"] == ["clarithromycin", "colchicine"])
        self.assertEqual(pair["state"], "supported")
        self.assertEqual(pair["findings"][0]["direction"], "left_to_right")
        self.assertEqual(pair["findings"][0]["evidence"][0]["source_id"], "936_1")
        self.assertTrue(any("gout.alcohol" in item["rule_ids"] for item in result["analysis"]["lifestyle"]))
        demo["diagnoses"][0]["icd10"] = "M10.9"
        self.assertEqual(self.analyze(demo)["analysis"]["unsupported_diagnoses"], ["M10.9"])

    def test_gout_options_require_confirmation_for_each_drug_class(self):
        patient = self.client.get("/api/v1/demo/gout").json()["patient"]
        patient["context"]["gout_active_flare"] = True
        report = self.analyze(patient)["analysis"]
        checks = {item["rule_id"]: item["state"] for item in report["checks"]}
        self.assertEqual(checks["gout.flare_colchicine"], "insufficient_data")
        self.assertEqual(checks["gout.flare_nsaid"], "insufficient_data")
        patient["context"]["gout_colchicine_appropriate"] = True
        patient["context"]["gout_hepatic_impairment"] = True
        report = self.analyze(patient)["analysis"]
        checks = {item["rule_id"]: item["state"] for item in report["checks"]}
        self.assertEqual(checks["gout.flare_colchicine"], "not_applicable")
        self.assertEqual(checks["gout.colchicine_liver"], "applicable")

    def test_valvular_exclusion_and_unknowns(self):
        data = {"age_years": 68, "diagnoses": [{"icd10": "I48.1"}], "diagnoses_complete": True,
                "medications": [{"id": "rx", "name": "Апиксабан"}], "medication_list_complete": True,
                "context": {"af_oac_indicated": True, "af_oac_naive": True,
                            "af_doac_contraindications_absent": True}}
        def check(rule):
            return next(item["state"] for item in self.analyze(data)["analysis"]["checks"] if item["rule_id"] == rule)
        self.assertEqual(check("af.doac_first"), "insufficient_data")
        data["context"].update(af_mechanical_valve=False, af_moderate_severe_mitral_stenosis=False)
        self.assertEqual(check("af.doac_first"), "applicable")
        data["context"]["af_mechanical_valve"] = True
        self.assertEqual(check("af.doac_first"), "not_applicable")
        self.assertEqual(check("af.doac_valvular"), "applicable")

    def test_inr_target_reads_value_and_units(self):
        patient = {"age_years": 68, "diagnoses": [{"icd10":"I48.9"}], "context": {"af_vka_monotherapy": True, "af_mechanical_valve": False},
                   "medications": [{"id":"rx","name":"Варфарин"}],
                   "observations": [{"code":"inr","value":3.2,"unit":"МНО"}]}
        result = self.analyze(patient)["analysis"]
        hit = next(item for item in result["applicable_recommendations"] if item["code"] == "target_outside")
        self.assertEqual(hit["facts"]["bounds"], [2,3])
        self.assertEqual(hit["evidence"][0]["source_id"], "382_2")
        patient["observations"][0]["value"] = 3
        self.assertTrue(any(item["code"] == "target_inside" for item in self.analyze(patient)["analysis"]["applicable_recommendations"]))
        patient["observations"][0]["unit"] = "мг"
        self.assertTrue(any(item["code"] == "target_missing" for item in self.analyze(patient)["analysis"]["missing_data"]))

    def test_cad_dose_uses_confirmed_scenario(self):
        data = {"age_years": 68, "diagnoses": [{"icd10":"I25.1"}],
                "context": {"cad_secondary_prevention_antiplatelet":True, "cad_aspirin_tolerated":True},
                "medications": [{"id":"rx","name":"АСК","regimen":{
                    "doses": [{"amount": 160,"unit":"mg","basis":"per_day"}]}}]}
        medication, = self.analyze(data)["analysis"]["medications"]
        self.assertEqual(medication["regimen_status"], "deviates")
        data["medications"][0]["regimen"]["doses"][0]["amount"] = 100
        medication, = self.analyze(data)["analysis"]["medications"]
        self.assertEqual(medication["regimen_status"], "conforms")
        del data["context"]["cad_secondary_prevention_antiplatelet"]
        medication, = self.analyze(data)["analysis"]["medications"]
        self.assertEqual(medication["regimen_status"], "insufficient_data")

    def test_lipids_missing_component_and_copd_combination(self):
        patient = {"age_years":62, "diagnoses":[{"icd10":"E78.0"},{"icd10":"J44.9"}],
                   "diagnoses_complete":True, "medication_list_complete":True,
                   "context":{"lipid_statin_max_tolerated":True,"lipid_ldl_goal_unmet":True,
                              "copd_initial_dual_bronchodilators":True,"copd_active_exacerbation":False},
                   "medications":[{"id":"rx","name":"Розувастатин"},
                                  {"id":"inh","name":"Тиотропия бромид + олодатерол"}]}
        report = self.analyze(patient)["analysis"]
        self.assertTrue(any("lipids.add_ezetimibe" in item["rule_ids"] for item in report["gaps"]))
        self.assertFalse(any("copd.dual_initial" in item["rule_ids"] for item in report["gaps"]))
        self.assertTrue(any("copd.influenza" in item["rule_ids"] for item in report["lifestyle"]))

    def test_every_new_rule_preserves_evidence(self):
        new = json.loads((ROOT / "data/catalog.json").read_bytes())
        old = json.loads((ROOT / "data/versions/2026.12-pilot.3.json").read_bytes())
        self.assertEqual(new["rules"][:len(old["rules"])], old["rules"])
        for rule in new["rules"][len(old["rules"]):]:
            source = next(item for item in new["sources"] if item["id"] == rule["source"])
            for cite in rule["citations"]:
                passage = next(item for item in source["passages"] if item["key"] == cite["passage"])
                self.assertIn(cite["quote"], passage["text"])
