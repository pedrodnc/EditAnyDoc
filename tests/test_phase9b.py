import pytest

from studio.localized import Change, gaps
from studio.localized import preview as local_preview
from studio.ocr import OcrError
from studio.ocr_layout import document_layout
from tests.fixtures_phase9b import scan_pdf
from tests.test_document_flow import LOCAL, upload
from tests.test_document_flow import client as client


def test_utf16_gaps_keep_literal_and_anchor_insertions():
    change = Change(
        pieces=[{"start": 0, "end": 2}, {"text": "Á "}, {"start": 4, "end": 5}, {"text": "!"}]
    )
    assert gaps("😀abc", change) == [(1, 3, "Á "), (4, 4, "!")]
    assert gaps("abc", Change(pieces=[])) == [(0, 3, "")]


@pytest.mark.parametrize("start,end", [(1, 2), (0, 4), (2, 2)])
def test_invalid_ranges(start, end):
    with pytest.raises(OcrError):
        gaps("😀a", Change(pieces=[{"start": start, "end": end}]))


def test_font_discovery_does_not_replace_pdf_path(tmp_path, monkeypatch):
    import base64
    import io
    from types import SimpleNamespace

    from PIL import Image

    from studio import direct

    path = tmp_path / "original.pdf"
    path.write_bytes(scan_pdf())
    layout = document_layout([{"text": "ABC", "rect": [0, 0, 1, 1]}])
    ocr = SimpleNamespace(
        python="unused",
        cached=lambda *args: {"layout": layout, "regions": [{"text": "ABC"}]},
    )
    monkeypatch.setattr(direct, "windows_face", lambda stem: tmp_path / "font.ttf")
    stream = io.BytesIO()
    Image.new("RGBA", (16, 16)).save(stream, "PNG")
    monkeypatch.setattr(
        direct,
        "worker",
        lambda *args: {
            "png": base64.b64encode(stream.getvalue()).decode(),
            "rows": {"0": {"spans": [], "visual": []}},
        },
    )
    draft = direct.PageDraft(source=layout["id"], language="es", lines={0: {"pieces": []}})
    result = local_preview(ocr, path, {"sha256": "abc"}, 1, draft)
    assert set(result) >= {"png", "rows", "route", "issues"}
    with pytest.raises(OcrError, match="geometría"):
        local_preview(ocr, path, {"sha256": "abc"}, 1, draft.model_copy(update={"source": "stale"}))

    layout["lines"][0]["rect"] = [0.1, 0.1, 0.2, 0.2]
    with pytest.raises(OcrError, match="geometría"):
        local_preview(ocr, path, {"sha256": "abc"}, 1, draft)


def test_localized_requires_verified_original_and_cached_layout(client, tmp_path):
    record = upload(client, scan_pdf()).json()
    url = f"/api/documents/{record['id']}/pages/1/localized"
    payload = {"source": "unknown", "language": "es", "lines": {"0": {"pieces": []}}}
    assert client.post(url, json=payload).status_code == 403
    assert client.post(url, json=payload, headers=LOCAL).status_code == 409
    next(tmp_path.rglob("original.pdf")).write_bytes(b"changed")
    error = client.post(url, json=payload, headers=LOCAL)
    assert error.status_code == 409 and "original" in error.json()["detail"]


def test_separated_replacements_and_reversed_ranges():
    pieces = [{"text": "x"}, {"start": 1, "end": 3}, {"text": "Y"}]
    assert gaps("abcd", Change(pieces=pieces)) == [(0, 1, "x"), (3, 4, "Y")]
    with pytest.raises(OcrError):
        gaps("abcd", Change(pieces=[*pieces, {"start": 2, "end": 4}]))
