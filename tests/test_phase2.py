from unittest.mock import patch

import pymupdf
import pytest
from fastapi.testclient import TestClient

from studio.app import create_app
from studio.ocr import OcrError, OcrService, compare_transcription
from studio.template import equal_outside

from .synthetic import BODY, TITLE, sample_pdf
from .test_document_flow import LOCAL, upload

BLOCK = {
    "page": 1,
    "rect": [0.09, 0.11, 0.91, 0.185],
    "text": "Catálogo de pruebas: Águila y cañón",
    "family": "serif",
    "align": "center",
    "size": 12,
    "line_height": 1.3,
    "color": "#112277",
    "indent": 4,
    "paragraph_gap": 7,
}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as session:
        yield session


def template_options(*blocks):
    return {"annotations": [], "blocks": blocks, "authorized": True, "template_authorized": True}


def test_template_preview_and_copy_preserve_literal_text_and_original(client, tmp_path):
    original = sample_pdf("native", "scanned")
    record = upload(client, original).json()
    base = f"/api/documents/{record['id']}"
    data = template_options(BLOCK)
    data.pop("template_authorized")
    data.pop("authorized")
    preview = client.post(base + "/pages/1/working-preview", headers=LOCAL, json=data)
    assert preview.status_code == 200, preview.text
    assert preview.headers["content-type"] == "image/png"
    assert not list(tmp_path.glob("*/exports/*"))
    result = client.post(base + "/exports", headers=LOCAL, json=data)
    assert result.status_code == 201, result.text
    copy = client.get(result.json()["download"]).content
    assert client.get(base + "/original").content == original
    with pymupdf.open(stream=copy) as edited:
        assert record["sha256"] in edited.metadata["keywords"]
        assert all("COPIA MODIFICADA" not in page.get_text() for page in edited)
        text = edited[0].get_text()
        assert BLOCK["text"] in text
        assert TITLE not in text
        assert BODY in text
        page = edited[0]
        matrix = pymupdf.Matrix(1600 / page.rect.height, 1600 / page.rect.height)
        assert page.get_pixmap(matrix=matrix).tobytes("png") == preview.content


def test_clean_template_can_edit_the_former_stamp_area(client):
    original = sample_pdf("native")
    record = upload(client, original).json()
    url = f"/api/documents/{record['id']}"
    block = BLOCK | {"rect": [0.65, 0.002, 0.99, 0.06], "text": "Archivo propio", "size": 8}
    result = client.post(url + "/exports", headers=LOCAL, json={"blocks": [block]})
    assert result.status_code == 201, result.text
    with pymupdf.open(stream=client.get(result.json()["download"]).content) as doc:
        assert "Archivo propio" in doc[0].get_text()
        assert "COPIA MODIFICADA" not in doc[0].get_text()
    assert client.get(url + "/original").content == original


def test_reflow_preserves_paragraph_content_and_rotation(client):
    record = upload(client, sample_pdf("rotated")).json()
    base = f"/api/documents/{record['id']}"
    block = BLOCK | {
        "rect": [0.20, 0.63, 0.52, 0.94],
        "text": "Mapa del jardín ficticio de ensayo, versión oficial.\n\nSegunda ficha.",
        "size": 14,
        "align": "right",
    }
    result = client.post(base + "/exports", headers=LOCAL, json=template_options(block))
    assert result.status_code == 201, result.text
    with pymupdf.open(stream=client.get(result.json()["download"]).content) as edited:
        assert "Mapa del jardín" in edited[0].get_text()
        assert "Segunda ficha." in edited[0].get_text()
        assert "COPIA MODIFICADA" not in edited[0].get_text()


@pytest.mark.parametrize(
    ("blocks", "detail"),
    [
        ([BLOCK | {"size": 96}], "Desbordamiento"),
        ([BLOCK, BLOCK], "solapados"),
        ([BLOCK | {"page": 2}], "imagen"),
        ([BLOCK | {"rect": [0.7, 0, 0.99, 0.04], "size": 96}], "Desbordamiento"),
    ],
)
def test_export_rejects_bad_layout(client, tmp_path, blocks, detail):
    record = upload(client, sample_pdf("native", "scanned")).json()
    result = client.post(
        f"/api/documents/{record['id']}/exports", headers=LOCAL, json=template_options(*blocks)
    )
    assert result.status_code == 422
    assert detail in result.json()["detail"]
    assert not list(tmp_path.glob("*/exports/*"))


def test_template_does_not_apply_preexisting_redactions(client):
    with pymupdf.open(stream=sample_pdf("native")) as doc:
        doc[0].add_redact_annot(pymupdf.Rect(40, 120, 180, 140))
        record = upload(client, doc.tobytes()).json()
    response = client.post(
        f"/api/documents/{record['id']}/exports", headers=LOCAL, json=template_options(BLOCK)
    )
    assert response.status_code == 422
    assert "censura pendiente" in response.json()["detail"]


def test_rejects_removing_glyphs_outside_editable_area(client):
    record = upload(client, sample_pdf("native")).json()
    block = BLOCK | {"rect": [0.102, 0.142, 0.32, 0.21], "text": "Uno", "size": 8}
    result = client.post(
        f"/api/documents/{record['id']}/exports", headers=LOCAL, json=template_options(block)
    )
    assert result.status_code == 422
    assert "fuera de las regiones" in result.json()["detail"]


def test_region_comparison_masks_and_detects_single_outside_pixel():
    box = pymupdf.IRect(0, 0, 5, 6)
    before = pymupdf.Pixmap(pymupdf.csRGB, box, False)
    after = pymupdf.Pixmap(pymupdf.csRGB, box, False)
    before.clear_with(255)
    after.clear_with(255)
    after.set_pixel(2, 2, (0, 0, 0))
    allowed = [pymupdf.IRect(1, 0, 3, 5)]
    assert equal_outside(before, after, allowed)
    after.set_pixel(1, 5, (0, 0, 0))
    assert not equal_outside(before, after, allowed)


def test_ocr_cache_survives_restart_and_tracks_language(client, tmp_path):
    original = sample_pdf("scanned")
    record = upload(client, original).json()
    url = f"/api/documents/{record['id']}/pages/1/ocr?language=es"
    result = {"regions": [{"rect": [0.1, 0.1, 0.4, 0.2], "confidence": 0.95, "text": "ÁGUILA"}]}
    assert client.get(url).json() is None
    assert client.post(url).status_code == 403
    with patch.object(OcrService, "run", return_value=result) as worker:
        assert client.post(url, headers=LOCAL).json() == result | {"cached": False}
        assert client.post(url, headers=LOCAL).json() == result | {"cached": True}
        worker.assert_called_once()
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as restarted:
        assert restarted.get(url).json() == result | {"cached": True}
        assert restarted.get(url.replace("=es", "=en")).json() is None
        assert restarted.get(f"/api/documents/{record['id']}/original").content == original
        (tmp_path / record["id"].replace("-", "") / "original.pdf").write_bytes(
            sample_pdf("native")
        )
        assert restarted.get(url).status_code == 409


def test_ocr_copy_has_separate_cache(client):
    record = upload(client, sample_pdf("native")).json()
    base = f"/api/documents/{record['id']}"
    copy = client.post(base + "/exports", headers=LOCAL, json=template_options(BLOCK)).json()
    url = base + "/pages/1/ocr?language=es"
    copy_url = url + "&export_id=" + copy["id"]
    with patch.object(OcrService, "run", return_value={"regions": []}) as worker:
        assert client.post(copy_url, headers=LOCAL).status_code == 200
        assert worker.call_args.args[0].stem == copy["id"].replace("-", "")
    assert client.get(copy_url).json()["cached"]
    assert client.get(url).json() is None


def test_ocr_failure_is_reported_without_caching(client, tmp_path):
    record = upload(client, sample_pdf("scanned")).json()
    url = f"/api/documents/{record['id']}/pages/1/ocr?language=es"
    with patch.object(OcrService, "run", side_effect=OcrError("Interrumpido.", 504)):
        assert client.post(url, headers=LOCAL).status_code == 504
    assert not list(tmp_path.glob("*/ocr-*.json"))
    assert compare_transcription("Águila\n azul", "Águila azul")
    assert not compare_transcription("Aguila azul", "Águila azul")
