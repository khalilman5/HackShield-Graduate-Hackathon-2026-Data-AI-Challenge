"""Map inputs to their handlers. Content checks belong to validation and the readers."""

from pathlib import Path


ATTACHMENT_ROUTES = {
    ".svg": "image", ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
    ".pdf": "pdf", ".txt": "document", ".md": "document",
    ".wav": "audio", ".mp3": "audio", ".m4a": "audio", ".ogg": "audio", ".webm": "audio",
}

ATTACHMENT_AGENTS = {"image": "Image agent", "pdf": "PDF agent", "document": "Text agent", "audio": "Audio agent"}


def attachment_route(path):
    return ATTACHMENT_ROUTES.get(Path(path).suffix.lower())


def classify_attachment(path):
    return ATTACHMENT_AGENTS.get(attachment_route(path))


def trim_text(text):
    return text.strip().strip("\ufeff").strip()


def classify_claim(claim):
    return [
        {"inputKey": "form", "type": "Claim form", "agent": "Orchestrator", "hasInput": True},
        {"inputKey": "description", "type": "Written description", "agent": "Text agent", "hasInput": bool(trim_text(claim["description"]))},
        {"inputKey": "images", "type": "Damage images", "agent": "Image agent", "hasInput": len(claim["images"]) > 0},
        {"inputKey": "audio", "type": "Audio statement", "agent": "Audio agent", "hasInput": len(claim["audio"]) > 0},
        {"inputKey": "documents", "type": "Documents", "agent": "Text or PDF agent by extension", "hasInput": len(claim["documents"]) > 0},
    ]


classifyClaim = classify_claim
