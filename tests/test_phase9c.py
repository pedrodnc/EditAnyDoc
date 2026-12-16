import base64
import hashlib
import io

import pymupdf
import pytest
from PIL import Image, ImageChops, ImageDraw, ImageStat

from studio import direct
from studio.contracts import Change, Insert, Keep, PageDraft
from studio.ocr import OcrService
from studio.ocr_layout import document_layout
from studio.storage import DocumentStore
from tests.fixtures_phase9c import CROP, LINE, SAMPLE, SECOND, reading_boxes, scan_pdf, stencil_pdf
from tests.test_document_flow import LOCAL, upload
from tests.test_document_flow import client as client

REPLACE = [
    {"start": 0, "end": 7},
    {"text": "zona azul"},
    {"start": 20, "end": len(LINE)},
]
PAGES = (1, 2, 3)


def layout_for(page, rotation=0, crop=CROP):
    boxes = reading_boxes(rotation, crop if page == 3 else None)
    regions = [
        {"text": text, "rect": box, "confidence": 0.98}
        for text, box in zip((LINE, SAMPLE, SECOND), boxes, strict=True)
    ]
    layout = document_layout(regions, rotation, protected=[])
    return layout, regions


def stub_worker(state=None):
    """Compose with Pillow only; the OpenCV engine is covered by real_phase9c.py."""
    state = state if state is not None else {}

    def run(ocr, payload):
        raster = Image.open(io.BytesIO(base64.b64decode(payload["png"]))).convert("RGB")
        width, height = raster.size
        patch = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        painter = ImageDraw.Draw(patch)
        rows = {}
        for job in payload["jobs"]:
            text, cursor, kept = job["text"], 0, []
            for start, end, literal, _, _ in job["gaps"]:
                kept.append(text[cursor:start])
                kept.append(literal)
                cursor = end
            kept.append(text[cursor:])
            rendered = "".join(kept)
            style = {"family": "Arial", "variant": 0, "size": 12, "color": "#222222", "baseline": 0}
            spans = [
                {
                    "key": key,
                    "start": start,
                    "end": end,
                    "rect": job["rect"],
                    "text": literal,
                    "style": style,
                    "advances": [0],
                    "ambiguous": False,
                }
                for start, end, literal, key, _ in job["gaps"]
            ]
            rows[str(job["index"])] = {
                "stops": [],
                "spans": spans,
                "style": style,
                "mode": "retain",
                "overflow": job["index"] in state.get("overflow", ()),
                "missingFont": job["index"] in state.get("missing", ()),
                "visual": [{"rect": job["rect"], "text": rendered, "size": 12, "style": style}],
            }
            if any(literal for _, _, literal, _, _ in job["gaps"]):
                left, top, right, bottom = job["rect"]
                painter.rectangle(
                    [left * width, top * height, right * width, bottom * height],
                    fill=(255, 255, 255, 255),
                )
        stream = io.BytesIO()
        patch.save(stream, "PNG")
        return {"png": base64.b64encode(stream.getvalue()).decode(), "rows": rows}

    return run


@pytest.fixture
def installed(monkeypatch):
    layouts = {number: layout_for(number, 90 if number == 3 else 0) for number in PAGES}

    def cached(self, source, sha256, page, language, *, allow_legacy=True):
        layout, regions = layouts[page]
        return {"layout": layout, "regions": regions}

    monkeypatch.setattr(OcrService, "cached", cached, raising=False)
    monkeypatch.setattr(direct, "worker", stub_worker())
    return layouts


def draft_for(layout, lines, **extra):
    return {
        "source": layout["id"],
        "language": "es",
        "lines": lines,
        "additions": [],
    } | extra


def export(client, record, direct_text, **extra):
    payload = {"annotations": [], "blocks": [], "direct_text": direct_text} | extra
    return client.post(f"/api/documents/{record['id']}/exports", json=payload, headers=LOCAL)


def render(page, scale=2.0):
    return Image.frombytes(
        "RGB",
        (
            page.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).width,
            page.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).height,
        ),
        page.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).samples,
    )


def test_literal_text_keeps_retained_slices():
    change = Change(
        pieces=[Keep(start=0, end=7), Insert(text="zona azul"), Keep(start=20, end=len(LINE))]
    )
    assert direct.literal_text(LINE, change) == "Inicio zona azul final"


def test_utf16_ranges_map_to_code_points():
    change = Change(pieces=[Keep(start=0, end=2), Insert(text="X"), Keep(start=3, end=4)])
    assert direct.gaps("😀ab", change) == [(1, 2, "X")]
    tail = Change(pieces=[Keep(start=0, end=2), Insert(text="!")])
    assert direct.gaps("😀ab", tail) == [(1, 3, "!")]
    append = Change(pieces=[Keep(start=0, end=4), Insert(text="!")])
    assert direct.gaps("😀ab", append) == [(3, 3, "!")]


def test_route_requires_a_covering_unrotated_image():
    document = pymupdf.open(stream=scan_pdf())
    draft = PageDraft(source="x", language="es")
    lines = {"lines": [{"rect": [0, 0, 1, 1]}]}
    plain = document[0]
    assert (
        direct.choose_route(plain, draft, lines, [0], plain.get_image_info(xrefs=True))
        == "localized"
    )
    turned = document[2]
    assert (
        direct.choose_route(turned, draft, lines, [0], turned.get_image_info(xrefs=True)) == "page"
    )
    native = pymupdf.open()
    native.new_page().insert_text((40, 60), "Sin imagen")
    assert (
        direct.choose_route(native[0], draft, lines, [0], native[0].get_image_info(xrefs=True))
        == "text"
    )
    forced = PageDraft(source="x", language="es", method="page")
    assert (
        direct.choose_route(plain, forced, lines, [0], plain.get_image_info(xrefs=True)) == "page"
    )


def test_export_replaces_scan_text_and_keeps_the_original(client, installed):
    record = upload(client, scan_pdf(), "Escaneo ficticio.pdf").json()
    layout = installed[1][0]
    response = export(client, record, {"1": draft_for(layout, {"0": {"pieces": REPLACE}})})
    assert response.status_code == 201, response.text
    copy = client.get(response.json()["download"]).content
    document = pymupdf.open(stream=copy)
    assert document.page_count == 3
    text = " ".join(document[0].get_text().split())
    assert "Inicio zona azul final" in text
    assert "tramo" not in text
    assert document[1].get_text().strip() == ""
    original = client.get(f"/api/documents/{record['id']}/original").content
    assert hashlib.sha256(original).hexdigest() == record["sha256"]
    assert hashlib.sha256(copy).hexdigest() != record["sha256"]


def test_direct_native_replacement_erases_the_old_text_and_keeps_vector_art(client, installed):
    with pymupdf.open() as document:
        page = document.new_page(width=420, height=440)
        page.insert_text((42, 87), LINE, fontsize=18)
        page.draw_line((40, 74), (250, 74), color=(0.8, 0.1, 0.1))
        page.insert_text((42, 135), SAMPLE, fontsize=18)
        original = document.tobytes()
    record = upload(client, original, "Texto PDF ficticio.pdf").json()
    draft = draft_for(installed[1][0], {"0": {"pieces": REPLACE}})
    response = export(client, record, {"1": draft})
    assert response.status_code == 201, response.text
    with (
        pymupdf.open(stream=original) as before,
        pymupdf.open(stream=client.get(response.json()["download"]).content) as copy,
    ):
        page = copy[0]
        assert len(page.search_for("Inicio zona azul final")) == 1
        assert page.search_for("Muestra de estilo")
        assert not page.search_for("tramo central")
        assert not page.get_images()
        [old_path] = before[0].get_drawings()
        [new_path] = page.get_drawings()
        del old_path["seqno"], new_path["seqno"]
        assert new_path == old_path


def test_controls_links_fields_and_geometry_survive(client, installed):
    record = upload(client, scan_pdf(), "Escaneo con enlaces.pdf").json()
    layout = installed[1][0]
    response = export(client, record, {"1": draft_for(layout, {"0": {"pieces": REPLACE}})})
    assert response.status_code == 201, response.text
    copy = pymupdf.open(stream=client.get(response.json()["download"]).content)
    page = copy[0]
    assert (page.rect, page.cropbox, page.rotation) == (page.rect, page.cropbox, 0)
    assert page.cropbox == pymupdf.Rect(0, 0, 420, 440)
    assert [link["uri"] for link in page.get_links()] == ["https://example.invalid/folio"]
    assert len(list(page.annots() or ())) == 1
    assert [field.field_name for field in page.widgets() or ()] == ["campo"]
    before = pymupdf.open(stream=scan_pdf())
    assert (
        before[1].get_pixmap(matrix=pymupdf.Matrix(2, 2)).samples
        == copy[1].get_pixmap(matrix=pymupdf.Matrix(2, 2)).samples
    )


def test_deletion_removes_the_text_and_leaves_no_duplicate(client, installed):
    record = upload(client, scan_pdf(), "Escaneo borrado.pdf").json()
    layout = installed[1][0]
    lines = {"0": {"pieces": [{"start": 0, "end": 7}, {"start": 20, "end": len(LINE)}]}}
    response = export(client, record, {"1": draft_for(layout, lines)})
    assert response.status_code == 201, response.text
    copy = pymupdf.open(stream=client.get(response.json()["download"]).content)
    text = " ".join(copy[0].get_text().split())
    assert "tramo" not in text and "zona" not in text
    assert text.count("Inicio") == 1 and text.count("final") == 1
    assert copy[0].search_for("tramo") == []


def test_insertion_at_the_end_of_a_line(client, installed):
    record = upload(client, scan_pdf(), "Escaneo insercion.pdf").json()
    layout = installed[1][0]
    lines = {"0": {"pieces": [{"start": 0, "end": len(LINE)}, {"text": " y anexo"}]}}
    response = export(client, record, {"1": draft_for(layout, lines)})
    assert response.status_code == 201, response.text
    copy = pymupdf.open(stream=client.get(response.json()["download"]).content)
    assert "Inicio tramo central final y anexo" in " ".join(copy[0].get_text().split())


def test_free_paragraph_addition_is_visible_and_searchable(client, installed):
    record = upload(client, scan_pdf(), "Escaneo parrafo.pdf").json()
    layout = installed[1][0]
    draft = draft_for(
        layout,
        {},
        additions=[{"id": "a1", "point": [0.12, 0.78], "text": "Nota nueva del revisor"}],
    )
    response = export(client, record, {"1": draft})
    assert response.status_code == 201, response.text
    copy = pymupdf.open(stream=client.get(response.json()["download"]).content)
    found = copy[0].search_for("Nota nueva del revisor")
    assert found, "the addition is not searchable"
    assert found[0].y0 > 0.7 * copy[0].rect.height
    before = pymupdf.open(stream=scan_pdf())
    assert render(copy[0]) is not None and render(before[0]) is not None


def test_free_paragraph_that_does_not_fit_is_rejected(client, installed):
    record = upload(client, scan_pdf(), "Escaneo con poco espacio.pdf").json()
    addition = {"id": "a1", "point": [0.94, 0.96], "text": "Leyenda demasiado ancha"}
    draft = draft_for(installed[1][0], {}, additions=[addition])
    response = export(client, record, {"1": draft})
    assert response.status_code == 422
    assert "texto añadido no cabe" in response.json()["detail"]


def test_overflow_blocks_the_export_without_writing_a_copy(client, installed, monkeypatch):
    monkeypatch.setattr(direct, "worker", stub_worker({"overflow": {0}}))
    record = upload(client, scan_pdf(), "Escaneo desbordado.pdf").json()
    layout = installed[1][0]
    response = export(client, record, {"1": draft_for(layout, {"0": {"pieces": REPLACE}})})
    assert response.status_code == 422
    assert "línea 1" in response.json()["detail"]
    assert "no cabe" in response.json()["detail"]
    monkeypatch.setattr(direct, "worker", stub_worker())
    retry = export(client, record, {"1": draft_for(layout, {"0": {"pieces": REPLACE}})})
    assert retry.status_code == 201
    copy = pymupdf.open(stream=client.get(retry.json()["download"]).content)
    assert " ".join(copy[0].get_text().split()).count("zona azul") == 1


def test_missing_font_is_reported_before_exporting(client, installed, monkeypatch):
    monkeypatch.setattr(direct, "worker", stub_worker({"missing": {0}}))
    record = upload(client, scan_pdf(), "Escaneo fuente.pdf").json()
    layout = installed[1][0]
    response = export(client, record, {"1": draft_for(layout, {"0": {"pieces": REPLACE}})})
    assert response.status_code == 422
    assert "falta la fuente" in response.json()["detail"]


@pytest.mark.parametrize(
    ("rotation", "crop"),
    [(90, CROP), (180, CROP), (270, CROP), (180, (14.2, 24.3, 404.7, 419.8))],
)
def test_turned_and_cropped_page_uses_the_page_route(client, installed, rotation, crop):
    with pymupdf.open(stream=scan_pdf()) as original:
        original[2].set_cropbox(pymupdf.Rect(*crop))
        original[2].set_rotation(rotation)
        input_pdf = original.tobytes()
    record = upload(client, input_pdf, "Escaneo girado.pdf").json()
    layout, _ = installed[3] = layout_for(3, rotation, crop)
    addition = {"id": "a1", "point": [0.12, 0.76], "text": "Nota nueva del revisor"}
    draft = draft_for(layout, {"0": {"pieces": REPLACE}}, additions=[addition])
    response = export(client, record, {"3": draft})
    assert response.status_code == 201, response.text
    with (
        pymupdf.open(stream=input_pdf) as original,
        pymupdf.open(stream=client.get(response.json()["download"]).content) as copy,
    ):
        page = copy[2]
        assert page.rotation == rotation
        assert tuple(page.cropbox) == pytest.approx(crop, abs=1e-4)
        text = " ".join(page.get_text().split())
        assert "zona azul" in text and "tramo" not in text
        assert text.count("Muestra de estilo") == 1
        [note] = page.search_for(addition["text"])
        assert note.x0 == pytest.approx(page.cropbox.width * 0.12, abs=0.1)
        assert note.y0 == pytest.approx(page.cropbox.height * 0.76, abs=2)
        assert [span for span in page.get_texttrace() if span["type"] == 0]
        [image] = page.get_images(full=True)
        assert image[-1], "The composed image must be verified inside its Form XObject"
        assert (
            pymupdf.Pixmap(copy, image[0]).digest
            != pymupdf.Pixmap(original, original[2].get_images()[0][0]).digest
        )
        assert render(copy[1]).tobytes() == render(original[1]).tobytes()


def test_page_addition_uses_edited_line_style_without_dropping_the_edit(client, installed):
    record = upload(client, scan_pdf(), "Escaneo con inserción y reemplazo.pdf").json()
    addition = {"id": "a1", "point": [0.75, 0.18], "text": "Nota"}
    draft = draft_for(
        installed[1][0], {"0": {"pieces": REPLACE}}, method="page", additions=[addition]
    )
    response = export(client, record, {"1": draft})
    assert response.status_code == 201, response.text
    with pymupdf.open(stream=client.get(response.json()["download"]).content) as copy:
        page = copy[0]
        text = " ".join(page.get_text().split())
        assert "Inicio zona azul final" in text and "tramo" not in text
        assert page.search_for("Nota")
        assert len(page.get_links()) == len(list(page.annots())) == len(list(page.widgets())) == 1


def test_geometry_and_hash_of_other_pages_are_untouched(client, installed):
    record = upload(client, scan_pdf(), "Escaneo multipagina.pdf").json()
    layout = installed[1][0]
    response = export(client, record, {"1": draft_for(layout, {"0": {"pieces": REPLACE}})})
    assert response.status_code == 201, response.text
    copy = pymupdf.open(stream=client.get(response.json()["download"]).content)
    before = pymupdf.open(stream=scan_pdf())
    for index in (1, 2):
        assert (
            copy[index].get_pixmap(matrix=pymupdf.Matrix(2, 2)).samples
            == before[index].get_pixmap(matrix=pymupdf.Matrix(2, 2)).samples
        )
    assert client.get(f"/api/documents/{record['id']}/original").content == scan_pdf()


def test_localized_preview_reports_route_and_issues(client, installed):
    record = upload(client, scan_pdf(), "Escaneo vista.pdf").json()
    layout = installed[1][0]
    url = f"/api/documents/{record['id']}/pages/1/localized?language=es"
    payload = draft_for(layout, {"0": {"pieces": REPLACE}})
    response = client.post(
        "/api/documents/" + record["id"] + "/pages/1/localized", json=payload, headers=LOCAL
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["route"] == "localized"
    assert body["rows"]["0"]["spans"][0]["text"] == "zona azul"
    assert [item for item in body["removed"] if "tramo" in item[1]]
    del url


@pytest.mark.parametrize(
    ("fixture", "method", "route"),
    [(scan_pdf, "auto", "localized"), (stencil_pdf, "auto", "stencil"), (scan_pdf, "page", "page")],
)
def test_marked_area_preview_uses_the_export_raster(
    tmp_path, installed, monkeypatch, fixture, method, route
):
    source = tmp_path / "synthetic.pdf"
    source.write_bytes(fixture())
    draft = PageDraft(
        source=installed[1][0]["id"],
        language="es",
        method=method,
        areas=[{"id": "test", "action": "add", "rect": (0.1, 0.55, 0.5, 0.68), "text": "Nota"}],
    )
    rasters = []

    def worker(ocr, payload):
        rasters.append((payload["scale"], payload["png"]))
        return stub_worker()(ocr, payload) | {"areas": {"test": {"visual": []}}}

    monkeypatch.setattr(direct, "worker", worker)
    ocr = OcrService(DocumentStore(tmp_path))
    review = direct.build_patch(ocr, source, "hash", 1, draft, preview=True)
    export_patch = direct.build_patch(ocr, source, "hash", 1, draft)
    assert review.route == export_patch.route == route
    assert rasters[0] == rasters[1]


def test_unknown_page_and_stale_layout_are_rejected(client, installed):
    record = upload(client, scan_pdf(), "Escaneo invalido.pdf").json()
    layout = installed[1][0]
    assert (
        export(
            client,
            record,
            {"9": draft_for(layout, {"0": {"pieces": REPLACE}})},
        ).status_code
        == 422
    )
    stale = export(
        client, record, {"1": draft_for(layout | {"id": "otra"}, {"0": {"pieces": REPLACE}})}
    )
    assert stale.status_code == 409


def test_annotation_and_direct_text_share_the_copy(client, installed):
    record = upload(client, scan_pdf(), "Escaneo anotado.pdf").json()
    layout = installed[1][0]
    note = {"page": 2, "rect": [0.1, 0.1, 0.6, 0.2], "style": "outline", "note": "Revisar"}
    response = export(
        client, record, {"1": draft_for(layout, {"0": {"pieces": REPLACE}})}, annotations=[note]
    )
    assert response.status_code == 201, response.text
    copy = pymupdf.open(stream=client.get(response.json()["download"]).content)
    assert "zona azul" in " ".join(copy[0].get_text().split())
    assert len(list(copy[1].annots() or ())) == 1


def test_job_specs_bound_the_free_space():
    regions = [
        {"text": "Primera linea del bloque", "rect": [0.1, 0.1, 0.9, 0.12]},
        {"text": "Segunda linea del bloque", "rect": [0.1, 0.13, 0.9, 0.15]},
    ]
    layout = document_layout(regions, 0, protected=[])
    draft = PageDraft(
        source=layout["id"], language="es", lines={0: {"pieces": [], "joinNext": True}}
    )
    jobs = direct.job_specs(layout, draft)
    assert jobs[0]["consume"] == [1]
    assert jobs[1]["sample"], "The worker must receive the geometry of the absorbed line"
    assert jobs[0]["width"] >= layout["lines"][0]["rect"][2]
    assert layout["lines"][0]["rect"][3] <= jobs[0]["bottom"] <= 0.995
    assert jobs[0]["step"] > 0


def test_page_delta_tolerates_resampling_but_not_new_strokes():
    blank = Image.new("RGB", (40, 40), "white")
    noise = blank.copy()
    noise.putpixel((5, 5), (250, 250, 250))
    assert direct.delta(blank, noise)["over"] == 0.0
    stroke = blank.copy()
    ImageDraw.Draw(stroke).rectangle((10, 10, 20, 20), fill="black")
    result = direct.delta(blank, stroke)
    assert result["over"] > 5 and result["max"] > 200
    assert direct.delta(blank, blank) == {"mean": 0.0, "max": 0, "over": 0.0}
    assert ImageChops.difference(blank, stroke).getbbox() == (10, 10, 21, 21)
    assert ImageStat.Stat(stroke).mean[0] < 255


def test_resource_check_rejects_an_unused_image_in_a_form():
    composed = direct.raster_png(Image.new("RGB", (20, 20), "white"))
    with pymupdf.open() as document, pymupdf.open(stream=scan_pdf()) as original:
        page = document.new_page()
        page.insert_image(page.rect, stream=composed)
        assert direct.has_only_composed_image(page, composed)
        page.wrap_contents()
        content = document.xref_get_key(page.xref, "Contents")[1]
        page.show_pdf_page(page.rect, original, 1)
        document.xref_set_key(page.xref, "Contents", content)
        with pymupdf.open(stream=document.tobytes()) as copy:
            page = copy[0]
            assert len(page.get_image_info()) == 1
            assert any(row[-1] for row in page.get_images(full=True))
            assert not direct.has_only_composed_image(page, composed)
