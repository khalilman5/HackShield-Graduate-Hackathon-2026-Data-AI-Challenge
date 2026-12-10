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
    parser.add_argument("--all", action="store_true", help="Return a JSON array with every detection")
    args = parser.parse_args()

    try:
        with redirect_stdout(sys.stderr):
            detector = DamageDetector(weights=args.weights, device=args.device)
            predict = detector.predict_all if args.all else detector.predict_image
            result = predict(args.image, confidence=args.confidence)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
