"""Run with the existing OCR interpreter. No model or network required."""

import base64
import sys
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio.localized_worker import reconstruct  # noqa: E402


def patch(text, start, end, left=0, right=0, protected=()):
    page = np.full((60, 180, 3), 200, np.uint8)
    for x in (20, 60, 100, 140):
        page[18:42, x : x + 8] = 20
    job = {
        "index": 0,
        "rect": [0, 0, 1, 1],
        "text": text,
        "words": [],
        "gaps": [[start, end, "", "test", {"left": left, "right": right, "baseline": 0}]],
    }
    data = {
        "png": base64.b64encode(cv.imencode(".png", page)[1]),
        "scale": 1,
        "faces": [],
        "protected": protected,
        "lines": [job["rect"]],
        "jobs": [job],
    }
    result = reconstruct(data)
    rgba = cv.imdecode(
        np.frombuffer(base64.b64decode(result["png"]), np.uint8), cv.IMREAD_UNCHANGED
    )
    return rgba[:, :, 3], result["rows"]["0"]["spans"][0]


if __name__ == "__main__":
    mask, span = patch("ABCD", 1, 3, -24, 24)
    assert mask[20, 62] and mask[20, 102]
    assert not mask[:, :28].any() and not mask[:, 140:].any(), "retained glyphs"
    mask, _ = patch("AB CD", 2, 3)
    assert not mask.any(), "space only"
    mask, _ = patch("ABCD", 0, 4, protected=[[0.32, 0.1, 0.4, 0.9]])
    assert not mask[:, 58:72].any() and mask[20, 102]
    mask, span = patch("ABCDE", 1, 3)
    assert span["ambiguous"]
    print("OpenCV OK")
