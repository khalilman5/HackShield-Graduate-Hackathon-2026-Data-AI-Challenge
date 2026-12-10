"""Deterministic VeriClaim orchestration, ported from orchestrator.js.

python app/orchestrator.py --image photo.jpg --pdf report.pdf
python app/orchestrator.py --evidence-store EvidenceStore/EvidenceStore.json

Inputs and intermediate results stay in memory. The full run saves the merged ES,
then generates its claim-language PDF. Existing camelCase function aliases remain
available. Async entry points preserve the original awaitable API.
"""

import argparse
import asyncio
import contextlib
import inspect
import json
from pathlib import Path
import runpy
import sys

sys.dont_write_bytecode = True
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
            status = code if code in {"invalid_input", "low_quality"} else "extraction_failed"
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
    return builder["build_evidence_store"](output_files, runtime["root"] / "EvidenceStore" / "EvidenceStore.json")


async def run_simulated_claim():
    runtime = await create_runtime()
    scripts = {"form": "form", "description": "text", "images": "image", "audio": "audio", "documents": "pdf"}
    agents, output_files = {}, []
    for input_key, name in scripts.items():
        def process_input(value, name=name):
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


def complete_pipeline(image_path, pdf_path, components):
    """Same real-agent sequence as the original JS/Python bridge, without a subprocess."""
    log = lambda message: print(message, file=sys.stderr, flush=True)
    log("Running image agent...")
    image_result = components["DamageDetector"]().predict_image(image_path)
    log("Running PDF agent...")
    document = components["read_pdf"](pdf_path, use_ocr=True)
    pdf_result = components["extract_claim"](document["pages"])
    for page in document["pages"]:
        if page["status"] in {"ocr_failed", "image_ocr_failed", "no_embedded_text"}:
            log(f"PDF extraction warning: page {page['page_number']} {page['status']}")
    store = components["builder"]["create_evidence_store"]([
        {"source_ref": str(image_path), "data": image_result},
        {"source_ref": str(pdf_path), "data": pdf_result},
    ])
    log("Running shared RAG for RC and FA...")
    retrieval = components["ContractRAG"]().retrieve(store, purpose="both", top_k=12)
    log("Running Contract Reasoner...")
    store["contract_reasoning"] = components["cr"]["assess_contract"](store, retrieval)
    log("Running Fraud Agent...")
    store["fraud_analysis"] = components["fa"]["assess_fraud"](store, retrieval)
    log("Running coherence auditor...")
    store["coherence_audit"] = components["auditor"]["audit_coherence"](store)
    log("Running blind arbiter...")
    store["final_decision"] = components["arbiter"]["arbitrate"](store)
    components["builder"]["save_evidence_store"](store, STORE_PATH)
    log("Generating output PDF in the claim language...")
    components["letter"]["generate_output_pdf"](store)
    return store


async def run_real_claim(inputs):
    image, pdf = inputs.get("image"), inputs.get("pdf")
    if not image or not pdf:
        raise ValueError("Provide both --image <path> and --pdf <path>.")
    image_path, pdf_path = Path(image).resolve(), Path(pdf).resolve()
    for path in [image_path, pdf_path]:
        if not path.is_file():
            raise ValueError(f"Expected an input file: {path}")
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
        return complete_pipeline(image_path, pdf_path, components)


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
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--image", type=Path)
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--evidence-store", type=Path)
    args = parser.parse_args()
    if args.evidence_store and (args.image or args.pdf):
        parser.error("Use --evidence-store alone to generate the letter from an existing ES.")
    try:
        if args.evidence_store:
            store = asyncio.run(run_letter_from_store(args.evidence_store))
        elif args.image or args.pdf:
            store = asyncio.run(run_real_claim({"image": args.image, "pdf": args.pdf}))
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
