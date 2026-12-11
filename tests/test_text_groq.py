import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("test_claim_text_module", ROOT / "agent/Text agent/text_agent.py")
agent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)


class TextAgentTests(unittest.TestCase):
    def test_quoted_facts(self):
        result = agent.extract_text("My windshield broke.", inference=lambda _: {
            "facts": [{"field": "damage_type", "value": "windshield", "source_quote": "My windshield broke."}],
            "missing_information": ["incident date"]})
        self.assertEqual(result["facts"][0]["value"], "windshield")

    def test_invented_fact_rejected(self):
        with self.assertRaises(ValueError):
            agent.extract_text("My windshield broke.", inference=lambda _: {
                "facts": [{"field": "amount", "value": "500", "source_quote": "My windshield broke."}], "missing_information": []})

    def test_empty_text_rejected(self):
        with self.assertRaises(ValueError):
            agent.extract_text(" ", inference=lambda _: {})

    def test_form_json_without_model(self):
        from app.orchestrator import form_to_json, form_to_evidence
        from app.models import Claim
        data = {"claim_id": "TEST-1", "incident": {"date": "2026-12-10", "description": "Broken glass", "estimated_amount_eur": 500}}
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "form.json"
            result = form_to_json(data, output)
            self.assertTrue(output.is_file())
            self.assertEqual(result["incident"]["description"], "Broken glass")
            self.assertTrue(form_to_evidence(Claim.model_validate(data), None))


if __name__ == "__main__":
    unittest.main()


def test_groq_output_reaches_evidence_and_reader_status(monkeypatch, tmp_path):
    from app.agents import text
    from app.validation import ResolvedAttachment
    path = tmp_path / "statement.txt"
    path.write_text("A repair shop inspected the left door.", encoding="utf-8")
    module = text.groq_agent()
    monkeypatch.setattr(module, "configured", lambda: True)
    monkeypatch.setattr(module, "extract_text", lambda value: {"facts": [], "missing_information": []})
    attachment = ResolvedAttachment(type="pdf", path=path, exists=True)
    result = text.extract([attachment])
    assert result.used == "groq+rules"
    assert any("text_agent_output" in evidence.attributes for evidence in result.evidences)


def test_standard_estimate_uses_only_local_fields(monkeypatch):
    from app.agents import text
    from app.validation import ResolvedAttachment

    def unexpected_groq():
        raise AssertionError("The standard estimate should be parsed locally.")

    monkeypatch.setattr(text, "groq_agent", unexpected_groq)
    path = ROOT / "data/sample-claim/repair-estimate.txt"
    result = text.extract([ResolvedAttachment(type="pdf", path=path, exists=True)])
    assert result.used == "rules"
    assert {"amount_eur", "estimate_date", "zone"} <= {
        field for row in result.evidences for field in row.attributes
    }


def test_typed_statement_is_not_classified_as_repair_document(monkeypatch):
    from app.agents import text
    statement = "The windshield broke."
    agent = text.groq_agent()
    monkeypatch.setattr(agent, "configured", lambda: True)
    monkeypatch.setattr(agent, "extract_text", lambda value: {"facts": [
        {"field": "damage_type", "value": "windshield", "source_quote": value}], "missing_information": []})
    result = text.extract([], statement=statement)
    row, = result.evidences
    assert row.source_type.value == "form"
    assert row.attributes["text_agent_output"]["facts"][0]["source_quote"] == statement


def test_root_env_key_is_used_by_health(monkeypatch, tmp_path):
    from app import capabilities
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(capabilities, "REPO_ROOT", tmp_path)
    (tmp_path / ".env").write_text("GROQ_API_KEY=test-placeholder\n", encoding="utf-8")
    # The offline fixture patches _groq_key, so test its module definition freshly.
    import runpy
    module = runpy.run_path(str(ROOT / "app/capabilities.py"))
    module["_groq_key"].__globals__["REPO_ROOT"] = tmp_path
    assert module["_groq_key"]() == "test-placeholder"
