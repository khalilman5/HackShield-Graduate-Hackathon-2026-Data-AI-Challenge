"""Claim validation rules ported from validation.js, with a local HTTP form adapter.

python app/validation.py --serve --port 8080
Open http://127.0.0.1:8080. The HTML bridge only displays state and sends FormData;
required fields, attachment checks, routing and agent errors are handled in Python.
"""

import argparse
import asyncio
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_FLOOR
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
APP_DIRECTORY = Path(__file__).resolve().parent
if str(APP_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(APP_DIRECTORY))
try:
    from .orchestrator import orchestrate_claim
    from .classification import trim_text
except ImportError:
    from orchestrator import orchestrate_claim
    from classification import trim_text

ATTACHMENT_TYPES = [
    {"key": "images", "label": "image", "mime": re.compile(r"^image/"),
     "extension": re.compile(r"\.(avif|bmp|gif|heic|heif|ico|jpe?g|png|svg|tiff?|webp)$", re.I)},
    {"key": "audio", "label": "audio file", "mime": re.compile(r"^audio/"),
     "extension": re.compile(r"\.(aac|aif[fc]?|flac|m4a|mp3|oga|ogg|opus|wav|weba|wma)$", re.I)},
    {"key": "documents", "label": "PDF", "mime": re.compile(r"^application/pdf$"),
     "extension": re.compile(r"\.pdf$", re.I), "requireExtension": True},
]
FIELD_IDS = {"policy_id": "policy-id", "incident_date": "incident-date", "incident_type": "incident-type",
             "other_incident_type": "other-incident-type", "estimated_amount_eur": "estimated-amount",
             "description": "description", "images": "images", "audio": "audio", "documents": "documents"}


def update_other_incident_field(incident_type):
    show = incident_type == "other"
    return {"hidden": not show, "disabled": not show}


def file_metadata(file):
    if isinstance(file, dict):
        return file
    path = Path(file)
    return {"name": path.name, "size": path.stat().st_size, "type": mimetypes.guess_type(path.name)[0] or ""}


def attachment_error(attachment, files=None):
    """Preserve MIME precedence, fallback extensions, empty checks and first-file errors."""
    files = attachment.get("files", []) if files is None else files
    for file in files:
        meta = file_metadata(file)
        name, size, mime_type = meta["name"], meta["size"], meta.get("type", "")
        if size == 0:
            return f'"{name}" is empty. Choose another file.'
        specific = bool(mime_type and mime_type != "application/octet-stream")
        if ((specific and not attachment["mime"].search(mime_type)) or
                ((not specific or attachment.get("requireExtension")) and not attachment["extension"].search(name))):
            return f'"{name}" is invalid. Choose a valid {attachment["label"]}.'
    return ""


def _amount_error(value):
    if value is None or str(value) == "":
        return "Please fill out this field."
    try:
        amount = Decimal(str(value))
        if not amount.is_finite():
            return "Please enter a number."
        if amount < 0:
            return "Value must be greater than or equal to 0."
        if amount % Decimal("0.01"):
            lower = (amount * 100).to_integral_value(rounding=ROUND_FLOOR) / 100
            upper = lower + Decimal("0.01")
            return f"Please enter a valid value. The two nearest valid values are {lower.normalize():f} and {upper.normalize():f}."
    except (InvalidOperation, ValueError):
        return "Please enter a number."
    return ""


class ValidationSession:
    """Python equivalent of the original form state and validation-run cancellation."""
    def __init__(self, agents=None):
        self.claim_agents = agents
        self.validation_run = 0
        self.fields = {}
        self.errors = {}
        self.status = ""
        self.first_invalid_field = None
        self.claim = None

    def register_claim_agents(self, agents):
        self.claim_agents = agents

    def show_field_error(self, field, message):
        if message:
            self.errors[field] = message
        else:
            self.errors.pop(field, None)
        return {"message": message, "hidden": not bool(message), "ariaInvalid": bool(message)}

    def result(self):
        return {"valid": not bool(self.errors), "errors": dict(self.errors), "status": self.status,
                "firstInvalidField": self.first_invalid_field,
                "otherIncidentField": update_other_incident_field(self.fields.get("incident_type", ""))}

    def clear_validation(self, target):
        self.validation_run += 1
        self.show_field_error("claim-details", "")
        self.show_field_error(target, "")
        self.status = ""
        self.first_invalid_field = None
        return self.result()

    async def validate_claim(self, fields):
        if not isinstance(fields, dict):
            raise ValueError("Submit one claim object.")
        self.validation_run += 1
        run = self.validation_run
        if "incident" in fields:
            # Accept the supplied claims.json structure as well as browser FormData.
            parent = APP_DIRECTORY.parent
            if str(parent) not in sys.path:
                sys.path.insert(0, str(parent))
            from EvidenceStore.evidence_store import validate_claim_record
            validate_claim_record(fields)
            incident = fields["incident"]
            fields = {**fields, "policy_id": fields["policy_id"], "incident_date": incident["date"],
                      "incident_type": incident["type"], "description": incident["description"]}
        form = fields.get("form", fields)
        self.fields = {key: form.get(key, "") for key in FIELD_IDS if key not in {"description", "images", "audio", "documents"}}
        self.fields["description"] = fields.get("description", form.get("description", ""))
        self.errors = {}
        self.first_invalid_field = None
        self.claim = None
        f = self.fields
        checks = [("policy_id", "Enter a policy number." if not trim_text(str(f["policy_id"])) else "")]
        incident_date = str(f["incident_date"])
        date_error = "Please fill out this field." if not incident_date else ""
        if incident_date:
            try:
                date.fromisoformat(incident_date)
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", incident_date):
                    raise ValueError("Invalid date format")
            except ValueError:
                date_error = "Please enter a valid date."
        checks.extend([
            ("incident_date", date_error),
            ("incident_type", "Please select an item in the list." if not f["incident_type"] else ""),
            ("other_incident_type", "Specify the incident type." if f["incident_type"] == "other" and not trim_text(str(f["other_incident_type"])) else ""),
            ("estimated_amount_eur", _amount_error(f["estimated_amount_eur"])),
            ("description", "Describe what happened." if not trim_text(str(f["description"])) else ""),
        ])
        for key, message in checks:
            self.show_field_error(FIELD_IDS[key], message)
        for attachment in ATTACHMENT_TYPES:
            self.show_field_error(attachment["key"], attachment_error(attachment, fields.get(attachment["key"], [])))
        self.first_invalid_field = next(iter(self.errors), None)
        self.status = "Check the highlighted fields." if self.errors else "Claim inputs are valid."
        if not self.errors and self.claim_agents is not None:
            await self.check_with_agents(run, fields)
        return self.result()

    async def check_with_agents(self, run, fields):
        f = self.fields
        form = {"policy_id": trim_text(str(f["policy_id"])), "incident_date": f["incident_date"],
                "incident_type": f["incident_type"], "estimated_amount_eur": float(f["estimated_amount_eur"])}
        if f["incident_type"] == "other":
            form["other_incident_type"] = trim_text(str(f["other_incident_type"]))
        claim = {"form": form, "description": trim_text(str(f["description"])),
                 **{key: list(fields.get(key, [])) for key in ["images", "audio", "documents"]}}
        self.claim = claim
        self.status = "Checking claim inputs…"
        result = await orchestrate_claim(claim, self.claim_agents)
        if run != self.validation_run:
            return self.result()
        failure = result["failure"]
        if not failure:
            self.status = "Claim inputs are valid."
            return self.result()
        field = {"form": "claim-details", "description": "description", "images": "images", "audio": "audio", "documents": "documents"}[failure["inputKey"]]
        name = failure["type"].lower()
        message = {"invalid_input": f"Invalid input. Check the {name}.",
                   "low_quality": f"The {name} could not be read clearly.",
                   "extraction_failed": f"Could not process the {name}. Please try again."}[failure["status"]]
        self.show_field_error(field, message)
        self.first_invalid_field = field
        self.status = "Check the highlighted fields."
        return self.result()


_session = ValidationSession()


def register_claim_agents(agents):
    _session.register_claim_agents(agents)


async def validate_claim(fields):
    return await _session.validate_claim(fields)


async def check_with_agents(run, fields):
    return await _session.check_with_agents(run, fields)


def clear_validation(target):
    return _session.clear_validation(target)


def show_field_error(field, message):
    return _session.show_field_error(field, message)


registerClaimAgents = register_claim_agents
validateClaim = validate_claim
checkWithAgents = check_with_agents
clearValidation = clear_validation
showFieldError = show_field_error
updateOtherIncidentField = update_other_incident_field
attachmentError = attachment_error


class ValidationHandler(BaseHTTPRequestHandler):
    """Serve the unchanged form and accept JSON or multipart uploads without saving them."""
    def send_json(self, status, value):
        body = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path not in {"/", "/user.html"}:
            self.send_json(404, {"error": "Not found"})
            return
        body = Path(__file__).with_name("user.html").read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/validate":
            self.send_json(404, {"error": "Not found"})
            return
        try:
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            content_type = self.headers.get("Content-Type", "")
            if content_type.split(";", 1)[0] == "application/json":
                fields = json.loads(body)
            elif content_type.startswith("multipart/form-data"):
                message = BytesParser(policy=policy.default).parsebytes(
                    ("Content-Type: " + content_type + "\r\nMIME-Version: 1.0\r\n\r\n").encode("utf-8") + body)
                if not message.is_multipart():
                    raise ValueError("Invalid multipart form")
                fields = {"images": [], "audio": [], "documents": []}
                for part in message.iter_parts():
                    name = part.get_param("name", header="content-disposition")
                    filename = part.get_filename()
                    payload = part.get_payload(decode=True) or b""
                    if name in {"images", "audio", "documents"} and filename is not None:
                        if filename or payload:
                            fields[name].append({"name": filename, "size": len(payload),
                                                 "type": part.get_content_type() if part.get("Content-Type") else "", "content": payload})
                    elif name in FIELD_IDS:
                        fields[name] = payload.decode(part.get_content_charset() or "utf-8")
            else:
                self.send_json(415, {"error": "Submit JSON or multipart form data."})
                return
            session = ValidationSession(_session.claim_agents)
            self.send_json(200, asyncio.run(session.validate_claim(fields)))
        except (ValueError, TypeError, KeyError, OSError) as error:
            self.send_json(400, {"error": str(error)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", action="store_true", help="Serve the claim form using Python validation")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    if not args.serve:
        parser.print_help()
        return
    with ThreadingHTTPServer(("127.0.0.1", args.port), ValidationHandler) as server:
        print(f"Claim form: http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
