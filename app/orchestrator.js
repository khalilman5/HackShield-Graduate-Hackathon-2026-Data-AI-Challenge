// Agents can throw an error with code "invalid_input" or "low_quality".
// Unexpected errors become "extraction_failed".
async function orchestrateClaim(claim, agents = {}) {
  const outcomes = [];
  const evidenceInputs = [];

  const classify = typeof module !== "undefined" && module.exports
    ? require("./classification.js").classifyClaim
    : classifyClaim;

  for (const route of classify(claim)) {
    const { inputKey, hasInput } = route;
    const processInput = agents[inputKey];

    if (!hasInput) {
      outcomes.push({ ...route, status: "no_input" });
      continue;
    }
    if (typeof processInput !== "function") {
      outcomes.push({ ...route, status: "agent_not_configured" });
      continue;
    }

    try {
      const result = await processInput(claim[inputKey]);
      outcomes.push({ ...route, status: "processed" });
      evidenceInputs.push({ inputKey, result });
    } catch (error) {
      const code = error?.code;
      const status = code === "invalid_input" || code === "low_quality"
        ? code
        : "extraction_failed";
      const message = error instanceof Error ? error.message : String(error);
      const failure = { ...route, status, message };
      outcomes.push(failure);
      return { outcomes, failure, evidenceInputs: null };
    }
  }

  const allAgentsConfigured = !outcomes.some(({ status }) => status === "agent_not_configured");
  return { outcomes, failure: null, evidenceInputs: allAgentsConfigured ? evidenceInputs : null };
}

// Run all five sample agents and combine their JSON files using the existing store builder.
// From the repository root: node app/orchestrator.js
async function createRuntime() {
  const path = require("node:path");
  const fs = require("node:fs/promises");
  const { execFile } = require("node:child_process");
  const { promisify } = require("node:util");
  const execute = promisify(execFile);
  const root = path.resolve(__dirname, "..");

  const candidates = process.env.PYTHON
    ? [[process.env.PYTHON, []]]
    : [["python", []], ["python3", []], ["py", ["-3"]]];
  let python;
  for (const [command, args] of candidates) {
    try {
      const { stdout } = await execute(command, [...args, "-c", "import sys; print(sys.version_info.major)"], { cwd: root });
      if (stdout.trim() === "3") {
        python = { command, args };
        break;
      }
    } catch {
      // Try the next installed Python command.
    }
  }
  if (!python) {
    throw new Error("Python 3 is required. Install it or set PYTHON to your Python executable path.");
  }

  return { path, fs, execute, root, python };
}

async function writeEvidenceStore(runtime, outputFiles) {
  const { path, fs, execute, root, python } = runtime;
  const outputFile = path.join("EvidenceStore", "EvidenceStore.json");
  await execute(python.command, [
    ...python.args,
    path.join("EvidenceStore", "evidence_store.py"),
    ...outputFiles,
    "--output", outputFile,
  ], { cwd: root });
  return JSON.parse(await fs.readFile(path.join(root, outputFile), "utf8"));
}

async function runSimulatedClaim() {
  const runtime = await createRuntime();
  const { path, fs, execute, root, python } = runtime;

  const scripts = {
    form: "form",
    description: "text",
    images: "image",
    audio: "audio",
    documents: "pdf",
  };
  const agents = {};
  const outputFiles = [];
  for (const [inputKey, name] of Object.entries(scripts)) {
    agents[inputKey] = async () => {
      await execute(python.command, [...python.args, path.join("agent", `simulate_${name}_agent.py`)], { cwd: root });
      const outputFile = path.join("agent", `${name}_output.json`);
      const result = JSON.parse(await fs.readFile(path.join(root, outputFile), "utf8"));
      outputFiles.push(outputFile);
      return result;
    };
  }

  // Nonempty inputs route to every simulator. Each simulator supplies fixed sample data.
  const result = await orchestrateClaim({
    form: {},
    description: "Simulated claim",
    images: ["sample image"],
    audio: ["sample audio"],
    documents: ["sample PDF"],
  }, agents);
  if (result.failure) {
    throw new Error(`${result.failure.agent}: ${result.failure.message}`);
  }

  return writeEvidenceStore(runtime, outputFiles);
}

// Run the real agents: node app/orchestrator.js --image photo.jpg --pdf report.pdf
async function runRealClaim({ image, pdf }) {
  if (!image || !pdf) throw new Error("Provide both --image <path> and --pdf <path>.");
  const runtime = await createRuntime();
  const { path, fs, execute, root, python } = runtime;
  const imagePath = path.resolve(image);
  const pdfPath = path.resolve(pdf);
  for (const input of [imagePath, pdfPath]) {
    if (!(await fs.stat(input)).isFile()) throw new Error(`Expected an input file: ${input}`);
  }

  // Keep intermediate results in memory, save the completed ES, then generate its PDF.
  const pipelineCode = `
import contextlib, json, runpy, sys
from pathlib import Path
sys.dont_write_bytecode = True
root, image_path, pdf_path = map(Path, sys.argv[1:4])
sys.path[:0] = [str(root), str(root / 'agent' / 'Image agent'), str(root / 'agent' / 'PDF agent')]
with contextlib.redirect_stdout(sys.stderr):
    from image_agent import DamageDetector
    from pdf_agent import read_pdf
    from claim_agent import extract_claim
    from agent.RAG import ContractRAG
    builder = runpy.run_path(str(root / 'EvidenceStore' / 'evidence_store.py'))
    cr = runpy.run_path(str(root / 'Raisonneur contrat' / 'contract_reasoner.py'))
    fa = runpy.run_path(str(root / 'Fraud aggrigator' / 'fraud_agent.py'))
    auditor = runpy.run_path(str(root / 'Auditeur de coherence' / 'coherence_auditor.py'))
    arbiter = runpy.run_path(str(root / 'Arbitre aveugle' / 'blind_arbiter.py'))
    letter = runpy.run_path(str(root / 'Letter de sortie' / 'letter_generator.py'))
    print('Running image agent...', file=sys.stderr, flush=True)
    image_result = DamageDetector().predict_image(image_path)
    print('Running PDF agent...', file=sys.stderr, flush=True)
    document = read_pdf(pdf_path, use_ocr=True)
    pdf_result = extract_claim(document['pages'])
    for page in document['pages']:
        if page['status'] in {'ocr_failed', 'image_ocr_failed', 'no_embedded_text'}:
            print('PDF extraction warning: page ' + str(page['page_number']) + ' ' + page['status'], file=sys.stderr)
    store = builder['create_evidence_store']([
        {'source_ref': str(image_path), 'data': image_result},
        {'source_ref': str(pdf_path), 'data': pdf_result},
    ])
    print('Running shared RAG for RC and FA...', file=sys.stderr, flush=True)
    retrieval = ContractRAG().retrieve(store, purpose='both', top_k=12)
    print('Running Contract Reasoner...', file=sys.stderr, flush=True)
    store['contract_reasoning'] = cr['assess_contract'](store, retrieval)
    print('Running Fraud Agent...', file=sys.stderr, flush=True)
    store['fraud_analysis'] = fa['assess_fraud'](store, retrieval)
    print('Running coherence auditor...', file=sys.stderr, flush=True)
    store['coherence_audit'] = auditor['audit_coherence'](store)
    print('Running blind arbiter...', file=sys.stderr, flush=True)
    store['final_decision'] = arbiter['arbitrate'](store)
    builder['save_evidence_store'](store, root / 'EvidenceStore' / 'EvidenceStore.json')
    print('Generating output PDF in the claim language...', file=sys.stderr, flush=True)
    letter['generate_output_pdf'](store)
print(json.dumps(store, ensure_ascii=True, allow_nan=False))
`;
  const result = await execute(python.command, [
    ...python.args, "-c", pipelineCode, root, imagePath, pdfPath,
  ], {
    cwd: root,
    maxBuffer: 16 * 1024 * 1024,
    env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" },
  });
  if (result.stderr) process.stderr.write(result.stderr);
  return JSON.parse(result.stdout);
}

// Generate the letter from an already completed ES without rerunning the agents.
async function runLetterFromStore(evidenceStore) {
  const { path, fs, execute, root, python } = await createRuntime();
  const input = path.resolve(evidenceStore);
  if (!(await fs.stat(input)).isFile()) throw new Error(`Expected an EvidenceStore file: ${input}`);
  const code = `
import json, runpy, sys
from pathlib import Path
sys.dont_write_bytecode = True
root, input_file = map(Path, sys.argv[1:3])
letter = runpy.run_path(str(root / 'Letter de sortie' / 'letter_generator.py'))
store = letter['load_json'](input_file)
letter['generate_output_pdf'](store)
print(json.dumps(store, ensure_ascii=True, allow_nan=False))
`;
  const result = await execute(python.command, [...python.args, "-c", code, root, input], {
    cwd: root, maxBuffer: 16 * 1024 * 1024,
    env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" },
  });
  if (result.stderr) process.stderr.write(result.stderr);
  return JSON.parse(result.stdout);
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { orchestrateClaim, runSimulatedClaim, runRealClaim, runLetterFromStore };
  if (require.main === module) {
    const args = process.argv.slice(2);
    let task;
    let letterOnly = false;
    if (args.length === 0) {
      task = runSimulatedClaim();
    } else {
      const inputs = {};
      for (let index = 0; index < args.length; index += 2) {
        const flag = args[index];
        if (!["--image", "--pdf", "--evidence-store"].includes(flag) || !args[index + 1] || args[index + 1].startsWith("--") || inputs[flag.slice(2)]) {
          console.error("Usage: node app/orchestrator.js --image <path> --pdf <path>, or --evidence-store <completed ES>");
          process.exit(1);
        }
        inputs[flag.slice(2)] = args[index + 1];
      }
      if (inputs["evidence-store"]) {
        if (Object.keys(inputs).length !== 1) {
          console.error("Use --evidence-store alone to generate the letter from an existing ES.");
          process.exit(1);
        }
        letterOnly = true;
        task = runLetterFromStore(inputs["evidence-store"]);
      } else {
        task = runRealClaim(inputs);
      }
    }
    task
      .then((store) => {
        console.log(JSON.stringify(store, null, 2));
        if (!letterOnly) console.error("Saved EvidenceStore/EvidenceStore.json");
        if (args.length > 0) console.error("Saved output/pdf/lettre_de_sortie.pdf");
      })
      .catch((error) => {
        console.error(`Orchestration failed: ${error.message}`);
        process.exitCode = 1;
      });
  }
}
