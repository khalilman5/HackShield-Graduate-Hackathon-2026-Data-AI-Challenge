"""Capability probe: what this machine can actually run.

The UI and the orchestrator both need the same answer, and it must be honest:
a missing API key, a missing model file or a missing Tesseract binary is a named
limitation with a reason, never a silent fallback that pretends to have read a
document.
"""

from __future__ import annotations

import importlib.util
import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
IMAGE_WEIGHTS = (
    REPO_ROOT / "agent" / "Image agent" / "image_agent" / "weights" / "claimlens_best.pt"
)
OCR_MODELS = REPO_ROOT / "agent" / "PDF agent" / "models" / "tessdata"
RAG_MODEL = REPO_ROOT / "agent" / "RAG" / "models" / "multilingual-e5-small"
RAG_INDEX = REPO_ROOT / "agent" / "RAG" / "indexes" / "contracts.json"


def _module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _groq_key() -> str:
    # Use the same local configuration as the standalone extraction agents.
    from dotenv import dotenv_values
    return (os.getenv("GROQ_API_KEY") or dotenv_values(REPO_ROOT / ".env").get("GROQ_API_KEY") or "").strip()


@dataclass(frozen=True)
class Capability:
    name: str
    available: bool
    detail: str


def probe() -> dict[str, Capability]:
    """Return one capability per AI reader, with the exact reason it is off."""
    key = _groq_key()
    has_key = bool(key) and key != "YOUR_API_KEY_HERE"

    return {
        "text_llm": Capability(
            name="text_llm", available=has_key and _module("groq"),
            detail="Groq quoted text extraction" if has_key and _module("groq") else "Text rule reader available; configure GROQ_API_KEY for Groq extraction",
        ),
        "vision": Capability(
            name="vision",
            available=_module("torch") and _module("ultralytics") and IMAGE_WEIGHTS.is_file(),
            detail=(
                "YOLO claimlens_best.pt, CPU"
                if _module("torch") and _module("ultralytics") and IMAGE_WEIGHTS.is_file()
                else "install torch and ultralytics, and keep the weights file"
            ),
        ),
        "pdf_llm": Capability(
            name="pdf_llm",
            available=has_key and _module("groq") and _module("pdfplumber"),
            detail=(
                "Groq extracts quoted fields from PDF text"
                if has_key and _module("groq") and _module("pdfplumber")
                else "set GROQ_API_KEY to enable the language-model PDF reader"
            ),
        ),
        "ocr": Capability(
            name="ocr",
            available=_module("tesserocr") and OCR_MODELS.is_dir(),
            detail=(
                "Tesseract fra+eng for scanned pages"
                if _module("tesserocr") and OCR_MODELS.is_dir()
                else "install tesserocr and the Tesseract binary to read scans"
            ),
        ),
        "audio": Capability(
            name="audio",
            available=has_key and _module("groq"),
            detail=(
                "Groq whisper-large-v3-turbo transcribes audio"
                if has_key and _module("groq")
                else "set GROQ_API_KEY, or attach a sidecar transcript"
            ),
        ),
        "rag": Capability(
            name="rag",
            available=_module("transformers") and RAG_MODEL.is_dir() and RAG_INDEX.is_file(),
            detail=(
                "e5 embeddings plus BM25 retrieve clauses"
                if _module("transformers") and RAG_MODEL.is_dir() and RAG_INDEX.is_file()
                else "run the RAG download and index steps; keyword retrieval is used meanwhile"
            ),
        ),
    }


def as_dict() -> dict[str, dict]:
    return {
        name: {"available": item.available, "detail": item.detail}
        for name, item in probe().items()
    }


def require(name: str) -> None:
    """Raise a named error when a reader is requested but unavailable."""
    item = probe().get(name)
    if item is None:
        raise ValueError(f"unknown capability {name!r}")
    if not item.available:
        raise RuntimeError(f"{name}_unavailable: {item.detail}")


def reader_path(name: str) -> Path:
    """Resolve the collaborator's package directory without hard-coding it twice."""
    del name
    return REPO_ROOT / "agent" / "Image agent"
