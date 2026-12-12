"""Entry point executed by the isolated OCR interpreter."""

import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path
from time import perf_counter

DET = "PP-OCRv5_mobile_det"
REC = {"es": "latin_PP-OCRv5_mobile_rec", "en": "en_PP-OCRv5_mobile_rec"}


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
    result = pipeline.predict(image)[0]
    regions = []
    for line, score, coords in zip(
        result["rec_texts"], result["rec_scores"], result["rec_polys"], strict=True
    ):
        polygon = [
            [max(0, min(1, float(x) / width)), max(0, min(1, float(y) / height))] for x, y in coords
        ]
        xs, ys = zip(*polygon, strict=True)
        regions.append(
            {
                "text": line,
                "confidence": float(score),
                "polygon": polygon,
                "rect": [min(xs), min(ys), max(xs), max(ys)],
            }
        )
    memory = psutil.Process().memory_info()
    return {
        "regions": regions,
        "inference_ms": round((perf_counter() - started) * 1000),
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
