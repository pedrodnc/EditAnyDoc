"""Entry point executed by the isolated OCR interpreter."""

import json
import os
import re
import sys
from contextlib import redirect_stdout
from pathlib import Path
from time import perf_counter

DET = "PP-OCRv5_mobile_det"
REC = {"es": "latin_PP-OCRv5_mobile_rec", "en": "en_PP-OCRv5_mobile_rec"}


def words_in_line(line, fragments, boxes, width, height):
    # Paddle splits some accented words into script fragments, even inside a single word.
    # Union the fragment geometry to match the actual words in the transcription.
    if "".join(fragments) != line:
        return []
    positions = []
    offset = 0
    for fragment, box in zip(fragments, boxes, strict=True):
        length = len(fragment)
        if length:
            positions.append((offset, offset + length, box))
        offset += length
    words = []
    for word in re.finditer(r"\S+", line):
        parts = []
        for start, end, (x0, y0, x1, y1) in positions:
            left, right = max(start, word.start()), min(end, word.end())
            if left < right:
                step = (x1 - x0) / (end - start)
                parts.append((x0 + (left - start) * step, y0, x0 + (right - start) * step, y1))
        left, top, right, bottom = zip(*parts, strict=True)
        rect = min(left), min(top), max(right), max(bottom)
        words.append(
            {
                "text": word.group(),
                "rect": [
                    max(0, min(1, float(value) / extent))
                    for value, extent in zip(rect, (width, height) * 2, strict=True)
                ],
            }
        )
    return words


def ruled_tables(image):
    import cv2
    import numpy as np

    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, ink = cv2.threshold(gray, 175, 255, cv2.THRESH_BINARY_INV)
    horizontal = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, max(12, width // 28)), np.uint8))
    vertical = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((max(12, height // 45), 1), np.uint8))
    _, labels, components, _ = cv2.connectedComponentsWithStats(horizontal | vertical)

    def segments(mask):
        found, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        return [cv2.boundingRect(contour) for contour in found]

    def rect(x, y, w, h):
        return [x / width, y / height, (x + w) / width, (y + h) / height]

    tables = []
    for label, (x, y, w, h, _) in enumerate(components[1:], 1):
        if w < width * 0.06 or h < height * 0.025:
            continue
        crop = np.s_[y : y + h, x : x + w]
        member = (labels[crop] == label).astype(np.uint8)
        rows = [r for r in segments(horizontal[crop] * member) if r[2] >= 5 * r[3]]
        columns = [r for r in segments(vertical[crop] * member) if r[3] >= 5 * r[2]]
        # A plain frame also has two rules in both directions. Require an internal divider.
        if min(len(rows), len(columns)) < 2 or len(rows) + len(columns) < 5:
            continue
        tables.append(
            {
                "rect": rect(x, y, w, h),
                "rules": [rect(x + a, y + b, c, d) for a, b, c, d in rows + columns],
            }
        )
    return tables


def recognize(root: Path, language: str, png: bytes) -> dict:
    import cv2
    import numpy as np
    import psutil
    from paddleocr import PaddleOCR

    name = REC[language]
    image = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR)
    height, width = image.shape[:2]
    pipeline = PaddleOCR(
        text_detection_model_name=DET,
        text_detection_model_dir=str(root / f"{DET}_infer"),
        text_recognition_model_name=name,
        text_recognition_model_dir=str(root / f"{name}_infer"),
        device="cpu",
        cpu_threads=4,
        enable_mkldnn=False,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )
    started = perf_counter()
    result = pipeline.predict(image, return_word_box=True)[0]
    elapsed = round((perf_counter() - started) * 1000)
    regions = []
    for index, (line, score, coords) in enumerate(
        zip(result["rec_texts"], result["rec_scores"], result["rec_polys"], strict=True)
    ):
        polygon = [
            [max(0, min(1, float(x) / width)), max(0, min(1, float(y) / height))] for x, y in coords
        ]
        xs, ys = zip(*polygon, strict=True)
        regions.append(
            {
                "text": line,
                "words": words_in_line(
                    line,
                    result["text_word"][index],
                    result["text_word_boxes"][index],
                    width,
                    height,
                ),
                "confidence": float(score),
                "polygon": polygon,
                "rect": [min(xs), min(ys), max(xs), max(ys)],
            }
        )
    tables = ruled_tables(image)
    memory = psutil.Process().memory_info()
    return {
        "regions": regions,
        "tables": tables,
        "inference_ms": elapsed,
        "peak_mib": round(memory.peak_wset / (1024 * 1024), 1),
    }


if __name__ == "__main__":
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["PYTHONIOENCODING"] = "utf-8"
    model_root, lang = sys.argv[1:]
    with redirect_stdout(sys.stderr):
        result = recognize(Path(model_root), lang, sys.stdin.buffer.read())
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode("utf-8"))
