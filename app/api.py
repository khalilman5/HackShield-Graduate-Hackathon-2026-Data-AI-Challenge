"""Server API for the VeriClaim intake and review app.

This module is the only server the UI needs. It serves the interface, the seeded
example cases, the review dossiers, the upload endpoint and live audio
transcription. The pipeline itself stays where it was: deterministic coordinator,
blind arbiter, validated evidence.

Routes
------
``GET /``                    the single-page app
``GET /api/health``          app status and live AI capability probe
``GET /api/cases``            the four published cases and the holdout count
``GET /api/claims``           a summary row for every seeded claim
``GET /api/claims/{id}``      the full dossier: claim, EvidenceStore, decision
``POST /api/claims``          upload a claim and run the pipeline
``POST /api/transcribe``      transcribe one microphone clip for the intake form
``GET /api/export/{id}``      one downloaded JSON bundle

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

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import capabilities
from .agents.audio import WHISPER_MODEL, transcribe as transcribe_clip
from .loader import load_policies, resolve_policy
from .models import Claim
from .orchestrator import run_claim
from .web import render_app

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

AUDIO_SUFFIXES = {".wav", ".mp3", ".m4a", ".ogg", ".webm"}
ALLOWED_UPLOADS = {
    ".pdf": "pdf",
    ".txt": "document",
    ".md": "document",
    ".svg": "image",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    **{suffix: "audio" for suffix in AUDIO_SUFFIXES},
}
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_TOTAL_BYTES = 60 * 1024 * 1024

_CACHE: dict[str, dict[str, Any]] = {}


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _cases() -> dict[str, dict[str, Any]]:
    """Every seeded claim, keyed by id, with its source set."""
    if "cases" in _CACHE:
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
    return cases


def _dossier(claim_id: str) -> dict[str, Any]:
    cases = _cases()
    if claim_id not in cases:
        raise HTTPException(status_code=404, detail=f"Dossier inconnu : {claim_id}")
    meta = cases[claim_id]
    result = run_claim(meta["path"], claim_id=claim_id)
    return _payload(result, meta["claim"], meta["set"], meta["expected"])


def _payload(
    result,
    claim: dict,
    source_set: str,
    expected: dict | None = None,
) -> dict[str, Any]:
    decision = result.decision
    report = decision.citation_report
    return {
        "claim": claim,
        "set": source_set,
        "expected": expected,
        "evidence_store": result.store.model_dump(mode="json"),
        "decision": decision.as_dict(),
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
    declared = incident.get("estimated_amount_eur")
    return {
        "claim_id": claim_id,
        "incident_date": incident.get("date"),
        "description": incident.get("description"),
        "incident_type": incident.get("type"),
        "declared_amount_eur": declared
        if declared is not None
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
    return f"{safe}{suffix}"


def _checked_size(filename: str, body: bytes, total: int) -> int:
    if not body:
        raise HTTPException(status_code=422, detail=f"{filename} est vide.")
    if len(body) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"{filename} dépasse 20 Mo.")
    total += len(body)
    if total > MAX_TOTAL_BYTES:
        raise HTTPException(
            status_code=413,
            detail="L'envoi dépasse la limite totale de 60 Mo.",
        )
    return total


def _attachment_type(kind: str, suffix: str) -> str:
    if kind != "pdf":
        return kind
    return "pdf" if suffix == ".pdf" else "document"


async def _save_uploads(workdir: Path, groups) -> list[dict[str, str]]:
    attachments: list[dict[str, str]] = []
    total = 0
    for group, kind in groups:
        for upload in group:
            suffix = Path(upload.filename or "").suffix.lower()
            if suffix not in ALLOWED_UPLOADS:
                raise HTTPException(
                    status_code=422,
                    detail=f"{upload.filename} n'est pas un type de fichier accepté.",
                )
            body = await upload.read()
            total = _checked_size(upload.filename or "fichier", body, total)
            safe_name = _safe_name(upload.filename or "", len(attachments) + 1, suffix)
            (workdir / safe_name).write_bytes(body)
            attachments.append(
                {
                    "type": _attachment_type(kind, suffix),
                    "path": safe_name,
                    "original_name": upload.filename or safe_name,
                    "media_type": ALLOWED_UPLOADS[suffix],
                }
            )
    return attachments


def _claim_payload(reference: str, attachments: list[dict[str, str]], form: dict) -> dict:
    coverage = form["coverage"]
    incident = {
        "date": form["incident_date"],
        "description": form["description"],
        "estimated_amount_eur": form["estimated_amount_eur"],
        "type": form["incident_type"] or "collision",
    }
    if form["location"]:
        incident["location"] = form["location"]
    return {
        "claim_id": reference,
        "incident": incident,
        "policy": {
            "policy_id": form["policy_id"] or "POL-UPLOAD",
            "coverage": coverage,
            "deductible_eur": form["deductible_eur"],
        },
        "attachments": [
            {"type": item["type"], "path": item["path"]} for item in attachments
        ],
    }


def _coverage_tokens(coverage: str) -> list[str]:
    tokens = [item.strip() for item in coverage.replace(";", ",").split(",")]
    tokens = [item for item in tokens if item]
    if not tokens:
        raise HTTPException(
            status_code=422,
            detail="Choisissez au moins une garantie.",
        )
    return tokens


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return render_app()


def _health_payload() -> dict[str, Any]:
    try:
        count = len(_cases())
    except Exception:  # noqa: BLE001 - health must still answer
        count = 0
    return {
        "status": "ok",
        "claims": count,
        "capabilities": capabilities.as_dict(),
    }


@app.get("/health")
def health() -> dict[str, Any]:
    return _health_payload()


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    return _health_payload()


def _summary_rows() -> list[dict[str, Any]]:
    return [
        _summary(
            claim_id,
            meta["claim"],
            run_claim(meta["path"], claim_id=claim_id),
            meta["set"],
            meta["expected"],
        )
        for claim_id, meta in _cases().items()
    ]


@app.get("/api/cases")
def cases() -> dict[str, Any]:
    rows = _summary_rows()
    return {
        "published": [item for item in rows if item["set"] == "published"],
        "holdout": [item for item in rows if item["set"] == "holdout"],
        "capabilities": capabilities.as_dict(),
    }


@app.get("/api/claims")
def claims() -> dict[str, Any]:
    return {"claims": _summary_rows()}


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
async def transcribe(file: UploadFile = File(...)) -> dict[str, str]:
    """Transcribe one short microphone clip for the intake description."""
    suffix = Path(file.filename or "clip.webm").suffix.lower() or ".webm"
    if suffix not in AUDIO_SUFFIXES:
        raise HTTPException(
            status_code=422,
            detail="Format audio non pris en charge. Utilisez WAV, MP3, M4A, OGG ou WEBM.",
        )
    body = await file.read()
    if not body:
        raise HTTPException(status_code=422, detail="L'enregistrement est vide.")
    if len(body) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="L'enregistrement dépasse la limite de 20 Mo.",
        )
    if not capabilities.probe()["audio"].available:
        raise HTTPException(
            status_code=503,
            detail="La transcription audio n'est pas activée sur ce poste.",
        )

    workdir = Path(tempfile.mkdtemp(prefix="vericlaim-audio-"))
    try:
        clip = workdir / f"clip{suffix}"
        clip.write_bytes(body)
        text = transcribe_clip(clip)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    if not text:
        raise HTTPException(
            status_code=503,
            detail="La transcription a échoué. Réessayez ou joignez un fichier avec son transcript.",
        )
    return {"text": text, "model": WHISPER_MODEL}


@app.post("/api/claims")
async def create_claim(
    claim_id: str = Form(""),
    incident_date: str = Form(...),
    description: str = Form(...),
    location: str = Form(""),
    incident_type: str = Form("collision"),
    estimated_amount_eur: float = Form(...),
    policy_id: str = Form("POL-UPLOAD"),
    coverage: str = Form("collision_damage"),
    deductible_eur: float = Form(300.0),
    images: list[UploadFile] = File(default=[]),
    documents: list[UploadFile] = File(default=[]),
    audio: list[UploadFile] = File(default=[]),
) -> JSONResponse:
    """Run one uploaded claim through the same pipeline as the seeded cases."""
    coverage_list = _coverage_tokens(coverage)
    if estimated_amount_eur < 0:
        raise HTTPException(
            status_code=422,
            detail="Le montant déclaré ne peut pas être négatif.",
        )

    reference = (claim_id or f"CLM-APP-{uuid.uuid4().hex[:6].upper()}").strip()
    workdir = Path(tempfile.mkdtemp(prefix="vericlaim-"))
    try:
        attachments = await _save_uploads(
            workdir,
            ((images, "image"), (documents, "pdf"), (audio, "audio")),
        )
        payload = _claim_payload(
            reference,
            attachments,
            {
                "coverage": coverage_list,
                "incident_date": incident_date,
                "description": description,
                "location": location,
                "incident_type": incident_type,
                "estimated_amount_eur": estimated_amount_eur,
                "policy_id": policy_id,
                "deductible_eur": deductible_eur,
            },
        )
        claim_path = workdir / "claim.json"
        claim_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        claim_document = Claim.model_validate(payload)
        policy = resolve_policy(claim_document, load_policies(None))
        result = run_claim(claim_path, policy_document=POLICY_DOC, claim_id=reference)
        result_payload = _payload(result, payload, "upload", None)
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
