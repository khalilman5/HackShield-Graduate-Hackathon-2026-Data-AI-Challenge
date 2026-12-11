"""Prompt, chunking and quota regressions. No network calls."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import llm

ROOT = Path(__file__).resolve().parents[1]


def pdf_agent():
    spec = importlib.util.spec_from_file_location("bounded_pdf_claim", ROOT / "agent/PDF agent/claim_agent.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pdf_response(module, page, text):
    data = {key: None for key in module.SINGLE_FIELDS}
    data.update({key: [] for key in module.LIST_FIELDS})
    if "1850 EUR" in text:
        data["estimate_amount"] = {"value": "1850 EUR", "source_quote": "1850 EUR", "page_number": page}
    return data


def test_chunking_keeps_every_character_and_rejects_excess():
    text = ("Invoice line\n" * 1700) + "1850 EUR"
    chunks = llm.text_chunks(text)
    assert "".join(chunks) == text
    assert max(map(len, chunks)) <= llm.CHUNK_CHARACTERS
    with pytest.raises(ValueError, match="split"):
        llm.text_chunks("x" * (llm.CHUNK_CHARACTERS * llm.MAX_DOCUMENT_CHUNKS + 1))


def test_pdf_chunks_preserve_page_and_do_not_overwrite_env(monkeypatch):
    monkeypatch.setenv("GROQ_MODEL", "test-model-kept")
    module = pdf_agent()
    calls = []
    def infer(stage, instructions, document, schema):
        calls.append(document[0])
        return pdf_response(module, document[0]["page_number"], document[0]["text"])
    monkeypatch.setattr(module, "request_json", infer)
    result = module.extract_claim([{"page_number": 7, "text": "ordinary line\n" * 900 + "1850 EUR"}])
    assert len(calls) > 1
    assert result["estimate_amount"]["page_number"] == 7
    assert result["estimate_amount"]["value"] == "1850 EUR"
    import os
    assert os.environ["GROQ_MODEL"] == "test-model-kept"


def test_conflicting_pdf_totals_require_review_instead_of_guessing():
    module = pdf_agent()
    parts = [module.validate_claim(pdf_response(module, 1, "1850 EUR"), {1: "1850 EUR"})]
    second = pdf_response(module, 2, "1850 EUR")
    second["estimate_amount"] = {"value": "2000 EUR", "page_number": 2, "source_quote": "2000 EUR"}
    parts.append(module.validate_claim(second, {2: "2000 EUR"}))
    result = module.merge_claims(parts)
    assert result["estimate_amount"] is None
    assert result["ambiguous_fields"] == ["estimate_amount"]


def test_pdf_recovers_missing_total_from_exact_label_and_page(monkeypatch):
    module = pdf_agent()
    monkeypatch.setattr(module, "request_json", lambda *args: pdf_response(module, 1, ""))
    result = module.extract_claim([{"page_number": 3, "text": "Repair estimate\nMontant total TTC: 1850 EUR"}])
    assert result["estimate_amount"] == {"page_number": 3, "value": "1850 EUR", "source_quote": "Montant total TTC: 1850 EUR"}
    assert module.explicit_repair_total({1: "Montant total TTC: 1850 EUR", 2: "Montant total TTC: 2000 EUR"}) is None


def test_small_pdf_pages_share_one_request_without_losing_page_ids(monkeypatch):
    module = pdf_agent()
    calls = []
    def infer(stage, instructions, document, schema):
        calls.append(document)
        page = next(item for item in document if "1850 EUR" in item["text"])
        return pdf_response(module, page["page_number"], page["text"])
    monkeypatch.setattr(module, "request_json", infer)
    pages = [{"page_number": i, "text": "Short page." if i < 20 else "1850 EUR"} for i in range(1, 21)]
    result = module.extract_claim(pages)
    assert len(calls) == 1
    assert len(calls[0]) == 20
    assert result["estimate_amount"]["page_number"] == 20


def test_pdf_rejects_fabricated_quotes():
    module = pdf_agent()
    result = module.validate_claim(pdf_response(module, 1, "1850 EUR"), {1: "No estimate supplied"})
    assert result["estimate_amount"] is None
    assert result["unverified_fields"] == ["estimate_amount"]


def test_missing_optional_accident_date_on_estimate_is_not_an_extraction_failure(monkeypatch, tmp_path):
    from app.readers import pdf_reader
    from app import capabilities
    from app.validation import ResolvedAttachment
    import sys
    module = pdf_agent()
    text = "Total repair amount: 1850 EUR"
    facts = module.validate_claim(pdf_response(module, 1, text), {1: text})
    monkeypatch.setitem(sys.modules, "claim_agent", SimpleNamespace(extract_claim=lambda pages: facts))
    monkeypatch.setattr(pdf_reader, "read_document", lambda *args, **kwargs: {"pages": [{"page_number": 1, "status": "ok", "text": text}]})
    monkeypatch.setattr(pdf_reader, "probe", lambda: {
        "ocr": capabilities.Capability("ocr", False, "test"),
        "pdf_llm": capabilities.Capability("pdf_llm", True, "test")})
    path = tmp_path / "estimate.pdf"
    path.touch()
    result = pdf_reader.extract([ResolvedAttachment(type="pdf", path=path, exists=True)])
    assert result.used == "llm"
    assert not result.issues
    assert result.evidences[0].attributes["page_number"] == 1


def test_reasoning_payload_omits_ui_and_repeats_quotes_only_once():
    clause = {"clause_id": "C-01", "document": "contract.md", "page": 1, "quote": "Distinct collision coverage clause."}
    context = {"claim_id": "test", "evidence": [{"evidence_id": "ev-one", "data": {
        "value": "dent", "source_quote": "dent", "unverified_fields": ["incident_date"]}}],
        "contract_reasoning": {"applicable_clauses": [clause]},
        "fraud_analysis": {"applicable_clauses": [clause]}, "cited_clauses": [clause],
        "photos": [{"preview_url": "data:image/jpeg;base64," + "x" * 100000}],
        "expected": {"decision": "covered"}, "report_display": {"unused": True}}
    content = llm.prompt_json(context, "auditor")
    assert content.count(clause["quote"]) == 1
    assert "data:image" not in content and '"expected"' not in content
    assert "unverified_fields" in content and "incident_date" in content
    assert json.loads(content)["contract_reasoning"]["applicable_clause_ids"] == ["C-01"]


def test_oversized_reasoning_context_is_rejected_not_truncated():
    with pytest.raises(ValueError, match="No facts were truncated"):
        llm.prompt_json({"evidence": [{"data": {"source_quote": "x" * 50000}}]}, "cr")


def test_conflicting_canonical_quotes_are_rejected():
    with pytest.raises(ValueError, match="Conflicting"):
        llm.prompt_json({"clauses": [{"clause_id": "C-01", "quote": "covered"},
                                     {"clause_id": "C-01", "quote": "excluded"}]}, "cr")


def test_request_uses_one_bounded_schema_request_and_local_validation(monkeypatch):
    import groq
    monkeypatch.setenv("GROQ_REQUEST_INTERVAL_SECONDS", "0")
    calls = []
    class Client:
        def __init__(self, **kwargs):
            assert kwargs["max_retries"] == 0
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(usage=None, choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content='{"ok":true}'))])
    monkeypatch.setattr(groq, "Groq", Client)
    monkeypatch.setattr(llm, "settings", lambda stage: ("test-key", "test-model"))
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"], "additionalProperties": False}
    assert llm.request_json("text", "extract facts", {"text": "input"}, schema) == {"ok": True}
    assert calls[0]["max_completion_tokens"] == 3000
    assert calls[0]["response_format"]["json_schema"]["strict"] is True
    with llm.offline(), pytest.raises(ValueError, match="disabled"):
        llm.request_json("text", "extract facts", {}, schema)
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("primary_status", "fallback_status", "uses_fallback"),
    [(200, 200, False), (429, 200, True), (503, 200, True), (400, 200, False), (429, 429, True)],
)
def test_groq_fallback_reuses_request_only_when_primary_is_unavailable(
    monkeypatch, primary_status, fallback_status, uses_fallback
):
    import groq
    import httpx

    monkeypatch.setenv("GROQ_REQUEST_INTERVAL_SECONDS", "0")
    calls = []

    class Client:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def create(self, *, model, **request):
            calls.append((model, request))
            status = primary_status if model == llm.PRIMARY_GROQ_MODEL else fallback_status
            if status != 200:
                # A long quota reset must not delay fallback.
                response = httpx.Response(status, request=httpx.Request("POST", "https://example.test"),
                                          headers={"retry-after": "600"} if status == 429 else {})
                raise groq.APIStatusError("Provider request failed", response=response, body=None)
            choice = SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="{}"))
            return SimpleNamespace(usage=None, choices=[choice])

    monkeypatch.setattr(groq, "Groq", Client)
    monkeypatch.setattr(llm, "settings", lambda stage: ("test-key", llm.PRIMARY_GROQ_MODEL))
    if primary_status == 200 or (uses_fallback and fallback_status == 200):
        assert llm.request_json("cr", "Assess coverage", {"claim_id": "test"}, {"type": "object"}) == {}
    else:
        with pytest.raises(ValueError, match="Groq cr request failed"):
            llm.request_json("cr", "Assess coverage", {"claim_id": "test"}, {"type": "object"})
    expected_models = [llm.PRIMARY_GROQ_MODEL]
    if uses_fallback:
        expected_models.append(llm.FALLBACK_GROQ_MODEL)
        assert calls[0][1] == calls[1][1]
    assert [model for model, _ in calls] == expected_models


def test_groq_paces_requests_and_honors_short_retry_after(monkeypatch):
    import groq
    import httpx
    from app import observability

    clock = [100.0]
    starts = []
    monkeypatch.setenv("GROQ_REQUEST_INTERVAL_SECONDS", "16")
    monkeypatch.setattr(observability, "_next_request_at", {})
    monkeypatch.setattr(observability, "perf_counter", lambda: clock[0])

    def sleep(seconds):
        clock[0] += seconds

    monkeypatch.setattr(observability, "sleep", sleep)

    def create(*, model):
        starts.append((model, clock[0]))
        if len(starts) == 1:
            response = httpx.Response(429, request=httpx.Request("POST", "https://example.test"),
                                      headers={"retry-after": "20"})
            raise groq.APIStatusError("Rate limited", response=response, body=None)
        return "ok"

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    assert llm._request_on_model(client, llm.PRIMARY_GROQ_MODEL, {}) == "ok"
    assert llm._request_on_model(client, llm.FALLBACK_GROQ_MODEL, {}) == "ok"
    assert llm._request_on_model(client, llm.PRIMARY_GROQ_MODEL, {}) == "ok"
    assert starts == [(llm.PRIMARY_GROQ_MODEL, 100), (llm.PRIMARY_GROQ_MODEL, 120),
                      (llm.FALLBACK_GROQ_MODEL, 120), (llm.PRIMARY_GROQ_MODEL, 136)]


def test_demo_cache_is_offline_and_invalidates_when_files_change(tmp_path, monkeypatch):
    from app import api
    source = tmp_path / "claim.json"
    source.write_text("{}")
    meta = {"path": source, "claim": {"attachments": []}}
    calls = []
    def run(*args, **kwargs):
        assert not llm.network_enabled()
        result = object()
        calls.append(result)
        return result
    monkeypatch.setattr(api, "run_claim", run)
    api._DEMO_RESULTS.clear()
    a = api._demo_result(meta, "TEST-CACHE")
    assert api._demo_result(meta, "TEST-CACHE") is a
    assert len(calls) == 1
    source.write_text('{"changed":true}')
    assert api._demo_result(meta, "TEST-CACHE") is not a
    assert len(calls) == 2
    api._DEMO_RESULTS.clear()
