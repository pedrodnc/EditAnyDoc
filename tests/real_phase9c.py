"""Run with the existing OCR interpreter. No model or network required."""

import base64
import os
import sys
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio.localized_worker import reconstruct  # noqa: E402

ARIAL = str(Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts" / "arial.ttf")
FACES = [["Arial", 0, ARIAL]]
LINE = "Inicio tramo central final"


def canvas(lines, width=320, height=90):
    image = Image.new("RGB", (width, height), (232, 230, 224))
    painter = ImageDraw.Draw(image)
    for text, top in lines:
        painter.text((14, top), text, font=ImageFont.truetype(ARIAL, 22), fill=(28, 28, 32))
    return cv.cvtColor(np.array(image), cv.COLOR_RGB2BGR)


def job(index, text, gaps, **extra):
    return {
        "index": index,
        "rect": extra.pop("rect", [0, 0, 1, 1]),
        "text": text,
        "words": [],
        "gaps": gaps,
        "consume": extra.pop("consume", []),
        "width": extra.pop("width", 1.0),
        "bottom": extra.pop("bottom", 1.0),
        "step": extra.pop("step", 0.3),
        "joinNext": extra.pop("joinNext", False),
    } | extra


def run(jobs, image=None, lines=None):
    data = {
        "png": base64.b64encode(
            cv.imencode(".png", image if image is not None else canvas([(LINE, 18)]))[1]
        ).decode(),
        "scale": 1,
        "faces": FACES,
        "protected": [],
        "lines": lines or [item["rect"] for item in jobs],
        "jobs": jobs,
        "compose": True,
    }
    return reconstruct(data)


def decoded(result, flags=cv.IMREAD_UNCHANGED, key="png"):
    return cv.imdecode(np.frombuffer(base64.b64decode(result[key]), np.uint8), flags)


if __name__ == "__main__":
    # A replacement that fits keeps the surviving glyph positions.
    result = run([job(0, LINE, [[7, 20, "zona azul", "7-20", {}]])])
    row = result["rows"]["0"]
    assert row["mode"] == "retain" and not row["overflow"], row
    assert row["spans"][0]["text"] == "zona azul"
    assert row["visual"][0]["text"] == "Inicio zona azul final"
    span = row["spans"][0]["rect"]
    mask = decoded(result)[:, :, 3]
    insertion = run([job(0, LINE, [[11, 11, "ad", "11-11", {}]])])
    inserted_row = insertion["rows"]["0"]
    assert inserted_row["mode"] == "flow" and not inserted_row["overflow"], inserted_row
    assert (
        " ".join(line["text"] for line in inserted_row["visual"]) == "Inicio tramado central final"
    )
    width = mask.shape[1]
    painted = np.flatnonzero(mask.any(axis=0))
    assert painted.min() > span[0] * width - 2 and painted.max() < span[2] * width + 2

    # A longer literal wraps inside the block instead of truncating.
    result = run(
        [
            job(
                0,
                LINE,
                [[7, 20, "un texto bastante mas largo que el hueco", "7-20", {}]],
                width=0.62,
            )
        ]
    )
    row = result["rows"]["0"]
    assert row["mode"] == "flow", row["mode"]
    assert len(row["visual"]) >= 2, row["visual"]
    assert row["visual"][0]["text"].startswith("Inicio")
    assert "largo" in " ".join(item["text"] for item in row["visual"])

    # Not even the whole block fits: overflow is reported, the draft is untouched.
    result = run(
        [job(0, LINE, [[7, 20, " ".join(["palabra"] * 60), "7-20", {}]], width=0.62, step=0.3)]
    )
    assert result["rows"]["0"]["overflow"]

    # Explicit keep mode never recomposes, it reports the excess instead.
    result = run(
        [job(0, LINE, [[7, 20, "un texto claramente mas largo", "7-20", {"flow": "keep"}]])]
    )
    row = result["rows"]["0"]
    assert row["mode"] == "retain" and row["overflow"] and row["spans"][0]["overflow"]

    # Joining a deleted line pulls the next line up and removes it.
    image = canvas([(LINE, 14), ("Segunda linea de control", 52)], height=100)
    jobs = [
        job(
            0,
            LINE,
            [[0, len(LINE), "", "0-25", {}]],
            rect=[0, 0, 1, 0.45],
            joinNext=True,
            consume=[1],
            step=0.38,
        ),
        job(1, "Segunda linea de control", [], rect=[0, 0.5, 1, 0.95]),
    ]
    result = run(jobs, image=image, lines=[[0, 0, 1, 0.45], [0, 0.5, 1, 0.95]])
    assert result["rows"]["1"]["removed"] and result["rows"]["1"]["visual"] == []
    assert result["rows"]["0"]["visual"][0]["text"] == "Segunda linea de control"
    assert decoded(result)[:, :, 3].any()

    # A missing face is reported instead of drawing nothing.
    result = reconstruct(
        {
            "png": base64.b64encode(cv.imencode(".png", canvas([(LINE, 18)]))[1]).decode(),
            "scale": 1,
            "faces": [],
            "protected": [],
            "lines": [[0, 0, 1, 1]],
            "jobs": [job(0, LINE, [[7, 20, "ZZ", "7-20", {"family": "Arial"}]])],
        }
    )
    assert result["rows"]["0"]["missingFont"]

    # The full page composite keeps the size and only changes the edited window.
    result = run([job(0, LINE, [[7, 12, "", "7-12", {}]])])
    page = decoded(result, cv.IMREAD_COLOR, key="page")
    original = canvas([(LINE, 18)])
    assert page.shape == original.shape
    span = result["rows"]["0"]["spans"][0]["rect"]
    left, right = int(span[0] * page.shape[1]), int(span[2] * page.shape[1])
    assert not np.array_equal(page[:, left:right], original[:, left:right])
    assert np.array_equal(page[:, :14], original[:, :14])
    print("OpenCV 9C OK")
