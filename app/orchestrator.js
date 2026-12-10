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

  // A separate directory keeps actual extraction results apart from the simulator outputs.
  const outputDirectory = await fs.mkdtemp(path.join(root, "agent", "real-output-"));
  const imageOutput = path.join(outputDirectory, "image_output.json");
  const pdfOutput = path.join(outputDirectory, "pdf_output.json");
  const options = { cwd: root, maxBuffer: 16 * 1024 * 1024 };
  const imageCode = [
    "import runpy, sys",
    "sys.path.insert(0, sys.argv.pop(1))",
    "sys.argv[0] = 'image_agent'",
    "runpy.run_module('image_agent', run_name='__main__')",
  ].join("; ");
  const imageResult = await execute(python.command, [
    ...python.args, "-c", imageCode,
    path.join(root, "agent", "Image agent"), imagePath,
  ], options);
  const detection = JSON.parse(imageResult.stdout);
  await fs.writeFile(imageOutput, JSON.stringify(detection, null, 2) + "\n", "utf8");

  // Add the script directory explicitly for portable Python runtimes, too.
  const pdfCode = [
    "import runpy, sys",
    "sys.path.insert(0, sys.argv.pop(1))",
    "runpy.run_path(sys.argv.pop(1), run_name='__main__')",
  ].join("; ");
  await execute(python.command, [
    ...python.args, "-c", pdfCode,
    path.join(root, "agent", "PDF agent"),
    path.join(root, "agent", "PDF agent", "pipeline.py"),
    pdfPath, "--output", pdfOutput,
  ], options);
  JSON.parse(await fs.readFile(pdfOutput, "utf8"));

  // Publish a new store only after both real agents finish successfully.
  return writeEvidenceStore(runtime, [imageOutput, pdfOutput]);
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { orchestrateClaim, runSimulatedClaim, runRealClaim };
  if (require.main === module) {
    const args = process.argv.slice(2);
    let task;
    if (args.length === 0) {
      task = runSimulatedClaim();
    } else {
      const inputs = {};
      for (let index = 0; index < args.length; index += 2) {
        const flag = args[index];
        if (!["--image", "--pdf"].includes(flag) || !args[index + 1] || args[index + 1].startsWith("--") || inputs[flag.slice(2)]) {
          console.error("Usage: node app/orchestrator.js --image <path> --pdf <path>");
          process.exit(1);
        }
        inputs[flag.slice(2)] = args[index + 1];
      }
      task = runRealClaim(inputs);
    }
    task
      .then((store) => {
        console.log(JSON.stringify(store, null, 2));
        console.error("Saved EvidenceStore/EvidenceStore.json");
      })
      .catch((error) => {
        console.error(`Orchestration failed: ${error.message}`);
        process.exitCode = 1;
      });
  }
}
