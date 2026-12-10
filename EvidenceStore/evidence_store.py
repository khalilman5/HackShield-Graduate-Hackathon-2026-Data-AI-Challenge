"""Combine JSON files into an EvidenceStore: python evidence_store.py a.json b.json"""

import argparse
import json
from pathlib import Path
from uuid import uuid4


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate key in JSON object: {key}")
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError(f"Not a JSON value: {value}")


def create_evidence_store(results):
    """Combine in-memory agent results without writing intermediate JSON files."""
    store = {
        "claim_id": f"clm_{uuid4().hex}",
        "evidence": [],
    }
    for result in results:
        store["evidence"].append({
            "evidence_id": f"ev_{uuid4().hex}",
            "source_ref": str(result["source_ref"]),
            "data": result["data"],
        })
    if not store["evidence"]:
        raise ValueError("Provide at least one agent result.")
    json.dumps(store, allow_nan=False)
    return store


def save_evidence_store(store, output_file):
    content = json.dumps(store, ensure_ascii=False, indent=2, allow_nan=False)
    Path(output_file).write_text(content + "\n", encoding="utf-8")


def build_evidence_store(input_files, output_file="EvidenceStore.json"):
    """Keep each file's complete JSON as one evidence item and write the store."""
    files = [Path(file) for file in input_files]
    output = Path(output_file)
    if not files:
        raise ValueError("Provide at least one input JSON file.")
    if any(file.resolve() == output.resolve() for file in files):
        raise ValueError("Output must not overwrite an input file.")
    results = []
    for file in files:
        try:
            data = json.loads(
                file.read_text(encoding="utf-8-sig"),
                object_pairs_hook=_object,
                parse_constant=_invalid_constant,
            )
        except ValueError as error:
            raise ValueError(f"{file}: {error}") from error
        results.append({"source_ref": str(file), "data": data})

    # Read every input and serialize successfully before touching the output.
    store = create_evidence_store(results)
    save_evidence_store(store, output)
    return store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path, help="Input JSON files, in order.")
    parser.add_argument("-o", "--output", type=Path, default=Path("EvidenceStore.json"))
    args = parser.parse_args()
    try:
        store = build_evidence_store(args.inputs, args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(f"Created {args.output} with {len(store['evidence'])} evidence entries.")


if __name__ == "__main__":
    main()
