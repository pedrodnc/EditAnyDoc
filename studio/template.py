import re
from dataclasses import dataclass
from pathlib import Path
from unicodedata import bidirectional, category

import pymupdf

from .contracts import ExportRequest, TemplateBlock
from .direct import apply_page, build_patch, verify_page
from .export_policy import pdf_provenance
from .fonts import embed_face, resolve_font
from .ocr import OcrError
from .pdf import (
    PdfError,
    add_annotation,
    display_box,
    on_page,
    open_pdf,
)


@dataclass
class Layout:
    lines: list[str]
    origins: list[pymupdf.Point]
    encoded: list[str]
    font: pymupdf.Font
    font_name: str
    font_file: str | None


def layout_text(block: TemplateBlock, box: pymupdf.Rect) -> Layout:
    name, file, font = resolve_font(block.family, block.bold, block.italic)
    for char in dict.fromkeys(block.text.replace("\n", "")):
        if category(char).startswith("M") or bidirectional(char) in {"R", "AL", "AN"}:
            raise PdfError(
                "El compositor requiere texto de izquierda a derecha y tildes precompuestas."
            )
        if not font.has_glyph(ord(char)):
            raise PdfError(f"La fuente elegida no contiene «{char}» (U+{ord(char):04X}).")
        if file is None:
            try:
                char.encode("cp1252")
            except UnicodeEncodeError as exc:
                raise PdfError(
                    f"La fuente PDF no puede codificar «{char}». Prueba una familia Windows."
                ) from exc
    size = block.size
    margin = 2
    step = (font.ascender - font.descender) * size * block.line_height
    result = Layout([], [], [], font, name, file)
    baseline = box.y0 + margin + size * font.ascender
    paragraphs = block.text.split("\n\n" if block.paragraph_break == "blank_line" else "\n")
    for paragraph_index, paragraph in enumerate(paragraphs):
        indent = block.indent
        for hard_line in paragraph.split("\n"):
            baseline = wrap_line(result, block, box, hard_line, indent, baseline, step)
            indent = 0
        if paragraph_index < len(paragraphs) - 1:
            baseline += block.paragraph_gap
    return result


def wrap_line(layout, block, box, text, indent, baseline, step):
    font, size = layout.font, block.size
    chunks = re.split(r"( +)", text)
    line = ""
    available = box.width - 4 - indent
    for index in range(0, len(chunks), 2):
        token = chunks[index]
        separator = chunks[index - 1] if index else ""
        candidate = line + separator + token
        if line and font.text_length(candidate, fontsize=size) > available:
            baseline = place_line(layout, block, box, line, indent, baseline, step, wrapped=True)
            line = token
            indent = 0
            available = box.width - 4
        else:
            line = candidate
    return place_line(layout, block, box, line, indent, baseline, step)


def place_line(layout, block, box, line, indent, baseline, step, *, wrapped=False):
    width = layout.font.text_length(line, fontsize=block.size)
    available = box.width - 4 - indent
    if width > available or baseline - layout.font.descender * block.size > box.y1 - 2:
        raise PdfError(f"Desbordamiento en un bloque de la página {block.page}.")
    leftover = available - width
    offset = {"left": 0, "center": leftover / 2, "right": leftover, "justify": 0}
    gaps = (
        list(re.finditer(r"(?<=\S) +(?=\S)", line)) if wrapped and block.align == "justify" else []
    )
    layout.lines.append(line)
    layout.encoded.append(encode_line(layout, line, gaps, leftover / block.size))
    layout.origins.append(pymupdf.Point(box.x0 + 2 + indent + offset[block.align], baseline))
    return baseline + step


def encode_line(layout, line, gaps, leftover_em):
    # PDF TJ adjustments apply to both WinAnsi and Unicode fonts.
    # Encoding every glyph also prevents literal text from being parsed as PDF syntax.
    def encode(text):
        if layout.font_file is None:
            return text.encode("cp1252").hex()
        return "".join(f"{layout.font.has_glyph(ord(char)):04x}" for char in text)

    segments = []
    start = 0
    for gap in gaps:
        segments.append(
            f"<{encode(line[start : gap.end()])}> {-1000 * leftover_em / len(gaps):.4f}"
        )
        start = gap.end()
    segments.append(f"<{encode(line[start:])}>")
    return "[" + " ".join(segments) + "]"


def insert_blocks(page, edits, boxes):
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
        if any(pdf_box.intersects(other) for other in protected):
            raise PdfError(
                "El bloque se solapa con una imagen, enlace, campo o anotación. "
                "Para escaneados, usa el panel OCR para revisar la transcripción."
            )
        layouts.append(layout_text(edit, box))
        page.add_redact_annot(pdf_box, fill=False, cross_out=False)

    page.apply_redactions(
        images=pymupdf.PDF_REDACT_IMAGE_NONE,
        graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
        text=pymupdf.PDF_REDACT_TEXT_REMOVE,
    )
    occupied = {record[4] for record in page.get_fonts()}
    faces = {}
    for edit, layout in zip(edits, layouts, strict=True):
        if layout.font_name not in faces:
            faces[layout.font_name] = insert_face(page, layout, occupied)
        color = pymupdf.sRGB_to_pdf(int(edit.color[1:], 16))
        shape = page.new_shape()
        for line, encoded, origin in zip(layout.lines, layout.encoded, layout.origins, strict=True):
            if line:
                shape.insert_text(
                    origin * page.derotation_matrix,
                    encoded,
                    fontsize=edit.size,
                    fontname=faces[layout.font_name],
                    color=color,
                    rotate=page.rotation,
                )
        shape.commit()
    return layouts


def insert_face(page, layout, occupied):
    return embed_face(page, layout.font_name, layout.font_file, layout.font, occupied)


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
        # MuPDF can segment widely justified words into separate text lines.
        # The real space glyphs remain in the content stream.
        expected = [line for line in layout.lines if line]
        if lines != expected and not (
            any("> -" in encoded for encoded in layout.encoded)
            and "".join(lines) == "".join(expected)
        ):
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


def checked_copy(
    source: Path,
    payload: ExportRequest,
    preview_page: int | None = None,
    *,
    sha256: str,
    page_only: bool = False,
    ocr=None,
    area_background=None,
):
    patches = {}
    if payload.direct_text:
        if ocr is None:
            raise PdfError("La edición directa necesita el motor OCR local.")
        require_clean(build_direct_patches(ocr, source, payload, sha256, patches, area_background))
    with open_pdf(source) as document:
        if preview_page is not None:
            on_page(document, preview_page)
        if page_only and preview_page is None:
            raise ValueError("A page-specific preview requires a page number.")
        page_indices = [preview_page - 1] if page_only else range(document.page_count)
        specifications = []
        for index in page_indices:
            page = document[index]
            number = page.number + 1
            edits = [block for block in payload.blocks if block.page == number]
            boxes = [display_box(page, edit.rect) for edit in edits]
            for i, box in enumerate(boxes):
                if any(box.intersects(other) for other in boxes[:i]):
                    raise PdfError(f"Hay bloques solapados en la página {number}.")
            layouts = insert_blocks(page, edits, boxes)
            allowed = boxes.copy()
            for annotation in payload.annotations:
                if annotation.page == number:
                    allowed.append(add_annotation(page, annotation))
            patch = patches.get(number)
            if patch is not None:
                apply_page(page, patch)
            specifications.append((allowed, layouts, boxes, patch))
        pdf_provenance(
            document,
            {
                "source_sha256": sha256,
                "annotations": [item.page for item in payload.annotations],
                "text_blocks": [item.page for item in payload.blocks],
                "direct_pages": [
                    {"page": number, "route": patch.route} for number, patch in patches.items()
                ],
            },
        )
        data = document.tobytes(garbage=3, deflate=True)
        preview = None
        with pymupdf.open(source) as original, pymupdf.open(stream=data) as copy:
            for index, specification in zip(page_indices, specifications, strict=True):
                page, before = copy[index], original[index]
                allowed, layouts, boxes, patch = specification
                verify_text(page, layouts, boxes)
                scale = min(1200 / page.rect.width, 1600 / page.rect.height)
                matrix = pymupdf.Matrix(scale, scale)
                if patch is not None:
                    verify_page(before, page, patch)
                else:
                    masks = sorted(
                        [(box * matrix).irect for box in allowed], key=lambda item: item.x0
                    )
                    old_pixels = before.get_pixmap(matrix=matrix)
                    new_pixels = page.get_pixmap(matrix=matrix)
                    if not equal_outside(old_pixels, new_pixels, masks):
                        number = page.number + 1
                        raise PdfError(
                            f"Cambios visuales fuera de las regiones en la página {number}."
                        )
        if preview_page is not None:
            # Use a fresh image cache, as an independent viewer does when it opens the copy.
            with pymupdf.open(stream=data) as rendered:
                page = rendered[preview_page - 1]
                scale = min(1200 / page.rect.width, 1600 / page.rect.height)
                preview = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).tobytes("png")
        return data, preview


def build_direct_patches(ocr, source, payload, sha256, patches, area_background=None):
    with open_pdf(source) as document:
        pages = document.page_count
    for number, draft in sorted(payload.direct_text.items()):
        if not 1 <= number <= pages:
            raise PdfError("Una edición directa referencia una página inexistente.")
        if not draft.lines and not draft.additions and not draft.areas:
            continue
        patches[number] = build_patch(
            ocr, source, sha256, number, draft, area_background=area_background
        )
    return patches


def require_clean(patches):
    problems = []
    for number, patch in sorted(patches.items()):
        for issue in patch.issues:
            label = {
                "overflow": "no cabe el texto",
                "font": "falta la fuente",
                "occupied": "la zona de inserción tiene contenido",
            }[issue["kind"]]
            where = f"línea {issue['line']}" if "line" in issue else "zona marcada"
            problems.append(f"página {number}, {where}: {label}")
    if problems:
        raise OcrError(
            "La edición directa necesita ajustes antes de exportar: " + "; ".join(problems) + ".",
            422,
        )
    return patches
