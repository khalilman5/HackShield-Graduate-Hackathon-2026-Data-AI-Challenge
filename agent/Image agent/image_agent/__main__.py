import argparse
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

from .detector import DEFAULT_WEIGHTS, DamageDetector


def main():
    parser = argparse.ArgumentParser(description="Detect vehicle damage and return JSON.")
    parser.add_argument("image", type=Path)
    parser.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    parser.add_argument("--device", default="cpu", help="Use 'cpu' or a CUDA device such as '0'")
    parser.add_argument("--confidence", type=float, default=0.25)
    parser.add_argument("--all", action="store_true", help="Return all retained detections as an array")
    parser.add_argument("--output", type=Path, help="Save the JSON to this file")
    args = parser.parse_args()

    try:
        with redirect_stdout(sys.stderr):
            detector = DamageDetector(weights=args.weights, device=args.device)
            kept = detector.predict_all(args.image, confidence=args.confidence)
            result = kept if args.all else next(iter(kept), None)
        rendered = json.dumps(result, indent=2)
        if args.output:
            if args.output.resolve() == args.image.resolve():
                raise ValueError("Output must not overwrite the input image.")
            args.output.write_text(rendered + "\n", encoding="utf-8")
        else:
            print(rendered)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
