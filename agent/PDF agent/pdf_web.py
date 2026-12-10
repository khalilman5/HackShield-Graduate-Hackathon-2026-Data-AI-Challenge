"""Serve a JSON-only PDF claim extraction API on this computer."""

import argparse
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pdfminer.pdfexceptions import PDFException
from pdfplumber.utils.exceptions import PdfminerException

from claim_agent import ClaimExtractionError, extract_claim
from pdf_agent import read_pdf


class PdfHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_json(405, {"error": "POST a PDF to /extract to download claim.json."})

    def send_error(self, code, message=None, explain=None):
        self.send_json(code, {"error": message or self.responses.get(code, ("Request failed",))[0]})

    def do_POST(self):
        if self.path not in {"/extract", "/claim-fields"}:
            self.send_error(404)
            return

        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if size <= 0:
            message = "Extract the PDF text first." if self.path == "/claim-fields" else "Choose a PDF file with content."
            self.send_json(400, {"error": message})
            return

        if self.path == "/claim-fields":
            if self.headers.get_content_type() != "application/json":
                self.send_json(415, {"error": "Claim fields require JSON page text."})
                return
            self.send_claim_fields(self.rfile.read(size))
            return

        with io.BytesIO(self.rfile.read(size)) as upload:
            if b"%PDF-" not in upload.read(1024):
                self.send_json(400, {"error": "Choose a valid PDF file."})
                return
            upload.seek(0)
            try:
                result = read_pdf(upload, use_ocr=True)
            except (PDFException, PdfminerException):
                self.send_json(422, {"error": "This PDF could not be opened. Check whether it is damaged or password protected."})
                return

        try:
            claim = extract_claim(result["pages"])
        except ClaimExtractionError as exc:
            self.send_json(exc.status, {"error": str(exc)})
            return
        self.send_json(200, claim, filename="claim.json")

    def send_claim_fields(self, body):
        try:
            payload = json.loads(body)
        except (UnicodeError, json.JSONDecodeError):
            self.send_json(400, {"error": "Could not read the page text as JSON."})
            return
        try:
            claim = extract_claim(payload.get("pages") if isinstance(payload, dict) else None)
        except ClaimExtractionError as exc:
            self.send_json(exc.status, {"error": str(exc)})
            return
        self.send_json(200, claim, filename="claim.json")

    def send_json(self, status, data, *, filename=None):
        self.send_body(status, "application/json; charset=utf-8", (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), filename=filename)

    def send_body(self, status, content_type, body, *, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), PdfHandler) as server:
        print(f"POST PDFs to http://127.0.0.1:{server.server_port}/extract", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
