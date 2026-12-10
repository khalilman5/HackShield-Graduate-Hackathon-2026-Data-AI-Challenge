"""Run local regression suites and save an auditable summary; no Groq calls."""
import json
from pathlib import Path
import re
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parent.parent


def main():
    commands = [["-m", "unittest", "discover", "-s", "app", "-p", "test_*.py"],
                ["-m", "unittest", "discover", "-s", "agent/RAG/tests", "-p", "test_*.py"]]
    commands += [[name, "--self-test"] for name in ["Raisonneur contrat/contract_reasoner.py",
        "Fraud aggrigator/fraud_agent.py", "Auditeur de coherence/coherence_auditor.py",
        "Arbitre aveugle/blind_arbiter.py", "Letter de sortie/letter_generator.py"]]
    rows = []
    for command in commands:
        start = perf_counter()
        result = subprocess.run([sys.executable, *command], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
        log = result.stdout + result.stderr
        count = re.search(r"Ran (\d+) tests?", log)
        rows.append({"command": ["python", *command], "exit_code": result.returncode,
                     "tests": int(count[1]) if count else 0, "seconds": round(perf_counter() - start, 4), "log": log})
        print("PASS" if result.returncode == 0 else "FAIL", command[0], rows[-1]["tests"], flush=True)
    summary = {"scope": "Local deterministic and mocked regressions, not live LLM accuracy", "python": sys.version,
               "tests": sum(row["tests"] for row in rows), "all_passed": all(row["exit_code"] == 0 for row in rows), "suites": rows}
    output = ROOT / "results" / "local-tests.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return int(not summary["all_passed"])


if __name__ == "__main__":
    raise SystemExit(main())
