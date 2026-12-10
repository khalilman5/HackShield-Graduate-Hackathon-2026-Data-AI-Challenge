"""Route claim inputs using the same keys, order and presence rules as the JS version."""


def classify_claim(claim):
    return [
        {"inputKey": "form", "type": "Claim form", "agent": "Form agent", "hasInput": True},
        {"inputKey": "description", "type": "Written description", "agent": "Text agent", "hasInput": bool(claim["description"].strip())},
        {"inputKey": "images", "type": "Damage images", "agent": "Image agent", "hasInput": len(claim["images"]) > 0},
        {"inputKey": "audio", "type": "Audio statement", "agent": "Audio agent", "hasInput": len(claim["audio"]) > 0},
        {"inputKey": "documents", "type": "PDF documents", "agent": "PDF agent", "hasInput": len(claim["documents"]) > 0},
    ]


classifyClaim = classify_claim
