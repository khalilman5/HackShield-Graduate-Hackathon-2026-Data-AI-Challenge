"""Print a compact summary of an EvidenceStore JSON file."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: python scripts/summarize_store.py <store.json>")
        return 2

    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    print(
        f"{data['claim_id']}: {len(data['evidences'])} evidences, "
        f"consistency={data['consistency']['status']}, "
        f"fraud={data['fraud']['score']}"
    )
    for evidence in data["evidences"]:
        print(
            f"  {evidence['evidence_id']:<32} "
            f"{evidence['source_type']:<8} {evidence['claim']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
