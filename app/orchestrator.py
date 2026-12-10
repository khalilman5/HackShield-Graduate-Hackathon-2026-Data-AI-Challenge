"""Deterministic VeriClaim orchestration, ported from orchestrator.js.

python app/orchestrator.py --image photo.jpg --pdf report.pdf
python app/orchestrator.py --evidence-store EvidenceStore/EvidenceStore.json
Add --claim-id CLM-SYN-001 to select metadata from claims.json, or use --claim-file.

Inputs and intermediate results stay in memory. The full run saves the merged ES,
then generates its claim-language PDF. Existing camelCase function aliases remain
available. Async entry points preserve the original awaitable API.
Saved ES follows EvidenceStore/evidence-store.schema.json. The default RAG policy
is auto-policy-synthetic.md; expected-results.json labels are never model inputs.
"""

import argparse
import asyncio
import contextlib
import inspect
import json
from pathlib import Path
import runpy
import sys
if str(Path(__file__).resolve().parent.parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.observability import stage

sys.dont_write_bytecode = True
APP_DIRECTORY = Path(__file__).resolve().parent
if str(APP_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(APP_DIRECTORY))
try:
    from .classification import classify_claim
except ImportError:
    from classification import classify_claim

ROOT = Path(__file__).resolve().parent.parent
STORE_PATH = ROOT / "EvidenceStore" / "EvidenceStore.json"


async def orchestrate_claim(claim, agents=None):
    agents = agents if agents is not None else {}
    outcomes, evidence_inputs = [], []
    for route in classify_claim(claim):
        input_key = route["inputKey"]
        process_input = agents.get(input_key)
        if not route["hasInput"]:
            outcomes.append({**route, "status": "no_input"})
            continue
        if not callable(process_input):
            outcomes.append({**route, "status": "agent_not_configured"})
            continue
        try:
            result = process_input(claim.get(input_key))
            if inspect.isawaitable(result):
                result = await result
            outcomes.append({**route, "status": "processed"})
            evidence_inputs.append({"inputKey": input_key, "result": result})
        except Exception as error:
            code = getattr(error, "code", None)
            status = code if isinstance(code, str) and code in ("invalid_input", "low_quality") else "extraction_failed"
            failure = {**route, "status": status, "message": str(error)}
            outcomes.append(failure)
            return {"outcomes": outcomes, "failure": failure, "evidenceInputs": None}
    configured = not any(outcome["status"] == "agent_not_configured" for outcome in outcomes)
    return {"outcomes": outcomes, "failure": None, "evidenceInputs": evidence_inputs if configured else None}


async def create_runtime():
    return {"root": ROOT, "python": {"command": sys.executable, "args": []}}


def load_component(relative_path):
    return runpy.run_path(str(ROOT / relative_path))


async def write_evidence_store(runtime, output_files):
    builder = load_component("EvidenceStore/evidence_store.py")
    files = [Path(file) if Path(file).is_absolute() else runtime["root"] / file for file in output_files]
    return builder["build_evidence_store"](files, runtime["root"] / "EvidenceStore" / "EvidenceStore.json")


async def run_simulated_claim():
    runtime = await create_runtime()
    scripts = {"form": "form", "description": "text", "images": "image", "audio": "audio", "documents": "pdf"}
    agents, output_files = {}, []
    for input_key, name in scripts.items():
        def process_input(value, name=name):
            with contextlib.redirect_stdout(sys.stderr):
                runpy.run_path(str(ROOT / "agent" / f"simulate_{name}_agent.py"), run_name="__main__")
            output = ROOT / "agent" / f"{name}_output.json"
            result = json.loads(output.read_text(encoding="utf-8"))
            output_files.append(output)
            return result
        agents[input_key] = process_input
    result = await orchestrate_claim({"form": {}, "description": "Simulated claim", "images": ["sample image"],
                                      "audio": ["sample audio"], "documents": ["sample PDF"]}, agents)
    if result["failure"]:
        failure = result["failure"]
        raise ValueError(f"{failure['agent']}: {failure['message']}")
    return await write_evidence_store(runtime, output_files)


def complete_pipeline(image_path, pdf_path, components, claim_record=None, claim_source=None):
    """Same real-agent sequence as the original JS/Python bridge, without a subprocess."""
    log = lambda message: print(message, file=sys.stderr, flush=True)
    if claim_record is not None:
        components["builder"]["validate_claim_record"](claim_record)
    inputs, errors = [], []
    for name, path in [("image", image_path), ("pdf", pdf_path)]:
        log(f"Running {name} agent...")
        try:
            with stage(name):
                if path is None:
                    raise ValueError(f"No {name} file supplied.")
                if name == "image":
                    data = components["DamageDetector"]().predict_image(path)
                    if data is None:
                        raise ValueError("No damage detection met the model threshold.")
                else:
                    document = components["read_pdf"](path, use_ocr=True)
                    data = components["extract_claim"](document["pages"])
                    for page in document["pages"]:
                        if page["status"] in {"ocr_failed", "image_ocr_failed", "no_embedded_text"}:
                            errors.append({"stage": name, "error": f"Page {page['page_number']}: {page['status']}"})
                inputs.append({"source_type": name, "source_ref": str(path), "data": data})
        except Exception as error:
            errors.append({"stage": name, "error": str(error)})
    if claim_record is not None:
        inputs.insert(0, {"source_type": "form", "source_ref": str(claim_source or ROOT / "claims.json"), "data": claim_record})
        from app.synthetic_intake import policy_for, DATASET
        try:
            policy = policy_for(claim_record)
            inputs.append({"source_type": "contract", "source_ref": str(DATASET / "policies.json"), "data": policy})
        except (OSError, ValueError) as error:
            errors.append({"stage": "policy", "error": str(error)})
    if not inputs:
        raise ValueError("No usable evidence: " + "; ".join(error["error"] for error in errors))
    store = components["builder"]["create_evidence_store"](inputs, claim_id=claim_record["claim_id"] if claim_record else None)
    if errors:
        store["processing_errors"] = errors
    return analyze_store(store, components)


def analyze_store(store, components, output=STORE_PATH, generate_letter=True, resume=False):
    """Shared analysis path for real media and the organizer's synthetic fixtures."""
    with stage("rag"):
        retrieval = components["ContractRAG"]().retrieve(store, purpose="both", top_k=12)
    steps = [("cr", "contract_reasoning", "assess_contract"), ("fa", "fraud_analysis", "assess_fraud"),
             ("auditor", "coherence_audit", "audit_coherence"), ("arbiter", "final_decision", "arbitrate")]
    for name, key, function in steps:
        canonical_key = {"fraud_analysis": "fraud", "coherence_audit": "consistency"}.get(key, key)
        if resume and canonical_key in store and (key in {"contract_reasoning", "final_decision"} or
            key == "fraud_analysis" and store["fraud"].get("status") != "not_assessed" or
            key == "coherence_audit" and "summary" in store["consistency"]):
            continue
        print(f"Running {name}...", file=sys.stderr, flush=True)
        try:
            with stage(name):
                args = (store, retrieval) if name in {"cr", "fa"} else (store,)
                result = components[name][function](*args)
                components["builder"]["merge_analysis"](store, key, result)
        except Exception as error:
            # Preserve an observable partial state, without fabricating an agent output.
            error.partial_store = store
            error.failed_stage = name
            store.setdefault("processing_errors", []).append({"stage": name, "error": str(error)})
            store["pipeline_status"] = "failed_requires_human_review"
            components["builder"]["merge_analysis"](store, "final_decision", {
                "decision": "human_review", "summary": f"Analysis failed at {name}; human review is required.",
                "reasons": [{"reason": f"{name} did not produce a validated result.", "sources": ["evidence"],
                             "evidence_ids": [item["evidence_id"] for item in store["evidences"]], "clause_ids": []}],
                "required_actions": [f"Resolve {name}: {error}", "Rerun the failed stage before automatic processing."]})
            components["builder"]["save_evidence_store"](store, output)
            raise
    components["builder"]["finalize_settlement"](store)
    components["builder"]["save_evidence_store"](store, output)
    if generate_letter:
        with stage("letter"):
            components["letter"]["generate_output_pdf"](store)
    return store


def analysis_components():
    from agent.RAG import ContractRAG
    return {"ContractRAG": ContractRAG,
        "builder": load_component("EvidenceStore/evidence_store.py"),
        "cr": load_component("Raisonneur contrat/contract_reasoner.py"),
        "fa": load_component("Fraud aggrigator/fraud_agent.py"),
        "auditor": load_component("Auditeur de coherence/coherence_auditor.py"),
        "arbiter": load_component("Arbitre aveugle/blind_arbiter.py"),
        "letter": load_component("Letter de sortie/letter_generator.py")}


async def run_synthetic_claim(claim_id, claim_file=None):
    from app.synthetic_intake import DATASET, load_claim, build_synthetic_store
    claim_file = claim_file or DATASET / "claims.json"
    components = analysis_components()
    store = build_synthetic_store(load_claim(claim_id, claim_file), components["builder"], claim_file)
    return analyze_store(store, components)


async def run_real_claim(inputs):
    image, pdf = inputs.get("image"), inputs.get("pdf")
    if not image and not pdf and not inputs.get("claim"):
        raise ValueError("Provide media or a selected claim record.")
    image_path = Path(image).resolve() if image else None
    pdf_path = Path(pdf).resolve() if pdf else None
    with contextlib.redirect_stdout(sys.stderr):
        for directory in [ROOT, ROOT / "agent" / "Image agent", ROOT / "agent" / "PDF agent"]:
            if str(directory) not in sys.path:
                sys.path.insert(0, str(directory))
        from image_agent import DamageDetector
        from pdf_agent import read_pdf
        from claim_agent import extract_claim
        from agent.RAG import ContractRAG
        components = {"DamageDetector": DamageDetector, "read_pdf": read_pdf, "extract_claim": extract_claim, "ContractRAG": ContractRAG,
                      "builder": load_component("EvidenceStore/evidence_store.py"),
                      "cr": load_component("Raisonneur contrat/contract_reasoner.py"),
                      "fa": load_component("Fraud aggrigator/fraud_agent.py"),
                      "auditor": load_component("Auditeur de coherence/coherence_auditor.py"),
                      "arbiter": load_component("Arbitre aveugle/blind_arbiter.py"),
                      "letter": load_component("Letter de sortie/letter_generator.py")}
        return complete_pipeline(image_path, pdf_path, components, inputs.get("claim"), inputs.get("claim_source"))


async def run_letter_from_store(evidence_store):
    path = Path(evidence_store).resolve()
    if not path.is_file():
        raise ValueError(f"Expected an EvidenceStore file: {path}")
    letter = load_component("Letter de sortie/letter_generator.py")
    store = letter["load_json"](path)
    letter["generate_output_pdf"](store)
    return store


orchestrateClaim = orchestrate_claim
createRuntime = create_runtime
writeEvidenceStore = write_evidence_store
runSimulatedClaim = run_simulated_claim
runRealClaim = run_real_claim
runLetterFromStore = run_letter_from_store


def main():
    class Once(argparse.Action):
        def __call__(self, parser, namespace, value, option_string=None):
            if getattr(namespace, self.dest) is not None:
                raise argparse.ArgumentError(self, "Provide each option only once.")
            setattr(namespace, self.dest, value)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    parser.add_argument("--image", type=Path, action=Once)
    parser.add_argument("--pdf", type=Path, action=Once)
    parser.add_argument("--evidence-store", type=Path, action=Once)
    parser.add_argument("--claim-file", type=Path, default=ROOT / "claims.json")
    parser.add_argument("--claim-id")
    parser.add_argument("--synthetic", action="store_true", help="Run official labeled SVG/text fixtures with policy records.")
    args = parser.parse_args()
    if args.evidence_store and (args.image or args.pdf or args.claim_id):
        parser.error("Use --evidence-store alone to generate the letter from an existing ES.")
    try:
        if args.synthetic:
            if not args.claim_id or args.image or args.pdf or args.evidence_store:
                parser.error("Use --synthetic --claim-id CLM-SYN-001, without media or --evidence-store.")
            store = asyncio.run(run_synthetic_claim(args.claim_id))
        elif args.evidence_store:
            store = asyncio.run(run_letter_from_store(args.evidence_store))
        elif args.image or args.pdf:
            claim_record = None
            if args.claim_id:
                records = json.loads(args.claim_file.read_text(encoding="utf-8-sig"))
                records = records if isinstance(records, list) else [records]
                matches = [record for record in records if record.get("claim_id") == args.claim_id]
                if len(matches) != 1:
                    raise ValueError("Select exactly one existing claim_id from the claim input file.")
                claim_record = matches[0]
                load_component("EvidenceStore/evidence_store.py")["validate_claim_record"](claim_record)
            store = asyncio.run(run_real_claim({"image": args.image, "pdf": args.pdf, "claim": claim_record, "claim_source": args.claim_file}))
        elif args.claim_id:
            parser.error("Provide --image and --pdf when processing a selected claim record.")
        else:
            store = asyncio.run(run_simulated_claim())
        print(json.dumps(store, ensure_ascii=True, indent=2, allow_nan=False))
        if not args.evidence_store:
            print("Saved EvidenceStore/EvidenceStore.json", file=sys.stderr)
        if args.evidence_store or args.image or args.pdf:
            print("Saved output/pdf/lettre_de_sortie.pdf", file=sys.stderr)
    except Exception as error:
        parser.exit(1, f"Orchestration failed: {error}\n")


if __name__ == "__main__":
    main()
