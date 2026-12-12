import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from .contracts import ExportRequest, TemplateBlock
from .pdf import (
    STAMP,
    PdfError,
    add_annotation,
    display_box,
    on_page,
    open_pdf,
    stamp_page,
)

FONTS = {"sans": "helv", "serif": "tiro", "mono": "cour"}


@dataclass
class Layout:
    lines: list[str]
    origins: list[pymupdf.Point]
    font: pymupdf.Font


def layout_text(block: TemplateBlock, box: pymupdf.Rect) -> Layout:
    font = pymupdf.Font(FONTS[block.family])
    if any(not font.has_glyph(ord(char)) for char in block.text if char != "\n"):
        raise PdfError("La fuente elegida no contiene todos los caracteres del bloque.")
    size = block.size
    margin = 2
    step = (font.ascender - font.descender) * size * block.line_height
    result = Layout([], [], font)
    baseline = box.y0 + margin + size * font.ascender
    paragraphs = block.text.split("\n")
    for paragraph_index, paragraph in enumerate(paragraphs):
        # Keep each whitespace run with its preceding word; measure actual glyph widths.
        chunks = re.split(r"( +)", paragraph)
        line = ""
        indent = block.indent
        available = box.width - 2 * margin - indent
        for index in range(0, len(chunks), 2):
            token = chunks[index]
            separator = chunks[index - 1] if index else ""
            candidate = line + separator + token
            if line and font.text_length(candidate, fontsize=size) > available:
                baseline = place_line(result, block, box, line, indent, baseline, step)
                line = token
                indent = 0
                available = box.width - 2 * margin
            else:
                line = candidate
        baseline = place_line(result, block, box, line, indent, baseline, step)
        if paragraph_index < len(paragraphs) - 1:
            baseline += block.paragraph_gap
    return result


def place_line(layout, block, box, line, indent, baseline, step):
    width = layout.font.text_length(line, fontsize=block.size)
    available = box.width - 4 - indent
    if width > available or baseline - layout.font.descender * block.size > box.y1 - 2:
        raise PdfError(f"Desbordamiento en un bloque de la página {block.page}.")
    offset = {"left": 0, "center": (available - width) / 2, "right": available - width}
    layout.lines.append(line)
    layout.origins.append(pymupdf.Point(box.x0 + 2 + indent + offset[block.align], baseline))
    return baseline + step


def insert_blocks(page, edits, boxes, stamp):
    if not edits:
        return []
    annotations = list(page.annots() or ())
    if any(annot.type[0] == pymupdf.PDF_ANNOT_REDACT for annot in annotations):
        raise PdfError("La página contiene una censura pendiente de aplicar en el PDF original.")
    protected = (
        *(pymupdf.Rect(image["bbox"]) for image in page.get_image_info()),
        *(link["from"] for link in page.get_links()),
        *(annot.rect for annot in annotations),
        *(widget.rect for widget in page.widgets() or ()),
    )
    layouts = []
    for edit, box in zip(edits, boxes, strict=True):
        pdf_box = box * page.derotation_matrix
        if box.intersects(stamp):
            raise PdfError("Un bloque se solapa con la marca de procedencia.")
        if any(pdf_box.intersects(other) for other in protected):
            raise PdfError("El bloque se solapa con una imagen, enlace, campo o anotación.")
        layouts.append(layout_text(edit, box))
        page.add_redact_annot(pdf_box, fill=False, cross_out=False)

    page.apply_redactions(
        images=pymupdf.PDF_REDACT_IMAGE_NONE,
        graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
        text=pymupdf.PDF_REDACT_TEXT_REMOVE,
    )
    for edit, layout in zip(edits, layouts, strict=True):
        color = pymupdf.sRGB_to_pdf(int(edit.color[1:], 16))
        for line, origin in zip(layout.lines, layout.origins, strict=True):
            if line:
                page.insert_text(
                    origin * page.derotation_matrix,
                    line,
                    fontsize=edit.size,
                    fontname=FONTS[edit.family],
                    color=color,
                    rotate=page.rotation,
                )
    return layouts


def verify_text(page, layouts, boxes):
    flags = pymupdf.TEXTFLAGS_DICT | pymupdf.TEXT_INHIBIT_SPACES
    flags &= ~pymupdf.TEXT_PRESERVE_IMAGES
    for layout, box in zip(layouts, boxes, strict=True):
        clipped = page.get_text("dict", clip=box * page.derotation_matrix, flags=flags)
        lines = [
            "".join(span["text"] for span in line["spans"])
            for block in clipped["blocks"]
            for line in block["lines"]
        ]
        if lines != [line for line in layout.lines if line]:
            raise PdfError(
                f"El texto exportado difiere del solicitado en la página {page.number + 1}."
            )


def equal_outside(before, after, rectangles) -> bool:
    if (before.width, before.height, before.n) != (after.width, after.height, after.n):
        return False
    original, edited = before.samples_mv, after.samples_mv
    for y in range(before.height):
        start = 0
        row = y * before.stride
        for box in rectangles:
            if box.y0 <= y < box.y1:
                left = max(0, box.x0) * before.n
                if (
                    left > start
                    and original[row + start : row + left] != edited[row + start : row + left]
                ):
                    return False
                start = max(start, min(before.width, box.x1) * before.n)
        if original[row + start : row + before.stride] != edited[row + start : row + before.stride]:
            return False
    return True


def checked_copy(source: Path, payload: ExportRequest, preview_page: int | None = None):
    with open_pdf(source) as document:
        if preview_page is not None:
            on_page(document, preview_page)
        specifications = []
        for page in document:
            number = page.number + 1
            edits = [block for block in payload.blocks if block.page == number]
            boxes = [display_box(page, edit.rect) for edit in edits]
            for i, box in enumerate(boxes):
                if any(box.intersects(other) for other in boxes[:i]):
                    raise PdfError(f"Hay bloques solapados en la página {number}.")
            stamp = stamp_page(page, draw=False)
            layouts = insert_blocks(page, edits, boxes, stamp)
            allowed = boxes + [stamp]
            for annotation in payload.annotations:
                if annotation.page == number:
                    box = add_annotation(page, annotation)
                    if box.intersects(stamp):
                        raise PdfError("Una anotación se solapa con la marca de procedencia.")
                    allowed.append(box)
            stamp_page(page)
            specifications.append((allowed, layouts, boxes, stamp))
        meta = dict(document.metadata or {})
        meta["subject"] = STAMP
        document.set_metadata(meta)
        data = document.tobytes(garbage=3, deflate=True)
        preview = None
        with pymupdf.open(source) as original, pymupdf.open(stream=data) as copy:
            if copy.metadata["subject"] != STAMP:
                raise PdfError("No se pudo verificar el asunto de procedencia.")
            for page, before, specification in zip(copy, original, specifications, strict=True):
                allowed, layouts, boxes, stamp = specification
                verify_text(page, layouts, boxes)
                if STAMP not in page.get_textbox(stamp * page.derotation_matrix):
                    raise PdfError("No se pudo verificar la marca de procedencia.")
                scale = min(1200 / page.rect.width, 1600 / page.rect.height)
                matrix = pymupdf.Matrix(scale, scale)
                masks = sorted([(box * matrix).irect for box in allowed], key=lambda box: box.x0)
                old_pixels = before.get_pixmap(matrix=matrix)
                new_pixels = page.get_pixmap(matrix=matrix)
                if not equal_outside(old_pixels, new_pixels, masks):
                    raise PdfError(
                        f"Cambios visuales fuera de las regiones en la página {page.number + 1}."
                    )
                if page.number + 1 == preview_page:
                    preview = new_pixels.tobytes("png")
        return data, preview
