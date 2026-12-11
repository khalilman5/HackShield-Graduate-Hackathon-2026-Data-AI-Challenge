"""Server API for the VeriClaim intake and review app.

This module is the only server the UI needs. It serves the interface, the seeded
example cases, the review dossiers, and the upload endpoint. The pipeline itself
stays where it was: deterministic coordinator, blind arbiter, validated evidence.

Routes
------
``GET /``                 the single-page app
``GET /api/health``       app status and live AI capability probe
``GET /api/cases``        the four published cases and the holdout count
``GET /api/metrics``      published offline benchmark results
``GET /api/claims``       a summary row for every seeded claim
``GET /api/claims/{id}``  the full dossier: claim, EvidenceStore, decision
``POST /api/claims``      upload a claim and run the pipeline
``GET /api/export/{id}``  one downloaded JSON bundle

The upload endpoint writes into a temporary directory, never into the dataset.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any
from threading import RLock

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import capabilities
from .loader import load_policies, resolve_policy
from .models import Claim
from .orchestrator import form_to_json, run_claim
from .web import render_app
from .llm import offline
from .observability import collect
from .agents.audio import transcribe as transcribe_clip, WHISPER_MODEL
from starlette.concurrency import run_in_threadpool

REPO_ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"
HOLDOUT = REPO_ROOT / "data" / "holdout" / "claims.json"
EXPECTED = REPO_ROOT / "data" / "synthetic-dataset" / "expected-results.json"
POLICY_DOC = (
    REPO_ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
)

app = FastAPI(title="VeriClaim", docs_url="/api/docs", redoc_url=None)
app.mount(
    "/static",
    StaticFiles(directory=str(REPO_ROOT / "app" / "static")),
    name="static",
)

ALLOWED_UPLOADS = {
    ".pdf": "pdf",
    ".txt": "document",
    ".md": "document",
    ".svg": "image",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".wav": "audio",
    ".mp3": "audio",
    ".m4a": "audio",
    ".ogg": "audio",
}
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_TOTAL_BYTES = 60 * 1024 * 1024

_CACHE: dict[str, dict[str, Any]] = {}
_DEMO_RESULTS: dict[tuple, Any] = {}
_DEMO_LOCK = RLock()


def _demo_result(meta, claim_id):
    """Examples never spend Groq quota on page load; cache until a source changes."""
    paths = [meta["path"], POLICY_DOC, meta["path"].parent / "policies.json", SYNTHETIC.parent / "policies.json"]
    for item in meta["claim"].get("attachments", []):
        name = item if isinstance(item, str) else item["path"]
        paths.append((meta["path"].parent / name).resolve())
    signature = tuple((str(path), path.stat().st_mtime_ns, path.stat().st_size) for path in paths if path.exists())
    key = (claim_id, signature)
    with _DEMO_LOCK:
        if key not in _DEMO_RESULTS:
            with offline():
                result = run_claim(meta["path"], claim_id=claim_id)
            # Retain only the current snapshot for each demonstration claim.
            for old in list(_DEMO_RESULTS):
                if old[0] == claim_id:
                    del _DEMO_RESULTS[old]
            _DEMO_RESULTS[key] = result
        return _DEMO_RESULTS[key]


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _cases() -> dict[str, dict[str, Any]]:
    """Every seeded claim, keyed by id, with its source set."""
    sources = (SYNTHETIC, HOLDOUT, EXPECTED)
    signature = tuple((str(path), path.stat().st_mtime_ns, path.stat().st_size) for path in sources)
    if "cases" in _CACHE and _CACHE.get("signature") == signature:
        return _CACHE["cases"]

    expected = {item["claim_id"]: item for item in _read_json(EXPECTED)}
    cases: dict[str, dict[str, Any]] = {}
    for path, label in ((SYNTHETIC, "published"), (HOLDOUT, "holdout")):
        for item in _read_json(path):
            cases[item["claim_id"]] = {
                "path": path,
                "claim": item,
                "set": label,
                "expected": expected.get(item["claim_id"]),
            }
    _CACHE["cases"] = cases
    _CACHE["signature"] = signature
    return cases


def _dossier(claim_id: str) -> dict[str, Any]:
    cases = _cases()
    if claim_id not in cases:
        raise HTTPException(status_code=404, detail=f"unknown claim {claim_id}")
    meta = cases[claim_id]
    result = _demo_result(meta, claim_id)
    return _payload(result, meta["claim"], meta["set"], meta["expected"])


def _payload(
    result,
    claim: dict,
    source_set: str,
    expected: dict | None = None,
) -> dict[str, Any]:
    decision = result.decision
    report = decision.citation_report
    from .report_language import report_display
    return {
        "claim": claim,
        "set": source_set,
        "expected": expected,
        "evidence_store": {**result.store.model_dump(mode="json"), **result.reasoning},
        "decision": decision.as_dict(),
        "report_display": report_display(result, claim),
        "citation_report": {
            "valid": report.valid,
            "accepted": report.accepted_ids,
            "rejected": [item.as_log() for item in report.rejected],
        },
        "issues": result.issues,
        "warnings": result.warnings,
        "error_states": result.error_states,
        "readers": result.readers,
        "elapsed_ms": result.elapsed_ms,
        "analysis": {
            "reasoning_engine": "local_nli" if result.local_reasoning else "local_rules",
            "contract_reasoner": "local_nli" if result.local_reasoning else "local_rules",
            "fraud_aggregator": "local_nli" if result.local_reasoning else "local_rules",
            "coherence_auditor": "deterministic_rules",
            "decision_engine": "deterministic_rules",
            "reasoning_error": result.reasoning_error,
        },
    }


def _summary(
    claim_id: str,
    claim: dict,
    result,
    source_set: str,
    expected: dict | None = None,
) -> dict[str, Any]:
    decision = result.decision
    incident = claim.get("incident", {})
    return {
        "claim_id": claim_id,
        "incident_date": incident.get("date"),
        "description": incident.get("description"),
        "incident_type": incident.get("type"),
        "declared_amount_eur": incident.get("estimated_amount_eur")
        if incident.get("estimated_amount_eur") is not None
        else claim.get("estimated_amount_eur"),
        "decision": decision.decision,
        "route": decision.route,
        "fraud_level": decision.fraud_level,
        "fraud_score": decision.fraud_score,
        "eligible_amount_eur": decision.eligible_amount_eur,
        "needs_human_review": decision.needs_human_review,
        "error_states": result.error_states,
        "evidence_count": len(result.store.evidences),
        "citations": list(decision.citations),
        "expected": expected,
        "set": source_set,
    }


def _safe_name(filename: str, index: int, suffix: str) -> str:
    stem = Path(filename or "file").stem.lower()
    safe = re.sub(r"[^a-z0-9]+", "-", stem).strip("-") or f"file-{index}"
    return f"{index}-{safe}{suffix}"


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return render_app()


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "claims": len(_cases_for_health()),
        "capabilities": capabilities.as_dict(),
    }


def _cases_for_health() -> dict[str, Any]:
    try:
        return _cases()
    except Exception:  # noqa: BLE001 - health must still answer
        return {}


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    return health()


@app.get("/api/metrics")
def metrics() -> FileResponse:
    path = REPO_ROOT / "results" / "model-metrics.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="The benchmark snapshot is unavailable.")
    return FileResponse(path, media_type="application/json")


@app.get("/api/cases")
def cases() -> dict[str, Any]:
    rows = []
    for claim_id, meta in _cases().items():
        result = _demo_result(meta, claim_id)
        rows.append(
            _summary(claim_id, meta["claim"], result, meta["set"], meta["expected"])
        )
    published = [item for item in rows if item["set"] == "published"]
    holdout = [item for item in rows if item["set"] == "holdout"]
    return {
        "published": published,
        "holdout": holdout,
        "capabilities": capabilities.as_dict(),
    }


@app.get("/api/claims")
def claims() -> dict[str, Any]:
    rows = []
    for claim_id, meta in _cases().items():
        result = _demo_result(meta, claim_id)
        rows.append(
            _summary(claim_id, meta["claim"], result, meta["set"], meta["expected"])
        )
    return {"claims": rows}


@app.get("/api/claims/{claim_id}")
def claim(claim_id: str) -> dict[str, Any]:
    return _dossier(claim_id)


@app.get("/api/export/{claim_id}")
def export(claim_id: str) -> Response:
    payload = _dossier(claim_id)
    body = json.dumps(payload, ensure_ascii=False, indent=2)
    return Response(
        content=body + "\n",
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{claim_id}-dossier.json"'
        },
    )


@app.post("/api/transcribe")
async def transcribe_upload(file: UploadFile = File(...)):
    """Compatibility route using the same bounded speech reader as the pipeline."""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".wav", ".mp3", ".m4a", ".ogg", ".webm"}:
        raise HTTPException(status_code=422, detail="Unsupported audio format.")
    if not capabilities.probe()["audio"].available:
        raise HTTPException(status_code=503, detail="Audio transcription is not enabled.")
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=422, detail="Audio must be nonempty and at most 20 MB.")
    with tempfile.TemporaryDirectory(prefix="vericlaim-audio-") as directory:
        path = Path(directory) / ("clip" + suffix)
        path.write_bytes(data)
        transcript = await run_in_threadpool(transcribe_clip, path)
    if not transcript:
        raise HTTPException(status_code=503, detail="Audio transcription failed; provide a written statement.")
    return {"text": transcript, "model": WHISPER_MODEL}


@app.post("/api/claims")
async def create_claim(
    claim_id: str = Form(""),
    incident_date: str = Form(...),
    description: str = Form(...),
    location: str = Form(""),
    incident_type: str = Form("collision"),
    incident_type_other: str = Form(""),
    estimated_amount_eur: float = Form(...),
    policy_id: str = Form("POL-UPLOAD"),
    coverage: str = Form("collision_damage"),
    deductible_eur: float = Form(300.0),
    effective_from: str = Form("2026-01-01"),
    effective_to: str = Form("2026-12-31"),
    images: list[UploadFile] = File(default=[]),
    documents: list[UploadFile] = File(default=[]),
    audio: list[UploadFile] = File(default=[]),
) -> JSONResponse:
    """Run one uploaded claim through the same pipeline as the seeded cases."""
    if incident_type == "other":
        incident_type_other = incident_type_other.strip()
        if not incident_type_other or len(incident_type_other) > 120:
            raise HTTPException(status_code=422, detail="Specify the other incident type (1–120 characters).")
        incident_type = incident_type_other
    coverage_list = [
        item.strip() for item in coverage.replace(";", ",").split(",") if item.strip()
    ]
    if not coverage_list:
        raise HTTPException(
            status_code=422,
            detail="Choose at least one policy coverage.",
        )
    if estimated_amount_eur < 0:
        raise HTTPException(status_code=422, detail="The declared amount cannot be negative.")

    reference = (claim_id or f"CLM-APP-{uuid.uuid4().hex[:6].upper()}").strip()
    workdir = Path(tempfile.mkdtemp(prefix="vericlaim-"))
    try:
        attachments: list[dict[str, str]] = []
        total = 0
        for group, kind in ((images, "image"), (documents, "pdf"), (audio, "audio")):
            for upload in group:
                suffix = Path(upload.filename or "").suffix.lower()
                if suffix not in ALLOWED_UPLOADS:
                    raise HTTPException(
                        status_code=422,
                        detail=f"{upload.filename} is not a supported file type.",
                    )
                body = await upload.read(MAX_UPLOAD_BYTES + 1)
                total += len(body)
                if len(body) > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"{upload.filename} is larger than 20 MB.",
                    )
                if total > MAX_TOTAL_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="The upload is larger than the 60 MB total limit.",
                    )
                if not body:
                    raise HTTPException(
                        status_code=422,
                        detail=f"{upload.filename} is empty.",
                    )
                safe_name = _safe_name(upload.filename or "", len(attachments) + 1, suffix)
                (workdir / safe_name).write_bytes(body)
                attachment_type = (
                    kind if kind != "pdf" else ("pdf" if suffix == ".pdf" else "document")
                )
                attachments.append(
                    {
                        "type": attachment_type,
                        "path": safe_name,
                        "original_name": upload.filename or safe_name,
                        "media_type": ALLOWED_UPLOADS[suffix],
                    }
                )

        payload = {
            "claim_id": reference,
            "incident": {
                "date": incident_date,
                "description": description,
                "estimated_amount_eur": estimated_amount_eur,
                "type": incident_type or "collision",
                **({"location": location} if location else {}),
            },
            "policy": {
                "policy_id": policy_id or "POL-UPLOAD",
                "coverage": coverage_list,
                "deductible_eur": deductible_eur,
                "effective_from": effective_from,
                "effective_to": effective_to,
            },
            "attachments": [
                {"type": item["type"], "path": item["path"]} for item in attachments
            ],
        }
        claim_path = workdir / "claim.json"
        claim_document = Claim.model_validate(payload)
        form_to_json(claim_document, claim_path)
        policy = resolve_policy(claim_document, load_policies(None))
        metrics = {}
        with collect(metrics):
            result = await run_in_threadpool(run_claim,
                claim_path, policy_document=POLICY_DOC, claim_id=reference,
                local_reasoning=True)
        result_payload = _payload(result, payload, "upload", None)
        result_payload["analysis"]["provider_calls"] = metrics.get("provider_calls", [])
        from .image_report import photo_report
        result_payload["photos"] = await run_in_threadpool(photo_report, attachments, workdir, result.store.evidences)
        result_payload["attachments"] = attachments
        result_payload["upload"] = {
            "policy": policy.model_dump(mode="json") if policy else None,
            "files": [item["original_name"] for item in attachments],
        }
        return JSONResponse(status_code=201, content=result_payload)

    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - the UI needs a readable failure
        raise HTTPException(status_code=422, detail=str(exc)) from None
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
