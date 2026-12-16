import hashlib
from pathlib import Path
from urllib.parse import quote

import pymupdf
import pytest
from fastapi.testclient import TestClient

from studio import app as app_module
from studio.app import create_app

from .synthetic import BODY, TITLE, sample_pdf

LOCAL = {"X-Document-Studio": "1"}
ANNOT = {"page": 1, "rect": [0.12, 0.15, 0.6, 0.22], "style": "outline", "note": "Revisar ficha"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as session:
        yield session


def upload(client, contents, name="atlas.pdf", media_type="application/pdf"):
    return client.post(
        "/api/documents",
        content=contents,
        headers={
            **LOCAL,
            "X-Document-Name": quote(name, safe=""),
            "Content-Type": media_type,
        },
    )


@pytest.mark.parametrize(
    ("pages", "kind", "page_types"),
    [
        (("native",), "native", ["native"]),
        (("scanned",), "scanned", ["scanned"]),
        (("native", "scanned", "blank"), "mixed", ["native", "scanned", "unknown"]),
        (("layered",), "mixed", ["mixed"]),
        (("blank",), "unknown", ["unknown"]),
    ],
)
def test_import_and_classification(client, pages, kind, page_types):
    contents = sample_pdf(*pages)
    result = upload(client, contents, "Inventário fictício.pdf")
    assert result.status_code == 201
    doc = result.json()
    assert doc["name"] == "Inventário fictício.pdf"
    assert doc["pages"] == len(pages)
    assert doc["kind"] == kind
    assert doc["page_types"] == page_types
    assert doc["sha256"] == hashlib.sha256(contents).hexdigest()
    assert doc["metadata"]["title"] == TITLE
    assert client.get(f"/api/documents/{doc['id']}").json() == doc


def test_page_inspection_and_render(client):
    doc_id = upload(client, sample_pdf("native", "scanned")).json()["id"]
    url = f"/api/documents/{doc_id}/pages"
    native = client.get(f"{url}/1").json()
    assert TITLE in "\n".join(block["text"] for block in native["blocks"])
    assert BODY in "\n".join(block["text"] for block in native["blocks"])
    assert any("Helvetica" in font["name"] for font in native["fonts"])
    assert not native["images"]
    scan = client.get(f"{url}/2").json()
    assert not scan["blocks"]
    assert scan["images"][0]["width"] == 630
    preview = client.get(f"{url}/2/preview?width=320")
    assert preview.status_code == 200 and preview.headers["content-type"] == "image/png"
    assert preview.content.startswith(b"\x89PNG\r\n\x1a\n")
    image = pymupdf.Pixmap(preview.content)
    assert image.width == 320 and image.height > 320
    assert client.get(f"{url}/3").status_code == 404
    assert client.get(f"{url}/1/preview?width=9999").status_code == 422


@pytest.mark.parametrize("kind", ["native", "rotated"])
def test_export_preserves_original_and_unedited_region(client, tmp_path, kind):
    so = sample_pdf(kind, "scanned")
    doc_id = upload(client, so).json()["id"]
    url = f"/api/documents/{doc_id}"
    root = tmp_path / doc_id.replace("-", "")
    response = client.post(
        f"{url}/exports",
        json={"authorized": True, "annotations": [ANNOT]},
        headers=LOCAL,
    )
    assert response.status_code == 201
    result = client.get(response.json()["download"])
    assert result.status_code == 200
    assert "exportacion" in result.headers["content-disposition"]
    assert result.content != so
    assert (root / "original.pdf").read_bytes() == so
    assert client.get(f"{url}/original").content == so
    assert len(list((root / "exports").glob("*.pdf"))) == 1
    with pymupdf.open(stream=so) as before, pymupdf.open(stream=result.content) as after:
        assert after.page_count == before.page_count
        assert hashlib.sha256(so).hexdigest() in after.metadata["keywords"]
        for original, copy in zip(before, after, strict=True):
            assert copy.get_text() == original.get_text()
            area = pymupdf.Rect(
                copy.rect.width * 0.55,
                copy.rect.height * 0.5,
                copy.rect.width * 0.95,
                copy.rect.height * 0.86,
            )
            assert copy.get_pixmap(clip=area).samples == original.get_pixmap(clip=area).samples

        first_page = after[0]
        annotation = next(first_page.annots())
        assert annotation.info["content"] == ANNOT["note"]
        actual = annotation.rect * first_page.rotation_matrix
        expected = [
            n * (first_page.rect.width if i % 2 == 0 else first_page.rect.height)
            for i, n in enumerate(ANNOT["rect"])
        ]
        assert list(actual) == pytest.approx(expected, abs=1.5)


def test_clean_scan_export_keeps_all_pixels_and_ignores_issuer_signals(client):
    with pymupdf.open(stream=sample_pdf("scanned", "rotated")) as synthetic:
        synthetic.set_metadata({"author": "Emisor ficticio", "subject": "Original de prueba"})
        data = synthetic.tobytes()
    record = upload(client, data).json()
    url = f"/api/documents/{record['id']}"
    response = client.post(url + "/exports", headers=LOCAL, json={})
    assert response.status_code == 201, response.text
    result = client.get(response.json()["download"]).content
    assert client.get(url + "/original").content == data
    assert record["sha256"] == hashlib.sha256(data).hexdigest()
    with pymupdf.open(stream=data) as source, pymupdf.open(stream=result) as copy:
        assert copy.metadata["author"] == source.metadata["author"]
        assert copy.metadata["subject"] == source.metadata["subject"]
        assert record["sha256"] in copy.metadata["keywords"]
        for before, after in zip(source, copy, strict=True):
            assert after.get_text() == before.get_text()
            assert after.get_pixmap().samples == before.get_pixmap().samples


def test_exports_are_independent_and_local_header_is_required(client):
    doc_id = upload(client, sample_pdf("native")).json()["id"]
    url = f"/api/documents/{doc_id}/exports"
    request = {"authorized": False, "annotations": [ANNOT]}
    assert client.post(url, json=request).status_code == 403
    first = client.post(url, json=request, headers=LOCAL).json()["download"]
    request["annotations"] = [ANNOT | {"style": "highlight", "note": "Otra versión"}]
    second = client.post(url, json=request, headers=LOCAL).json()["download"]
    assert first != second
    with pymupdf.open(stream=client.get(first).content) as doc:
        page = doc[0]
        assert next(page.annots()).info["content"] == ANNOT["note"]
    with pymupdf.open(stream=client.get(second).content) as doc:
        page = doc[0]
        assert next(page.annots()).info["content"] == "Otra versión"
    request["annotations"] = [ANNOT | {"page": 2}]
    assert client.post(url, json=request, headers=LOCAL).status_code == 422
    request["annotations"] = [ANNOT | {"rect": [-1, 0, 0.5, 0.5]}]
    assert client.post(url, json=request, headers=LOCAL).status_code == 422


@pytest.mark.parametrize(
    ("filename", "content", "media_type", "status"),
    [
        ("archivo.pdf", b"texto plano", "application/pdf", 422),
        ("archivo.pdf", b"%PDF-1.7\ntruncado", "application/pdf", 422),
        ("archivo.txt", b"contenido", "application/pdf", 422),
        ("archivo.pdf", b"contenido", "text/plain", 415),
        ("../escape.pdf", b"contenido", "application/pdf", 422),
        ("..\\escape.pdf", b"contenido", "application/pdf", 422),
        ("C:\\escape.pdf", b"contenido", "application/pdf", 422),
        ("NUL.pdf", b"contenido", "application/pdf", 422),
        ("secreto.pdf", sample_pdf("native", password=True), "application/pdf", 422),
    ],
)
def test_rejects_invalid_files(client, tmp_path, filename, content, media_type, status):
    assert upload(client, content, filename, media_type).status_code == status
    assert list(tmp_path.iterdir()) == []


def test_size_limit_for_streaming_upload(client, tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "MAX_PDF_BYTES", 10)
    response = client.post(
        "/api/documents",
        content=iter([b"%PDF-", b"0123456789"]),
        headers=LOCAL | {"Content-Type": "application/pdf", "X-Document-Name": "atlas.pdf"},
    )
    assert response.status_code == 413
    assert list(tmp_path.iterdir()) == []


def test_external_host_and_untrusted_paths(client):
    assert client.get("/api/health", headers={"Host": "externo.invalid"}).status_code == 400
    assert client.get("/api/documents/..%2f..%2fsecret.pdf/original").status_code == 404
    assert client.get("/api/documents/not-a-uuid/original").status_code == 422
    unknown = "24b8771a-111a-4803-9ec0-e1a5d1054312"
    assert client.get(f"/api/documents/{unknown}/original").status_code == 404
    assert client.get("/api/health").headers["cache-control"] == "no-store"


def test_refuses_to_export_if_original_was_changed_on_disk(client, tmp_path):
    doc_id = upload(client, sample_pdf("native")).json()["id"]
    original = tmp_path / doc_id.replace("-", "") / Path("original.pdf")
    original.write_bytes(sample_pdf("scanned"))
    response = client.post(
        f"/api/documents/{doc_id}/exports",
        headers=LOCAL,
        json={"authorized": True, "annotations": [ANNOT]},
    )
    assert response.status_code == 409
    assert list((original.parent / "exports").iterdir()) == []
