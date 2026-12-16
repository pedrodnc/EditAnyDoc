"""Synthetic pages for 9C. No real OCR, font or model is required."""

import io

import pymupdf
from PIL import Image

LINE = "Inicio tramo central final"
SAMPLE = "Muestra de estilo"
SECOND = "Segunda linea de control"
CROP = (14, 24, 405, 420)

# Typical Paddle line boxes for the three drawn runs, in unrotated points.
BOXES = {
    LINE: (41, 70, 272, 94),
    SAMPLE: (41, 121, 205, 141),
    SECOND: (41, 160, 258, 180),
}


def drawn_page(width=420, height=440, scale=3):
    source = pymupdf.open()
    page = source.new_page(width=width, height=height)
    page.insert_text((42, 87), LINE, fontsize=21, color=(0.1, 0.17, 0.24))
    page.insert_text((42, 135), SAMPLE, fontsize=18)
    page.draw_rect((35, 160, 360, 196), width=1.3)
    page.insert_text((42, 190), SECOND, fontsize=20)
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale))
    image = Image.open(io.BytesIO(pixmap.tobytes("png")))
    source.close()
    return image


def scanned_page(width=420, height=440, quality=88):
    document = pymupdf.open()
    page = document.new_page(width=width, height=height)
    stream = io.BytesIO()
    drawn_page(width, height).save(stream, "JPEG", quality=quality)
    page.insert_image(page.rect, stream=stream.getvalue())
    return document, page


def stencil_pdf():
    """A synthetic compound scan with a JPEG paper layer and one text mask."""
    ink = drawn_page(scale=300 / 72).convert("1", dither=Image.Dither.NONE)
    with pymupdf.open() as document:
        page = document.new_page(width=420, height=440)
        paper = io.BytesIO()
        Image.new("L", ink.size, 252).save(paper, "JPEG")
        page.insert_image(page.rect, stream=paper.getvalue(), keep_proportion=False)
        mask = io.BytesIO()
        ink.save(mask, "PNG")
        xref = page.insert_image(page.rect, stream=mask.getvalue(), keep_proportion=False)
        document.xref_set_key(xref, "ImageMask", "true")
        document.xref_set_key(xref, "ColorSpace", "null")
        document.update_stream(xref, ink.tobytes())
        return document.tobytes(deflate=True)


_SCAN = []


def scan_pdf():
    """Three pages: a scan with interactions, a control scan and a turned crop."""
    if _SCAN:
        return _SCAN[0]
    document = pymupdf.open()
    for index in range(3):
        page = document.new_page(width=420, height=440)
        stream = io.BytesIO()
        drawn_page().save(stream, "JPEG", quality=88)
        page.insert_image(page.rect, stream=stream.getvalue())
        if index == 0:
            page.insert_link(
                {
                    "kind": pymupdf.LINK_URI,
                    "from": pymupdf.Rect(40, 20, 200, 40),
                    "uri": "https://example.invalid/folio",
                }
            )
            annot = page.add_rect_annot(pymupdf.Rect(280, 210, 360, 250))
            annot.set_info(title="Local Document Studio", content="Revisar")
            annot.update()
            widget = pymupdf.Widget()
            widget.field_name = "campo"
            widget.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
            widget.rect = pymupdf.Rect(60, 300, 300, 330)
            page.add_widget(widget)
        if index == 2:
            page.set_cropbox(pymupdf.Rect(*CROP))
            page.set_rotation(90)
    _SCAN.append(document.tobytes(deflate=True))
    document.close()
    return _SCAN[0]


def reading_boxes(rotation=0, crop=None):
    """Normalized reading rectangles for the three runs of one page."""
    left, top, right, bottom = crop or (0, 0, 420, 440)
    boxes = []
    for text in (LINE, SAMPLE, SECOND):
        x0, y0, x1, y1 = BOXES[text]
        boxes.append(
            [
                (x0 - left) / (right - left),
                (y0 - top) / (bottom - top),
                (x1 - left) / (right - left),
                (y1 - top) / (bottom - top),
            ]
        )
    return boxes


def fake_ocr(layout, regions, python="unused"):
    """Minimal stand-in for OcrService: only the cache lookup is needed."""

    class Ocr:
        def __init__(self):
            self.python = python

        def cached(self, path, sha256, page, language):
            return {"layout": layout, "regions": regions}

    return Ocr()
