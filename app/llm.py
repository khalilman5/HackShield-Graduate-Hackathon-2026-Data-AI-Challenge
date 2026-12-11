"""Small, bounded Groq requests shared by extraction and reasoning agents."""
from contextlib import contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_PROMPT_BYTES = 48_000
CHUNK_CHARACTERS = 8_000
MAX_DOCUMENT_CHUNKS = 12
PRIMARY_GROQ_MODEL = "openai/gpt-oss-120b"
FALLBACK_GROQ_MODEL = "openai/gpt-oss-20b"
MAX_RATE_LIMIT_WAIT_SECONDS = 30
_network = ContextVar("claim_llm_network", default=True)


def network_enabled():
    return _network.get()


@contextmanager
def offline():
    token = _network.set(False)
    try:
        yield
    finally:
        _network.reset(token)


def settings(stage, root=ROOT):
    from dotenv import dotenv_values
    config = {}
    for path in [root / "agent/PDF agent/.env", root / ".env"]:
        if path.is_file():
            config.update({key: value for key, value in dotenv_values(path).items() if value})
    def get(key, default=""):
        return os.environ.get(key) or config.get(key) or default
    return get("GROQ_API_KEY").strip(), get(stage.upper() + "_MODEL", get("GROQ_MODEL", PRIMARY_GROQ_MODEL))


def text_chunks(text):
    """Bound each request without silently losing any input characters."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Provide nonempty source text.")
    if len(text) > CHUNK_CHARACTERS * MAX_DOCUMENT_CHUNKS:
        raise ValueError("Document exceeds the extraction limit; split it into smaller files.")
    chunks = []
    while text:
        end = min(len(text), CHUNK_CHARACTERS)
        if end < len(text):
            boundary = text.rfind("\n", end // 2, end)
            if boundary < 0:
                boundary = text.rfind(" ", end // 2, end)
            if boundary >= 0:
                end = boundary + 1
        chunks.append(text[:end])
        text = text[end:]
    return chunks


def compact_context(context, stage):
    """Keep evidence/uncertainty; omit UI data and repeat each clause quote once."""
    allowed = {"claim_id", "evidence", "clauses", "retrieval_warnings", "contract_documents", "validation_feedback"}
    if stage in {"auditor", "arbiter", "letter"}:
        allowed |= {"contract_reasoning", "fraud_analysis", "cited_clauses", "processing_errors"}
    if stage in {"arbiter", "letter"}:
        allowed.add("coherence_audit")
    if stage == "letter":
        allowed |= {"final_decision", "language_signals"}
    result = {key: value for key, value in context.items() if key in allowed}
    if isinstance(result.get("validation_feedback"), dict):
        # Keep the failure explanation, not a second full copy of rejected analyses.
        result["validation_feedback"] = {"error": result["validation_feedback"].get("error", "Invalid draft")}
    registry = {}
    def clause(item):
        identifier = item.get("clause_id")
        if not identifier or not isinstance(item.get("quote"), str):
            raise ValueError("Prompt clause needs an ID and source quote.")
        entry = {key: value for key, value in item.items() if key not in {
            "source", "retrieval_score", "semantic_similarity", "keyword_score", "matched_query_ids", "related_evidence_ids"}}
        if identifier in registry and any(registry[identifier].get(key) != entry.get(key)
                                          for key in ("quote", "document", "page")):
            raise ValueError("Conflicting source quotes or provenance for the same clause ID.")
        registry[identifier] = entry
        return identifier
    def walk(value):
        if isinstance(value, list):
            return [walk(item) for item in value]
        if not isinstance(value, dict):
            return value
        out = {}
        for key, item in value.items():
            if key in {"photos", "preview_url", "report_display"}:
                continue
            if key in {"clauses", "cited_clauses", "applicable_clauses"} and isinstance(item, list):
                out["applicable_clause_ids" if key == "applicable_clauses" else "clause_ids"] = [clause(c) for c in item]
            elif key == "claim" and value.get("description") == item:
                continue
            else:
                out[key] = walk(item)
        return out
    result = walk(result)
    if registry:
        result["clauses"] = list(registry.values())
    return result


def prompt_json(context, stage):
    result = compact_context(context, stage) if stage not in {"pdf", "text"} else context
    content = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    if len(content.encode("utf-8")) > MAX_PROMPT_BYTES:
        raise ValueError(f"{stage} input exceeds the prompt limit; split the document or review this claim manually. No facts were truncated.")
    return content


def _retry_after(error):
    if getattr(error, "status_code", None) == 429:
        try:
            delay = float(error.response.headers.get("retry-after", ""))
        except ValueError:
            return None
        if 0 <= delay < float("inf"):
            return delay
    return None


def _request_on_model(client, model, parameters):
    from groq import APIError
    from .observability import before_request, defer_requests

    for attempt in range(2):
        before_request(model)
        try:
            return client.chat.completions.create(model=model, **parameters)
        except APIError as error:
            delay = _retry_after(error)
            if attempt or delay is None or delay > MAX_RATE_LIMIT_WAIT_SECONDS:
                raise
            defer_requests(model, delay)


def request_json(stage, instructions, payload, schema, output_tokens=3000):
    if not network_enabled():
        raise ValueError("External model calls are disabled for this run.")
    key, model = settings(stage)
    if not key or key == "YOUR_API_KEY_HERE":
        raise ValueError("Set GROQ_API_KEY in the root .env file or environment.")
    content = prompt_json(payload, stage)
    # Import lazily: the local rule pipeline can run without the optional SDK.
    from groq import Groq, APIError
    from .observability import record_usage
    from jsonschema import Draft202012Validator, ValidationError
    models = (model, FALLBACK_GROQ_MODEL) if model == PRIMARY_GROQ_MODEL else (model,)
    failures = []
    parameters = {
        "temperature": 0, "max_completion_tokens": output_tokens,
        "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": content}],
        "response_format": {"type": "json_schema", "json_schema": {"name": stage + "_facts", "strict": True, "schema": schema}},
    }
    with Groq(api_key=key, timeout=90, max_retries=0) as client:
        for selected_model in models:
            try:
                response = _request_on_model(client, selected_model, parameters)
                break
            except APIError as error:
                status = getattr(error, "status_code", None)
                failure = f"HTTP {status}" if status is not None else "connection error"
                delay = _retry_after(error)
                if delay is not None:
                    failure += f", retry after {delay:g} s"
                failures.append(f"{selected_model}: {failure}")
                unavailable = status is None or status in {408, 429} or 500 <= status < 600
                if selected_model != PRIMARY_GROQ_MODEL or not unavailable:
                    raise ValueError(f"Groq {stage} request failed ({', '.join(failures)}).") from None
    record_usage(response, stage)
    try:
        choice = response.choices[0]
        if choice.finish_reason != "stop":
            raise ValueError("Incomplete model response.")
        def pairs(items):
            result = {}
            for name, value in items:
                if name in result:
                    raise ValueError("Duplicate JSON key in model response.")
                result[name] = value
            return result
        def invalid(value):
            raise ValueError("Nonfinite number in model response.")
        result = json.loads(choice.message.content, object_pairs_hook=pairs, parse_constant=invalid)
        Draft202012Validator(schema).validate(result)
    except (AttributeError, IndexError, TypeError, ValueError, ValidationError) as error:
        raise ValueError(f"Groq {stage} returned an incomplete or invalid JSON response.") from error
    return result
