import io
from types import SimpleNamespace
from uuid import uuid4

import pymupdf
import pytest
from PIL import Image, ImageChops, ImageDraw

from studio.contracts import EditArea, PageDraft
from studio.direct import area_specs, insert_hidden, replace_stencil_regions, verify_page
from studio.document_ai import CANVAS, DocumentAI, model_input
from studio.fonts import windows_face
from studio.ocr import OcrError
from studio.scan_layers import clear_scan_layers, scan_stencils
from tests.fixtures_phase9c import stencil_pdf


def image_bytes(image, kind="PNG"):
    buffer = io.BytesIO()
    image.save(buffer, kind)
    return buffer.getvalue()


@pytest.mark.skipif(not windows_face("arial"), reason="The Windows Arial face is unavailable.")
def test_searchable_scan_text_preserves_euros_and_typographic_punctuation():
    literal = "Total: 12,34 € — «revisión» y “prueba”."
    with pymupdf.open() as document:
        page = document.new_page(width=400, height=400)
        region = (0.25, 0.1, 0.9, 0.14)
        state = {"helv": pymupdf.Font("helv"), "occupied": set()}
        insert_hidden(page, page.rect, region, literal, 11, state)
        with pymupdf.open(stream=document.tobytes()) as copy:
            assert copy[0].get_text().strip() == literal


def compound_scan(document, background_format="PNG"):
    page = document.new_page(width=110, height=70)
    background = Image.new("L", (220, 140), 252)
    ImageDraw.Draw(background).rectangle((51, 35, 97, 44), fill=234)
    xref_paper = page.insert_image(page.rect, stream=image_bytes(background, background_format))
    stencil = Image.new("1", background.size, 255)
    ink = ImageDraw.Draw(stencil)
    ink.rectangle((52, 33, 99, 45), fill=0)
    ink.rectangle((52, 90, 99, 100), fill=0)
    xref_mask = page.insert_image(page.rect, stream=image_bytes(stencil))
    document.xref_set_key(xref_mask, "ImageMask", "true")
    document.xref_set_key(xref_mask, "ColorSpace", "null")
    document.xref_set_key(xref_mask, "BitsPerComponent", "1")
    document.update_stream(xref_mask, stencil.tobytes())
    return page, xref_paper, xref_mask


def test_compound_scan_clears_the_ink_and_background_samples_without_resampling():
    with pymupdf.open() as document:
        page, paper, mask = compound_scan(document)
        original = document.tobytes()
        scan = scan_stencils(page, page.get_image_info(xrefs=True))
        assert scan
        allowed = pymupdf.Rect(22.5, 13.5, 53.5, 26.5)
        clear_scan_layers(document, scan, [allowed])
        with (
            pymupdf.open(stream=original) as before,
            pymupdf.open(stream=document.tobytes()) as after,
        ):
            for scale in (1, 2, 3):
                matrix = pymupdf.Matrix(scale, scale)
                old = before[0].get_pixmap(matrix=matrix)
                new = after[0].get_pixmap(matrix=matrix)
                diff = ImageChops.difference(
                    Image.frombytes("RGB", (old.width, old.height), old.samples),
                    Image.frombytes("RGB", (new.width, new.height), new.samples),
                )
                assert diff.getbbox()
                diff.paste(0, tuple((allowed * matrix).irect))
                assert diff.getbbox() is None
            samples = Image.frombytes("1", (220, 140), after.xref_stream(mask))
            assert samples.getpixel((60, 39)) == 255 and samples.getpixel((60, 95)) == 0
            assert after.xref_stream(paper)[39 * 220 + 60] == 252


def test_stencil_export_preserves_composed_pixels_in_fractional_region():
    with pymupdf.open() as document:
        page, _, _ = compound_scan(document, "JPEG")
        original = document.tobytes()
        raster = page.get_pixmap(matrix=pymupdf.Matrix(2, 2))
        composed = Image.frombytes("RGB", (raster.width, raster.height), raster.samples)
        region = (20.2 / 110, 12.2 / 70, 90.3 / 110, 40.3 / 70)
        draw = ImageDraw.Draw(composed)
        draw.rectangle((41, 25, 179, 79), fill="white")
        for x in range(41, 180, 2):
            draw.line((x, 25, x, 79), fill="black")
        patch = SimpleNamespace(
            number=1,
            route="stencil",
            crop=page.rect,
            scale=2,
            edited=[],
            areas=[{"id": "test", "action": "replace", "rect": region, "text": ""}],
            area_rows={"test": {"visual": []}},
            additions=[],
            addition_lines=[],
            scan_layers=scan_stencils(page, page.get_image_info(xrefs=True)),
            composite=image_bytes(composed),
            display=image_bytes(composed),
        )
        replace_stencil_regions(page, patch)
        with (
            pymupdf.open(stream=original) as before,
            pymupdf.open(stream=document.tobytes()) as after,
        ):
            assert verify_page(before[0], after[0], patch)["over"] == 0


@pytest.mark.parametrize("scale", [300 / 72, 4.5, 3.125])
def test_large_stencil_tile_keeps_pixel_grid_after_pdf_roundtrip(scale):
    with pymupdf.open(stream=stencil_pdf()) as document:
        page = document[0]
        matrix = pymupdf.Matrix(scale, scale)
        raster = page.get_pixmap(matrix=matrix)
        composed = Image.frombytes("RGB", (raster.width, raster.height), raster.samples)
        region = (0.06345, 0.11721, 0.88932, 0.83947)
        draw = ImageDraw.Draw(composed)
        for x in range(int(60 * scale), int(365 * scale), 4):
            draw.line((x, 90 * scale, x, 360 * scale), fill="black", width=2)
        patch = SimpleNamespace(
            crop=page.rect,
            scale=scale,
            areas=[{"action": "replace", "rect": region}],
            scan_layers=scan_stencils(page, page.get_image_info(xrefs=True)),
            composite=image_bytes(composed),
        )
        replace_stencil_regions(page, patch)
        with pymupdf.open(stream=document.tobytes()) as copy:
            rendered = copy[0].get_pixmap(matrix=matrix)
            assert rendered.samples == composed.tobytes()


def test_compound_scan_avoids_mutating_shared_image_resources():
    with pymupdf.open() as document:
        _, _, mask = compound_scan(document)
        other = document.new_page(width=110, height=70)
        other.insert_image(other.rect, xref=mask)
        page = document[0]
        assert scan_stencils(page, page.get_image_info(xrefs=True)) is None


def test_compound_scan_keeps_the_jpeg_decoder_for_the_original_paper():
    with pymupdf.open() as document:
        page, paper, mask = compound_scan(document, "JPEG")
        original_stream = document.xref_stream_raw(paper)
        original_mask = document.xref_stream_raw(mask)
        scan = scan_stencils(page, page.get_image_info(xrefs=True))
        assert scan and scan.background is None
        clear_scan_layers(document, scan, [pymupdf.Rect(22.5, 13.5, 53.5, 26.5)])
        assert document.xref_stream_raw(paper) == original_stream
        assert "DCTDecode" in document.xref_get_key(paper, "Filter")[1]
        assert document.xref_stream_raw(mask) != original_mask


@pytest.mark.parametrize(
    ("rect", "action", "protected", "message"),
    [
        ([0.2, 0.1, 0.8, 0.3], "replace", [[0.3, 0.1, 0.4, 0.4]], "protegido"),
        ([0.2, 0.1, 0.6, 0.3], "replace", [], "corta una línea"),
        ([0.2, 0.1, 0.8, 0.3], "add", [], "superpone"),
    ],
)
def test_area_validates_protected_items_cut_lines_and_addition_obstacles(
    rect, action, protected, message
):
    layout = {"lines": [{"rect": [0.25, 0.15, 0.7, 0.2], "words": []}]}
    regions = [{"text": "Ejemplo sintético"}]
    draft = PageDraft(
        source="source",
        language="es",
        areas=[EditArea(id="a", action=action, text="Introducción.", rect=rect)],
    )
    with pytest.raises(OcrError, match=message):
        area_specs(draft, layout, protected, {}, regions, None)


def test_ai_input_never_contains_pixels_from_neighbouring_areas():
    page = Image.new("RGB", (200, 100), (180, 0, 60))
    page.paste((225, 230, 219), (41, 31, 159, 69))
    canvas, frame = model_input(page, (0.201, 0.301, 0.799, 0.699))
    assert canvas.size == CANVAS
    assert canvas.getcolors() == [(CANVAS[0] * CANVAS[1], (225, 230, 219))]
    assert frame[2] - frame[0] == CANVAS[0] and frame[3] - frame[1] < CANVAS[1]


def test_ai_result_is_bound_to_the_same_pdf_page_layout_and_rectangle(tmp_path):
    doc_id = uuid4()
    path = tmp_path / doc_id.hex / "original.pdf"
    key = uuid4()
    scope = {
        "document": str(doc_id),
        "sha256": "a",
        "page": 2,
        "source": "layout",
        "rect": [0.2, 0.1, 0.8, 0.3],
    }

    class Visual:
        def record(self, found):
            assert found == key
            return {"document_area": scope}

    ai = DocumentAI(None, None, Visual())
    area = EditArea(id="a", action="replace", rect=(0.2, 0.1, 0.8, 0.31), background=str(key))
    with pytest.raises(OcrError, match="otra región"):
        ai.background(path, "a", 2, "layout", area)
    with pytest.raises(OcrError, match="No se encuentra"):
        ai.background(path, "a", 1, "layout", area)
