# VeriClaim submission

## Scope and entry points

Implemented scope: two real media agents (image detection and PDF/OCR), typed
EvidenceStore, shared contractual RAG, CR/FA, coherence audit, blind arbitration,
deterministic collision settlement guards and a claimant-language PDF report.
The official synthetic pack has a separate labeled SVG/text intake path.

Installation and commands: [README.md](README.md).
Architecture and limits: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
Evaluation protocol: [docs/EVALUATION.md](docs/EVALUATION.md).
Data/model attribution: [docs/DATA_AND_MODELS.md](docs/DATA_AND_MODELS.md).
Talk and demonstration: [docs/PRESENTATION.md](docs/PRESENTATION.md).
Measured live results: `results/evaluation.json`; read completion counts and errors.

## Delivery checklist

- [x] Shared dependency manifest and judge installation instructions.
- [x] Official EvidenceStore schema and automatic reference validation.
- [x] Image/PDF agents and structured ES integration.
- [x] Shared RAG, canonical quoted clauses and identifiers.
- [x] Fraud score with cited signals; suspicion is not proof.
- [x] Missing-input, settlement and invalid-output regression checks.
- [x] Official four-case and perturbation evaluation runner.
- [x] Explicit preserved failure state and human-review fallback.
- [x] Technical choices, evaluation protocol, limits and cost methodology.
- [x] Presentation script for a 5–8 minute demonstration.
- [ ] Confirm live four-case outcomes against expected labels; inspect the saved report rather than assuming a pass.
- [ ] Complete an independent held-out accuracy and semantic citation review.
- [ ] Confirm checkpoint/dataset redistribution terms from the original notebook.
- [ ] Rehearse the presentation with available Groq quota and a fresh environment.
- [ ] Perform the final repository and history review for private data and secrets before publishing.

Unchecked items require actual evidence or team action, not a documentation claim.
This prototype recommends decisions and investigations; it does not issue an
insurance payment, prove fraud or contact a customer.
