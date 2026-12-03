from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from verdict_rls.app import create_app
from verdict_rls.catalog import ROOT
from verdict_rls.fhir import FhirMapping
from verdict_rls.mis_gateway import GatewayMapping, map_export


PREFIX = "/api/v1/integrations"
EXAMPLES = ROOT / "examples"
DEMO_DIR = EXAMPLES / "integrations"


def example(name, directory=DEMO_DIR):
    return json.loads((directory / name).read_bytes())


def resources(body, kind):
    return [entry["resource"] for entry in body["bundle"]["entry"]
            if entry["resource"]["resourceType"] == kind]


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        temp = Path(cls.temp.name)
        cls.client = TestClient(create_app(
            temp / "catalog.sqlite3", temp / "reference.sqlite3", fhir_map=DEMO_DIR / "fhir-mapping.json",
        ))
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.temp.cleanup()

    def post(self, profile, body, **kwargs):
        response = self.client.post(f"{PREFIX}/{profile}/analyses", json=body, **kwargs)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_same_report_for_native_json_onec_and_fhir(self):
        baseline = self.client.post("/api/v1/analyses/extended", json=example("patient.json", EXAMPLES)).json()
        onec = self.post("onec", example("onec.json"))
        fhir = self.post("fhir-r4", example("fhir-r4.json"))
        self.assertEqual(baseline, onec["report"])
        self.assertEqual(baseline, fhir["report"])
        self.assertEqual("fhir-demo.1", fhir["mapping_version"])
        self.assertEqual(64, len(fhir["mapping_sha256"]))
        self.assertTrue(any(f["rule_id"] == "dm.metformin_dose" and f["evidence"]
                            for f in fhir["report"]["analysis"]["checks"]))

    def test_gateway_file_map_and_all_vendor_identifiers(self):
        raw = example("partner-export.json")
        mapping = example("partner-fields.json")
        expected = self.client.post("/api/v1/analyses/extended", json=example("patient.json", EXAMPLES)).json()
        for system in ("archimed", "medods", "infoclinika", "medialog", "ecp-mis", "bars", "qms", "kmis", "onec"):
            with self.subTest(system=system):
                chart = map_export(raw, GatewayMapping.model_validate({**mapping, "source_system": system}))
                response = self.post("json", chart.model_dump(mode="json"))
                self.assertEqual(response["source_system"], system)
                self.assertEqual(response["report"], expected)

    def test_gateway_missing_list_cannot_support_completeness_claim(self):
        raw = example("partner-export.json")
        raw.pop("prescription")
        with self.assertRaisesRegex(ValueError, "medications"):
            map_export(raw, GatewayMapping.model_validate(example("partner-fields.json")))

    def test_rls_new_wrapper_preserves_baseline_and_warnings(self):
        payload = example("dmt.json", EXAMPLES)
        previous = self.client.post("/api/v1/rls-dmt/analyses", json=payload).json()
        result = self.post("rls-dmt", payload)
        self.assertEqual(result["report"]["analysis"], previous["analysis"])
        self.assertEqual([row["message"] for row in result["warnings"]], previous["warnings"])

    def test_onec_only_active_and_current_draft(self):
        body = example("onec.json")
        finished, draft, held = deepcopy(body["orders"])
        body["orders"] += [
            {**finished, "id": "cancelled-1", "status": "cancelled"},
            {**draft, "id": "draft-1", "status": "draft"},
            {**held, "id": "hold-1", "status": "on_hold"},
        ]
        response = self.post("onec", body)
        self.assertFalse(response["medication_list_complete"])
        self.assertEqual(response["warnings"][0]["code"], "uncertain_order_status")
        meds = response["report"]["analysis"]["medications"]
        self.assertEqual(4, len(meds))
        self.assertEqual(["rx-1", "rx-2", "rx-3", "draft-1"], [item["id"] for item in meds])

    def test_onec_empty_and_missing(self):
        body = example("onec.json")
        body.pop("orders")
        response = self.post("onec", body)
        self.assertFalse(response["medication_list_complete"])
        self.assertIn("missing_order_list", [row["code"] for row in response["warnings"]])
        exhaustive = self.post("onec", {**body, "orders": []})
        self.assertTrue(exhaustive["medication_list_complete"])

    def test_fhir_page_and_unknown_medication_remove_completeness(self):
        body = example("fhir-r4.json")
        body["bundle"]["link"] = [{"relation": "next", "url": "https://example.invalid/page2"}]
        unknown = resources(body, "MedicationRequest")[0]
        unknown["medicationCodeableConcept"]["coding"][0]["code"] = "unmapped"
        response = self.post("fhir-r4", body)
        self.assertFalse(response["medication_list_complete"])
        self.assertFalse(response["diagnoses_complete"])
        self.assertTrue({"paginated_bundle", "unmapped_medication"} <= {w["code"] for w in response["warnings"]})
        self.assertEqual(2, len(response["report"]["analysis"]["medications"]))

    def test_fhir_stopped_and_unselected_draft_excluded(self):
        body = example("fhir-r4.json")
        first, second, _ = resources(body, "MedicationRequest")
        first["status"], second["status"] = "stopped", "draft"
        self.assertEqual(1, len(self.post("fhir-r4", body)["report"]["analysis"]["medications"]))
        body["draft_order_ids"] = ["rx-2"]
        result = self.post("fhir-r4", body)
        self.assertEqual(2, len(result["report"]["analysis"]["medications"]))

    def test_fhir_unknown_units_prn_and_future_measurements_do_not_invent_regimen(self):
        body = example("fhir-r4.json")
        _, medication, _ = resources(body, "MedicationRequest")
        medication["dosageInstruction"][0]["asNeededBoolean"] = True
        _, egfr, _, potassium = resources(body, "Observation")
        egfr["valueQuantity"]["code"] = "mL/min"
        potassium["effectiveDateTime"] = "2026-12-02"
        result = self.post("fhir-r4", body)
        self.assertIn("partial_order_regimen", {notice["code"] for notice in result["warnings"]})
        self.assertIn("unsupported_observation_value", {notice["code"] for notice in result["warnings"]})
        check = next(c for c in result["report"]["analysis"]["checks"] if c["rule_id"] == "dm.metformin_dose")
        self.assertEqual("insufficient_data", check["state"])

    def test_fhir_keeps_precise_measurement_at_applicability_boundary(self):
        body = example("fhir-r4.json")
        _, egfr, _, _ = resources(body, "Observation")
        egfr["valueQuantity"]["value"] = 44.999999999
        result = self.post("fhir-r4", body)
        check = next(c for c in result["report"]["analysis"]["checks"] if c["rule_id"] == "dm.metformin_dose")
        self.assertEqual("applicable", check["state"])
        self.assertNotIn("unsupported_observation_value", {w["code"] for w in result["warnings"]})

    def test_fhir_cross_patient_resource_rejected(self):
        body = example("fhir-r4.json")
        resources(body, "Observation")[0]["subject"]["reference"] = "Patient/different-person"
        response = self.client.post(f"{PREFIX}/fhir-r4/analyses", json=body)
        self.assertEqual(422, response.status_code)
        self.assertNotIn("different-person", response.text)

    def test_fhir_unsupported_diagnosis_is_partial(self):
        body = example("fhir-r4.json")
        resources(body, "Condition")[0]["code"]["coding"][0] = {
            "system": "http://snomed.info/sct", "code": "38341003", "display": "Hypertension",
        }
        result = self.post("fhir-r4", body)
        self.assertFalse(result["diagnoses_complete"])
        self.assertIn("unmapped_or_unconfirmed_diagnosis", {w["code"] for w in result["warnings"]})
        self.assertEqual(["E11.9"], result["report"]["analysis"]["diagnoses"])

    def test_fhir_dictionary_duplicate_system_code_rejected(self):
        dictionary = example("fhir-mapping.json")
        dictionary["medications"].append(dictionary["medications"][0])
        with self.assertRaises(ValueError):
            FhirMapping.model_validate(dictionary)

    def test_discovery_and_optional_token(self):
        with patch.dict("os.environ", {"VERDICT_MIS_KEY": "test-key"}):
            result = self.client.get(f"{PREFIX}/profiles").json()
            self.assertTrue(result["authentication_required"])
            self.assertEqual({"json", "onec", "fhir-r4", "rls-dmt"}, {p["id"] for p in result["profiles"]})
            response = self.client.post(f"{PREFIX}/onec/analyses", json=example("onec.json"))
            self.assertEqual(401, response.status_code)
            self.post("onec", example("onec.json"), headers={"X-Verdict-MIS-Key": "test-key"})

    def test_malformed_input_and_unknown_versions(self):
        onec = example("onec.json")
        onec["orders"][0]["status"] = "mistyped"
        invalid = self.client.post(f"{PREFIX}/onec/analyses", json=onec)
        self.assertEqual(422, invalid.status_code)
        absent = self.client.post(f"{PREFIX}/fhir-r4/analyses", json={
            **example("fhir-r4.json"), "catalog_version": "missing-version",
        })
        self.assertEqual(404, absent.status_code)
        self.assertIn(f"{PREFIX}/fhir-r4/analyses", self.client.get("/openapi.json").json()["paths"])
