"""Re-editing a copy that already has a hidden row-by-row text layer (CPU only)."""

import io

import pymupdf
import pytest
from PIL import Image, ImageDraw

from studio import direct
from studio.ocr import OcrService
from studio.ocr_layout import document_layout
from tests.test_document_flow import LOCAL, upload
from tests.test_document_flow import client as client
from tests.test_phase9c import stub_worker

PAGE = (420, 560)
PIXELS = (1500, 2000)
LINES = [
    ("Archivo Boreal confirma la entrega", (0.11, 0.24, 0.66, 0.27)),
    ("de muestras en la sala norte", (0.11, 0.28, 0.62, 0.30)),
    ("Estación Linar mantiene la consulta", (0.11, 0.40, 0.69, 0.42)),
    ("y conserva las fichas de préstamo", (0.11, 0.42, 0.68, 0.44)),
    ("hasta completar la revisión anual", (0.11, 0.44, 0.66, 0.46)),
]


def searchable_scan():
    """A scan with a hidden text layer per OCR row, as in a reopened page-route copy."""
    image = Image.new("RGB", PIXELS, (250, 249, 245))
    draw = ImageDraw.Draw(image)
    for _, (x0, y0, x1, y1) in LINES:
        draw.rectangle(
            (x0 * PIXELS[0], y0 * PIXELS[1] + 8, x1 * PIXELS[0], y1 * PIXELS[1] - 8),
            fill=(40, 40, 40),
        )
    stream = io.BytesIO()
    image.save(stream, "JPEG", quality=92)
    with pymupdf.open() as document:
        page = document.new_page(width=PAGE[0], height=PAGE[1])
        page.insert_image(page.rect, stream=stream.getvalue())
        state = {"occupied": set(), "embedded": {}, "helv": pymupdf.Font("helv")}
        for text, rect in LINES:
            size = (rect[3] - rect[1]) * page.rect.height * 0.8
            direct.insert_hidden(page, page.rect, list(rect), text, size, state)
        assert len(page.get_text("dict")["blocks"]) < len(LINES) + 1, "Rows must share blocks."
        return document.tobytes(deflate=True)


@pytest.fixture
def letter(monkeypatch):
    regions = [{"text": text, "rect": list(rect), "confidence": 0.98} for text, rect in LINES]
    layout = document_layout(regions, 0, protected=[])

    def cached(self, source, sha256, page, language, *, allow_legacy=True):
        return {"layout": layout, "regions": regions}

    def worker(ocr, payload):
        result = stub_worker()(ocr, payload)
        areas = {}
        for area in payload.get("areas", ()):
            x0, y0, x1, _ = area["rect"]
            row = {"rect": [x0, y0 + 0.004, x1, y0 + 0.024], "text": area["text"], "size": 10}
            areas[area["id"]] = {"visual": [row]}
        return result | {"areas": areas}

    monkeypatch.setattr(OcrService, "cached", cached, raising=False)
    monkeypatch.setattr(direct, "worker", worker)
    return layout


@pytest.mark.parametrize(
    "edit",
    [
        {"lines": {"3": {"pieces": [{"start": 0, "end": 1}, {"text": "Y"}]}}},
        {
            "areas": [
                {
                    "id": "z",
                    "action": "replace",
                    "text": "Texto nuevo.",
                    "rect": [0.10, 0.42, 0.72, 0.465],
                }
            ]
        },
    ],
    ids=["middle-row", "paragraph-zone"],
)
def test_reediting_a_searchable_copy_keeps_the_rows_around_the_change(client, letter, edit):
    # Removing an edited row splits MuPDF's text block; the rows above and below
    # it are still in the copy and must not count as text altered outside the edit.
    record = upload(client, searchable_scan(), "Copia ficticia.pdf").json()
    draft = {"source": letter["id"], "language": "es", "additions": []} | edit
    payload = {"annotations": [], "blocks": [], "direct_text": {"1": draft}}
    response = client.post(f"/api/documents/{record['id']}/exports", json=payload, headers=LOCAL)
    assert response.status_code == 201, response.text
    with pymupdf.open(stream=client.get(response.json()["download"]).content) as copy:
        text = " ".join(copy[0].get_text().split())
    for index, (line, _) in enumerate(LINES):
        if index == 3 or index == 4 and "areas" in edit:
            assert line not in text
        else:
            assert line in text


def test_outside_text_ignores_block_grouping_but_not_a_lost_or_moved_character():
    kept = [("A", 10.0, 20.0), ("b", 16.0, 20.0), ("A", 10.0, 40.0)]
    assert direct.same_outside_text(kept, list(reversed(kept)))
    assert direct.same_outside_text(kept, [("A", 10.1, 20.0), *kept[1:]])
    assert not direct.same_outside_text(kept, kept[:2])
    assert not direct.same_outside_text(kept, [("A", 12.0, 20.0), *kept[1:]])
    assert not direct.same_outside_text(kept, [("B", 10.0, 20.0), *kept[1:]])
