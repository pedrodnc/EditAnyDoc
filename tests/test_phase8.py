import re
import struct
from unittest.mock import patch

import pymupdf
import pytest

from studio.contracts import TemplateBlock
from studio.fonts import embedding_permitted, font_catalog
from studio.ocr import OcrService, reading_blocks
from studio.ocr_worker import words_in_line
from studio.template import layout_text

from .fixtures_phase8 import BODY, EDIT_RECT, SPANISH, evaluation_pdf, scan
from .synthetic import sample_pdf
from .test_document_flow import LOCAL, upload
from .test_phase2 import client as client


def block(**overrides):
    return {
        "page": 1,
        "rect": EDIT_RECT,
        "text": BODY,
        "family": "sans",
        "size": 12,
        "align": "justify",
        "color": "#21405d",
        "bold": True,
        "italic": True,
        "indent": 12,
        "paragraph_gap": 9,
        "paragraph_break": "blank_line",
    } | overrides


def test_classification_separates_visible_scan_layer_and_mixed(client):
    original = evaluation_pdf()
    record = upload(client, original).json()
    base = "/api/documents/" + record["id"]
    assert record["page_types"] == ["native", "scanned", "ocr_layer", "mixed", "scanned"]
    assert client.get(base + "/pages/2").json()["blocks"] == []
    assert client.get(base + "/pages/3").json()["blocks"][1]["text"] == SPANISH[1]
    mixed = client.get(base + "/pages/4").json()["blocks"]
    assert mixed[0]["text"] == "AURORA ATLAS" and mixed[0]["contains_hidden"]
    assert mixed[1]["text"].startswith("Texto vectorial") and not mixed[1]["contains_hidden"]
    for page in [2, 3]:
        response = client.post(
            base + "/exports", headers=LOCAL, json={"blocks": [block(page=page)]}
        )
        assert response.status_code == 422
        assert "imagen" in response.json()["detail"]
    assert client.get(base + "/original").content == original


@pytest.mark.parametrize("family", ["sans", "win-arial"])
def test_justified_pdf_literal_and_preview_export_consistency(client, family):
    if not any(
        item["id"] == family and "bold_italic" in item["variants"] for item in font_catalog()
    ):
        pytest.skip("El equipo no tiene la variante Windows requerida para la prueba.")
    original = evaluation_pdf()
    record = upload(client, original).json()
    base = "/api/documents/" + record["id"]
    edit = block(family=family)
    options = {"blocks": [edit]}
    preview = client.post(base + "/pages/1/working-preview?scope=page", headers=LOCAL, json=options)
    assert preview.status_code == 200, preview.text[:1000]
    result = client.post(base + "/exports", headers=LOCAL, json=options)
    assert result.status_code == 201, result.text
    with pymupdf.open(stream=client.get(result.json()["download"]).content) as doc:
        page = doc[0]
        text = page.get_text()
        assert re.sub(r"\s+", " ", BODY) in re.sub(r"\s+", " ", text)
        assert "Registro" in text and "Sector ficticio" in text and "Taller ficticio" in text
        assert "Marcador del cuerpo" not in text
        spans = [
            span
            for b in page.get_text("dict")["blocks"]
            if b["type"] == 0
            for line in b["lines"]
            for span in line["spans"]
        ]
        changed = [span for span in spans if span["color"] == 0x21405D]
        assert changed
        assert all(span["flags"] & 2 and span["flags"] & 16 for span in changed)
        scale = min(1200 / page.rect.width, 1600 / page.rect.height)
        assert (
            page.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).tobytes("png") == preview.content
        )
    assert client.get(base + "/original").content == original


def test_each_available_font_variant_preserves_spanish_symbols(client):
    families = [face for face in font_catalog() if face["variants"]]
    with pymupdf.open() as doc:
        for _ in families:
            doc.new_page(width=420, height=595)
        record = upload(client, doc.tobytes()).json()
    phrase = "Águila, pingüino y cañón • 24 € ¿Qué?"
    blocks = [
        block(
            page=page,
            family=face["id"],
            text=phrase,
            align="left",
            rect=(0.10, 0.1 + 0.15 * index, 0.90, 0.225 + 0.15 * index),
            bold="bold" in variant,
            italic="italic" in variant,
        )
        for page, face in enumerate(families, 1)
        for index, variant in enumerate(face["variants"])
    ]
    base = "/api/documents/" + record["id"]
    result = client.post(base + "/exports", headers=LOCAL, json={"blocks": blocks})
    assert result.status_code == 201, result.text
    with pymupdf.open(stream=client.get(result.json()["download"]).content) as doc:
        for page, face in zip(doc, families, strict=True):
            assert page.get_text().splitlines() == [phrase] * len(face["variants"])


def test_typography_indentation_paragraph_spacing_and_justification():
    box = pymupdf.Rect(0, 0, 180, 240)
    layout = layout_text(TemplateBlock(**block()), box)
    assert "> -" in layout.encoded[0]
    assert "> -" not in layout.encoded[-1]
    assert layout.origins[0].x == 14
    manual = layout.lines.index("Salto manual.")
    paragraph = next(i for i, line in enumerate(layout.lines) if line.startswith("Segundo"))
    assert layout.origins[manual].x == 2
    assert layout.origins[paragraph].x == 14
    step = layout.origins[1].y - layout.origins[0].y
    assert layout.origins[paragraph].y - layout.origins[manual].y == pytest.approx(step + 9)


def test_pdf_winansi_symbols_are_literal_even_with_pdf_delimiters(client):
    record = upload(client, sample_pdf("native")).json()
    base = "/api/documents/" + record["id"]
    contents = "[<486f6c61>] «Águila» • 24 €"
    result = client.post(base + "/exports", headers=LOCAL, json={"blocks": [block(text=contents)]})
    assert result.status_code == 201, result.text
    with pymupdf.open(stream=client.get(result.json()["download"]).content) as doc:
        assert contents in doc[0].get_text()


def test_font_inventory_and_unavailable_family(client):
    families = {face["id"]: face for face in client.get("/api/document-fonts").json()}
    assert families["sans"]["variants"] == ["regular", "bold", "italic", "bold_italic"]
    assert families["win-arial"]["source"] == "windows"
    record = upload(client, sample_pdf("native")).json()
    uri = f"/api/documents/{record['id']}/pages/1/working-preview?scope=page"
    for edit, message in [
        (block(family="win-missing"), "no está disponible"),
        (block(text="Águila →"), "fuente"),
        (block(text="a\u0301guila"), "tildes precompuestas"),
        (block(size=96), "Desbordamiento"),
    ]:
        result = client.post(uri, headers=LOCAL, json={"blocks": [edit]})
        assert result.status_code == 422
        assert message in result.json()["detail"]


@pytest.mark.parametrize(
    ("flags", "allowed"),
    [(0, True), (2, False), (4, False), (8, True), (0x108, True), (0x200, False)],
)
def test_embedding_policy_checks_opentype_flags(tmp_path, flags, allowed):
    target = tmp_path / "synthetic.ttf"
    target.write_bytes(
        struct.pack(">4sH6x4sIII8xH", b"\x00\x01\x00\x00", 1, b"OS/2", 0, 28, 10, flags)
    )
    info = target.stat()
    assert embedding_permitted(target, info.st_size, info.st_mtime_ns) is allowed


def test_preview_page_scope_does_not_weaken_export_checks(client):
    record = upload(client, evaluation_pdf()).json()
    base = "/api/documents/" + record["id"]
    edits = {"blocks": [block(text="Copia"), block(page=3, text="Bloque incompatible")]}
    live = client.post(base + "/pages/1/working-preview?scope=page", headers=LOCAL, json=edits)
    assert live.status_code == 200
    assert client.post(base + "/exports", headers=LOCAL, json=edits).status_code == 422


def test_mixed_page_text_outside_raster_can_be_edited(client):
    record = upload(client, evaluation_pdf()).json()
    base = "/api/documents/" + record["id"]
    edit = block(page=4, rect=[0.08, 0.73, 0.9, 0.85], text="Texto revisado: señal y árbol")
    result = client.post(base + "/exports", headers=LOCAL, json={"blocks": [edit]})
    assert result.status_code == 201, result.text
    with pymupdf.open(stream=client.get(result.json()["download"]).content) as doc:
        assert edit["text"] in doc[3].get_text()


def test_ocr_groups_preserve_paddle_line_identity():
    boxes = [
        [0.10, 0.10, 0.5, 0.13],
        [0.12, 0.14, 0.5, 0.16],
        [0.65, 0.14, 0.85, 0.16],
        [0.12, 0.31, 0.5, 0.34],
    ]
    assert reading_blocks([{"rect": rect} for rect in boxes]) == [[0, 1], [2], [3]]


def test_ocr_word_geometry_joins_accented_fragments_and_cross_word_fragments():
    words = words_in_line(
        "cañón: Águila",
        ["ca", "ñó", "n: Á", "guila"],
        [
            [0, 0, 15, 20],
            [15, 0, 30, 20],
            [30, 0, 62, 20],
            [62, 0, 100, 20],
        ],
        100,
        20,
    )
    assert [word["text"] for word in words] == ["cañón:", "Águila"]
    assert words[0]["rect"] == [0, 0, 0.46, 1]
    assert words[1]["rect"] == [0.54, 0, 1, 1]


def test_image_ocr_has_separate_cache_and_keeps_source(client, tmp_path):
    original = scan()
    response = client.post(
        "/api/artifacts/image",
        content=original,
        headers=LOCAL
        | {
            "X-Document-Name": "atlas.png",
            "Content-Type": "image/png",
        },
    )
    assert response.status_code == 201, response.text
    uri = "/api/artifacts/image/" + response.json()["id"] + "/ocr?language=es"
    assert client.get(uri.removesuffix("/ocr?language=es")).json()["id"] == response.json()["id"]
    assert client.get(uri).json() is None
    assert client.post(uri).status_code == 403
    with patch.object(
        OcrService, "run_image", return_value={"regions": [], "blocks": []}
    ) as worker:
        assert not client.post(uri, headers=LOCAL).json()["cached"]
        assert client.get(uri).json()["cached"]
        assert worker.call_count == 1
    source = next(tmp_path.glob("artifacts/image/*/original.bin"))
    assert source.read_bytes() == original
    source.write_bytes(b"synthetic mutation")
    assert client.get(uri).status_code == 409
