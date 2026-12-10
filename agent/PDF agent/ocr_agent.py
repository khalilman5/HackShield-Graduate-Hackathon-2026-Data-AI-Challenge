"""Recognize French and English text in rendered PDF pages."""

import csv
import io
import math
import sys
from pathlib import Path
from threading import Lock


PROJECT_ROOT = Path(__file__).resolve().parent
MODEL_DIR = PROJECT_ROOT / "models" / "tessdata"
RUNTIME_DIR = PROJECT_ROOT / ".ocr_runtime"
VERSIONED_RUNTIME_DIR = RUNTIME_DIR / f"cp{sys.version_info.major}{sys.version_info.minor}"
RESOLUTION = 300
_render_lock = Lock()


def read_page_images(page, *, whole_page: bool = False) -> tuple[str, list[dict]]:
    """OCR a whole page or its embedded image regions, using page-relative boxes."""
    # Native OCR wheels must match the Python interpreter running the server.
    runtime = VERSIONED_RUNTIME_DIR if VERSIONED_RUNTIME_DIR.is_dir() else RUNTIME_DIR
    if runtime.is_dir() and str(runtime) not in sys.path:
        sys.path.insert(0, str(runtime))

    from tesserocr import OEM, PSM, PyTessBaseAPI

    # PDFium rendering must be serialized across simultaneous uploads.
    with _render_lock:
        rendered = page.to_image(resolution=RESOLUTION, force_mediabox=True)
    with rendered.original as image:
        x_scale = page.width / image.width
        y_scale = page.height / image.height
        mode = PSM.AUTO if whole_page else PSM.SPARSE_TEXT
        with PyTessBaseAPI(
            path=str(MODEL_DIR), lang="fra+eng", oem=OEM.LSTM_ONLY, psm=mode
        ) as engine:
            engine.SetVariable("preserve_interword_spaces", "1")
            if whole_page:
                return recognize(engine, image, 0, 0, x_scale, y_scale)

            origin_x, origin_y = page.bbox[:2]
            regions = {
                (
                    max(0, math.floor((item["x0"] - origin_x) / x_scale)),
                    max(0, math.floor((item["top"] - origin_y) / y_scale)),
                    min(image.width, math.ceil((item["x1"] - origin_x) / x_scale)),
                    min(image.height, math.ceil((item["bottom"] - origin_y) / y_scale)),
                )
                for item in page.images
            }
            words = []
            for left, top, right, bottom in sorted(regions):
                if left < right and top < bottom:
                    with image.crop((left, top, right, bottom)) as region:
                        _, region_words = recognize(engine, region, left, top, x_scale, y_scale)
                    words.extend(region_words)
            return "", words


def recognize(engine, image, left, top, x_scale, y_scale) -> tuple[str, list[dict]]:
    engine.SetImage(image)
    engine.SetSourceResolution(RESOLUTION)
    text = engine.GetUTF8Text().strip()
    # The API returns TSV rows without the header used by the CLI.
    rows = csv.DictReader(
        io.StringIO(engine.GetTSVText(0)),
        fieldnames=(
            "level", "page", "block", "paragraph", "line", "word",
            "left", "top", "width", "height", "confidence", "text",
        ),
        delimiter="\t",
        quoting=csv.QUOTE_NONE,
    )
    words = [
        {
            "text": row["text"],
            "x0": (left + int(row["left"])) * x_scale,
            "top": (top + int(row["top"])) * y_scale,
            "x1": (left + int(row["left"]) + int(row["width"])) * x_scale,
            "bottom": (top + int(row["top"]) + int(row["height"])) * y_scale,
        }
        for row in rows
        if row["level"] == "5" and row["text"]
    ]
    return text, words
