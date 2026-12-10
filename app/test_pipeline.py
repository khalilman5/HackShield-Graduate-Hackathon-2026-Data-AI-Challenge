"""Port regression tests. Run: python -m unittest discover -s app -p test_pipeline.py -v"""

import asyncio
from copy import deepcopy
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen

try:
    from . import validation as validation_module
    from .classification import classify_claim
    from .orchestrator import ROOT, complete_pipeline, orchestrate_claim
    from .validation import ATTACHMENT_TYPES, ValidationHandler, ValidationSession, attachment_error, update_other_incident_field
except ImportError:
    import validation as validation_module
    from classification import classify_claim
    from orchestrator import ROOT, complete_pipeline, orchestrate_claim
    from validation import ATTACHMENT_TYPES, ValidationHandler, ValidationSession, attachment_error, update_other_incident_field


def claim():
    return {"form": {}, "description": " A stone hit my windshield. ", "images": [], "audio": [], "documents": []}


def fields():
    return {"policy_id": " POL-001 ", "incident_date": "2026-12-01", "incident_type": "collision",
            "other_incident_type": "", "estimated_amount_eur": "350.00", "description": " A stone hit my windshield. ",
            "images": [], "audio": [], "documents": []}


class RoutingTests(unittest.IsolatedAsyncioTestCase):
    def test_original_route_order_and_presence_rules(self):
        value = claim()
        value["description"] = "  "
        routes = classify_claim(value)
        self.assertEqual([item["inputKey"] for item in routes], ["form", "description", "images", "audio", "documents"])
        self.assertEqual([item["hasInput"] for item in routes], [True, False, False, False, False])

    def test_JavaScript_whitespace_rules_are_preserved(self):
        value = claim()
        value["description"] = "\ufeff \u00a0"
        self.assertFalse(classify_claim(value)[1]["hasInput"])
        value["description"] = "\u0085"
        self.assertTrue(classify_claim(value)[1]["hasInput"])

    async def test_missing_agents_and_absent_inputs(self):
        result = await orchestrate_claim(claim())
        self.assertIsNone(result["failure"])
        self.assertIsNone(result["evidenceInputs"])
        self.assertEqual([item["status"] for item in result["outcomes"]], ["agent_not_configured", "agent_not_configured", "no_input", "no_input", "no_input"])

    async def test_sync_and_async_callbacks_preserve_results(self):
        async def text(value):
            return {"text": value}
        result = await orchestrate_claim(claim(), {"form": lambda value: {"form": value}, "description": text})
        self.assertEqual(result["evidenceInputs"], [{"inputKey": "form", "result": {"form": {}}},
                                                   {"inputKey": "description", "result": {"text": claim()["description"]}}])

    async def test_error_codes_and_stop_on_first_failure(self):
        for code, expected in [("invalid_input", "invalid_input"), ("low_quality", "low_quality"), ("unexpected", "extraction_failed")]:
            calls = []
            def fail(value):
                error = ValueError("Unreadable input")
                error.code = code
                raise error
            result = await orchestrate_claim(claim(), {"form": fail, "description": lambda value: calls.append(value)})
            self.assertEqual(result["failure"]["status"], expected)
            self.assertEqual(result["failure"]["message"], "Unreadable input")
            self.assertEqual(calls, [])
            self.assertIsNone(result["evidenceInputs"])


class ValidationTests(unittest.IsolatedAsyncioTestCase):
    async def test_valid_form_and_inactive_other_field(self):
        value = fields()
        result = await ValidationSession().validate_claim(value)
        self.assertTrue(result["valid"])
        self.assertEqual(result["status"], "Claim inputs are valid.")
        self.assertEqual(result["otherIncidentField"], {"hidden": True, "disabled": True})

    async def test_required_fields_and_first_invalid_order(self):
        result = await ValidationSession().validate_claim({})
        self.assertEqual(result["firstInvalidField"], "policy-id")
        self.assertEqual(result["errors"]["policy-id"], "Enter a policy number.")
        self.assertEqual(result["errors"]["description"], "Describe what happened.")
        self.assertEqual(result["errors"]["incident-date"], "Please fill out this field.")

    async def test_other_is_required_only_when_selected(self):
        value = fields()
        value["incident_type"] = "other"
        result = await ValidationSession().validate_claim(value)
        self.assertEqual(result["errors"], {"other-incident-type": "Specify the incident type."})
        self.assertEqual(update_other_incident_field("other"), {"hidden": False, "disabled": False})
        value["other_incident_type"] = "Vandalism"
        self.assertTrue((await ValidationSession().validate_claim(value))["valid"])

    async def test_date_and_amount_native_constraints(self):
        for key, value in [("incident_date", "2026-02-30"), ("estimated_amount_eur", "-1"), ("estimated_amount_eur", "0.001"), ("estimated_amount_eur", "NaN")]:
            data = fields()
            data[key] = value
            self.assertFalse((await ValidationSession().validate_claim(data))["valid"])
        data = fields()
        data["estimated_amount_eur"] = "0"
        self.assertTrue((await ValidationSession().validate_claim(data))["valid"])

    def test_mime_precedence_and_PDF_extension_requirement(self):
        self.assertEqual(attachment_error(ATTACHMENT_TYPES[0], [{"name": "photo.unknown", "size": 1, "type": "image/png"}]), "")
        self.assertIn("invalid", attachment_error(ATTACHMENT_TYPES[2], [{"name": "report.txt", "size": 1, "type": "application/pdf"}]))
        self.assertEqual(attachment_error(ATTACHMENT_TYPES[2], [{"name": "report.PDF", "size": 1, "type": "application/octet-stream"}]), "")
        self.assertIn("invalid", attachment_error(ATTACHMENT_TYPES[0], [{"name": "photo.png", "size": 1, "type": "text/plain"}]))

    def test_empty_files_and_first_error(self):
        result = attachment_error(ATTACHMENT_TYPES[0], [{"name": "empty.png", "size": 0, "type": "image/png"}, {"name": "bad.txt", "size": 10, "type": "text/plain"}])
        self.assertEqual(result, '"empty.png" is empty. Choose another file.')

    async def test_normalized_claim_and_conditional_other_value(self):
        session = ValidationSession({"form": lambda value: value, "description": lambda value: value})
        await session.validate_claim(fields())
        self.assertEqual(session.claim["form"]["policy_id"], "POL-001")
        self.assertEqual(session.claim["description"], "A stone hit my windshield.")
        self.assertEqual(session.claim["form"]["estimated_amount_eur"], 350)
        self.assertNotIn("other_incident_type", session.claim["form"])

    async def test_agent_error_messages_match_original_UI(self):
        def fail(value):
            error = ValueError("Too blurry")
            error.code = "low_quality"
            raise error
        value = fields()
        value["images"] = [{"name": "photo.png", "type": "image/png", "size": 10}]
        result = await ValidationSession({"form": lambda value: {}, "description": lambda value: {}, "images": fail}).validate_claim(value)
        self.assertEqual(result["errors"], {"images": "The damage images could not be read clearly."})
        self.assertEqual(result["firstInvalidField"], "images")

    async def test_edit_cancels_stale_agent_response(self):
        started, release = asyncio.Event(), asyncio.Event()
        async def slow(value):
            started.set()
            await release.wait()
            error = ValueError("Old request failed")
            error.code = "low_quality"
            raise error
        session = ValidationSession({"form": slow})
        task = asyncio.create_task(session.validate_claim(fields()))
        await started.wait()
        session.clear_validation("policy-id")
        release.set()
        result = await task
        self.assertEqual(result["status"], "")
        self.assertEqual(result["errors"], {})

    async def test_invalid_form_never_calls_agents(self):
        calls = []
        await ValidationSession({"form": lambda value: calls.append(value)}).validate_claim({})
        self.assertEqual(calls, [])


class PipelineTests(unittest.TestCase):
    def test_direct_CLI_entry_points_work_outside_repository(self):
        with tempfile.TemporaryDirectory() as directory:
            for filename in ["orchestrator.py", "validation.py"]:
                result = subprocess.run([sys.executable, str(ROOT / "app" / filename), "--help"],
                                        cwd=directory, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("usage:", result.stdout)

    def components(self, fail_fraud=False):
        self.events, self.retrieval = [], {"results": {"RC": {}, "FA": {}}}
        events, retrieval = self.events, self.retrieval
        builder = runpy.run_path(str(ROOT / "EvidenceStore" / "evidence_store.py"))
        class Detector:
            def predict_image(inner, path):
                events.append("image")
                return {"damage_type": "broken glass"}
        def read(path, **kwargs):
            events.append("pdf")
            return {"pages": [{"status": "ok", "page_number": 1, "text": "Accident"}]}
        class RAG:
            def retrieve(inner, store, **kwargs):
                events.append("rag")
                self.assertEqual(kwargs, {"purpose": "both", "top_k": 12})
                self.assertEqual(len(store["evidences"]), 2)
                retrieval["claim_id"] = store["claim_id"]
                return retrieval
        def reason(store, shared):
            events.append("cr")
            self.assertIs(shared, retrieval)
            return {"coverage_status": "needs_review"}
        def fraud(store, shared):
            events.append("fa")
            self.assertIs(shared, retrieval)
            self.assertIn("contract_reasoning", store)
            if fail_fraud:
                raise ValueError("Provider unavailable")
            return {"status": "needs_review", "risk_fraud": 0, "indicators": [], "checks_needed": ["Clarify the incident."], "applicable_clauses": []}
        def audit(store):
            events.append("audit")
            self.assertIn("fraud", store)
            return {"status": "consistent", "summary": "The analyses are coherent.", "issues": []}
        def arbitrate(store):
            events.append("arbiter")
            self.assertIn("consistency", store)
            return {"decision": "human_review"}
        def save(store, path):
            events.append("save")
            self.assertIn("final_decision", store)
        def letter(store):
            events.append("letter")
            self.assertIn("save", events)
            self.assertEqual(store["final_decision"]["decision"], "human_review")
        return {"DamageDetector": Detector, "read_pdf": read, "extract_claim": lambda pages: {"facts": "Accident"},
                "ContractRAG": RAG, "builder": {**builder, "save_evidence_store": save},
                "cr": {"assess_contract": reason}, "fa": {"assess_fraud": fraud},
                "auditor": {"audit_coherence": audit}, "arbiter": {"arbitrate": arbitrate}, "letter": {"generate_output_pdf": letter}}

    def test_original_stage_order_one_RAG_and_one_final_save(self):
        result = complete_pipeline(Path("photo.jpg"), Path("report.pdf"), self.components())
        self.assertEqual(self.events, ["image", "pdf", "rag", "cr", "fa", "audit", "arbiter", "save", "letter"])
        self.assertEqual(set(result), {"claim_id", "domain", "evidences", "fraud", "consistency", "contract_reasoning", "final_decision"})

    def test_failed_analysis_saves_observable_review_state_without_PDF(self):
        with self.assertRaisesRegex(ValueError, "unavailable"):
            complete_pipeline(Path("photo.jpg"), Path("report.pdf"), self.components(fail_fraud=True))
        self.assertIn("save", self.events)
        self.assertNotIn("letter", self.events)


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class QuietHandler(ValidationHandler):
            def log_message(self, *args):
                pass
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def test_form_and_JSON_validation_endpoint(self):
        html = urlopen(self.url).read().decode("utf-8")
        self.assertNotIn('src="validation.js"', html)
        self.assertIn('fetch("/validate"', html)
        request = Request(self.url + "/validate", data=json.dumps(fields()).encode(), headers={"Content-Type": "application/json"})
        result = json.loads(urlopen(request).read())
        self.assertTrue(result["valid"])

    def test_real_multipart_file_metadata_without_saving_uploads(self):
        boundary = "vericlaim-test-boundary"
        parts = []
        for key, value in fields().items():
            if isinstance(value, list):
                continue
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="images"; filename="empty.png"\r\nContent-Type: image/png\r\n\r\n\r\n--{boundary}--\r\n'.encode())
        request = Request(self.url + "/validate", data=b"".join(parts), headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
        result = json.loads(urlopen(request).read())
        self.assertFalse(result["valid"])
        self.assertEqual(result["errors"]["images"], '"empty.png" is empty. Choose another file.')

    def test_upload_content_is_available_to_registered_agents(self):
        original_agents = validation_module._session.claim_agents
        received = []
        validation_module.register_claim_agents({"images": lambda files: received.append(files[0]["content"])})
        try:
            boundary = "vericlaim-content-test"
            parts = []
            for key, value in fields().items():
                if not isinstance(value, list):
                    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="images"; filename="photo.png"\r\n\r\nimage-bytes\r\n--{boundary}--\r\n'.encode())
            request = Request(self.url + "/validate", data=b"".join(parts), headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
            self.assertTrue(json.loads(urlopen(request).read())["valid"])
            self.assertEqual(received, [b"image-bytes"])
        finally:
            validation_module.register_claim_agents(original_agents)


if __name__ == "__main__":
    unittest.main()
