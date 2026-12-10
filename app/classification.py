"""Route claim inputs using the same keys, order and presence rules as the JS version."""

JS_WHITESPACE = "\u0009\u000a\u000b\u000c\u000d\u0020\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"


def trim_text(text):
    return text.strip(JS_WHITESPACE)


def classify_claim(claim):
    return [
        {"inputKey": "form", "type": "Claim form", "agent": "Form agent", "hasInput": True},
        {"inputKey": "description", "type": "Written description", "agent": "Text agent", "hasInput": bool(trim_text(claim["description"]))},
        {"inputKey": "images", "type": "Damage images", "agent": "Image agent", "hasInput": len(claim["images"]) > 0},
        {"inputKey": "audio", "type": "Audio statement", "agent": "Audio agent", "hasInput": len(claim["audio"]) > 0},
        {"inputKey": "documents", "type": "PDF documents", "agent": "PDF agent", "hasInput": len(claim["documents"]) > 0},
    ]


classifyClaim = classify_claim
