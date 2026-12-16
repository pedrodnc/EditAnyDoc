"""Verify the composition mask with the installed OpenCV worker, without ComfyUI."""

import base64
import sys
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio.localized_worker import compose_area, metrics, reconstruct  # noqa: E402
from tests.real_phase9c import FACES, canvas, decoded  # noqa: E402


def check_paragraph_fit():
    image = np.full((100, 300, 3), 255, dtype=np.uint8)
    name, variant, path = FACES[0]
    style = {"family": name, "variant": variant, "size": 20, "baseline": 20, "color": "#222222"}
    metadata = {0: {"style": style, "box": (20, 10, 70, 32)}}
    literal = "Texto de reemplazo"
    width = metrics(path, 20).getlength(literal)
    right = (20 + width + 2) / 300
    area = {
        "action": "replace",
        "rect": (20 / 300, 0.1, right, 0.35),
        "text": literal,
        "sample": 0,
        "references": [0],
        "style": {"left": 0, "right": 0, "baseline": 0},
        "align": None,
        "leading": None,
    }

    def compose(area):
        patch = np.zeros((100, 300, 4), dtype=np.uint8)
        return compose_area(area, metadata, image, patch, 1, FACES)

    result = compose(area)
    assert not result["overflow"], "The marked area fits even when the OCR line is shorter."
    assert [row["text"] for row in result["visual"]] == [literal]
    assert result["style"]["size"] == 20
    narrow = area | {"rect": (20 / 300, 0.1, (20 + width * 0.91) / 300, 0.35)}
    result = compose(narrow)
    assert not result["overflow"], "A small automatic font adjustment fits the whole replacement."
    assert [row["text"] for row in result["visual"]] == [literal]
    assert 16 <= result["style"]["size"] < 20
    fixed = narrow | {"style": narrow["style"] | {"size": 20}}
    assert compose(fixed)["overflow"], "An explicitly set size must be respected."


if __name__ == "__main__":
    check_paragraph_fit()
    image = canvas([("Ejemplo visible.", 21), ("Vecinos intactos.", 58)], width=330, height=125)
    area = {
        "id": "test",
        "action": "replace",
        "rect": [0.02, 0.145, 0.9, 0.45],
        "text": "El comité revisó la fotografía.",
        "sample": None,
        "references": [],
        "style": {"left": 0, "right": 0, "baseline": 3},
        "align": None,
        "leading": None,
    }

    def run(area, color):
        painted = np.full((125, 330, 3), color, dtype=np.uint8)
        return reconstruct(
            {
                "png": base64.b64encode(cv.imencode(".png", image)[1]).decode(),
                "scale": 1,
                "faces": FACES,
                "jobs": [],
                "lines": [],
                "areas": [
                    area
                    | {"background": base64.b64encode(cv.imencode(".png", painted)[1]).decode()}
                ],
                "protected": [],
                "compose": True,
            }
        )

    response = run(area, (224, 230, 235))
    result = response["areas"]["test"]
    assert 0 < result["aiPixels"] <= result["maskedPixels"]
    assert not result["overflow"] and not result["missingFont"]
    assert " ".join(line["text"] for line in result["visual"]) == area["text"]
    layer = decoded(response)
    assert np.count_nonzero(layer[57:, :, 3]) == 0
    dark = run(area, (0, 0, 0))["areas"]["test"]
    assert dark["aiPixels"] == 0
    too_long = run(area | {"text": " ".join(["párrafo largo"] * 35)}, (224, 230, 235))
    assert too_long["areas"]["test"]["overflow"]
    occupied = run(area | {"action": "add"}, (224, 230, 235))
    assert occupied["areas"]["test"]["occupied"]
    print("Motor local: literal, ajuste al área, máscara y descarte del fondo fuera de rango.")
