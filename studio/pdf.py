from contextlib import contextmanager
from pathlib import Path
from threading import Lock

import pymupdf

from .contracts import DocumentKind, PageRaster, RegionAnnotation

MAX_PAGES = 250
STAMP = "COPIA MODIFICADA"
PDF_LOCK = Lock()


class PdfError(ValueError):
    pass


@contextmanager
def open_pdf(path: Path):
    # PyMuPDF calls are serialized even though FastAPI serves requests in a thread pool.
    with PDF_LOCK:
        try:
            with pymupdf.open(path) as doc:
                if not doc.is_pdf or doc.needs_pass or doc.is_encrypted:
                    raise PdfError("Usa un PDF válido y sin contraseña.")
                if doc.page_count == 0 or doc.page_count > MAX_PAGES:
                    raise PdfError(f"El PDF debe contener entre 1 y {MAX_PAGES} páginas.")
                yield doc
        except (pymupdf.FileDataError, RuntimeError) as exc:
            raise PdfError("El PDF no se pudo procesar.") from exc


def on_page(doc, number: int):
    if not 1 <= number <= doc.page_count:
        raise IndexError(number)
    return doc[number - 1]


def image_coverage(page, images) -> float:
    area = page.rect.get_area()
    if not area:
        return 0
    # Merge overlapping images before counting their area.
    boxes = []
    for image in images:
        box = (pymupdf.Rect(image["bbox"]) * page.rotation_matrix) & page.rect
        if not box.is_empty:
            boxes.append(box)
        if len(boxes) > 64:
            # Approximate with the largest image for dense graphic PDFs.
            return max(box.get_area() for box in boxes) / area
    edges = sorted({x for box in boxes for x in (box.x0, box.x1)})
    covered = 0.0
    for left, right in zip(edges, edges[1:], strict=False):
        intervals = sorted((b.y0, b.y1) for b in boxes if b.x0 < right and b.x1 > left)
        previous = float("-inf")
        for top, bottom in intervals:
            covered += (right - left) * max(0, bottom - max(top, previous))
            previous = max(previous, bottom)
    return covered / area


def page_kind(page, text: bool, images) -> DocumentKind:
    if image_coverage(page, images) >= 0.60:
        return "mixed" if text else "scanned"
    return "native" if text else "unknown"


def inspect_document(path: Path) -> dict:
    with open_pdf(path) as doc:
        page_types = [
            page_kind(page, bool(page.get_text().strip()), page.get_image_info()) for page in doc
        ]
        types = set(page_types) - {"unknown"}
        kind = types.pop() if len(types) == 1 else "mixed" if types else "unknown"
        meta = {k: v for k, v in (doc.metadata or {}).items() if v}
        return {
            "kind": kind,
            "pages": doc.page_count,
            "page_types": page_types,
            "metadata": meta,
            "signature_flags": max(0, doc.get_sigflags()),
        }


def inspect_page(path: Path, number: int) -> dict:
    with open_pdf(path) as doc:
        page = on_page(doc, number)
        blocks = []
        text = page.get_text(
            "dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES, sort=True
        )
        for block in text["blocks"]:
            lines = block["lines"]
            content = "\n".join("".join(span["text"] for span in line["spans"]) for line in lines)
            if not content.strip():
                continue
            styles = sorted(
                {
                    (span["font"], round(span["size"], 2), f"#{span['color']:06x}")
                    for line in lines
                    for span in line["spans"]
                }
            )
            blocks.append(
                {
                    "bbox": block["bbox"],
                    "rect": normalized_box(
                        page, pymupdf.Rect(block["bbox"]) * page.rotation_matrix
                    ),
                    "text": content,
                    "lines": len(lines),
                    "typography": [
                        {"font": face, "size": size, "color": color} for face, size, color in styles
                    ],
                }
            )
        images = [
            {key: image[key] for key in ("bbox", "width", "height", "bpc", "cs-name")}
            for image in page.get_image_info()
        ]
        fonts = [
            {"xref": f[0], "format": f[1], "type": f[2], "name": f[3], "encoding": f[5]}
            for f in page.get_fonts()
        ]
        return {
            "page": number,
            "width": page.rect.width,
            "height": page.rect.height,
            "rotation": page.rotation,
            "kind": page_kind(page, bool(blocks), images),
            "blocks": blocks,
            "images": images,
            "fonts": fonts,
        }


def render_page(path: Path, number: int, width: int, max_height: int = 2200) -> PageRaster:
    with open_pdf(path) as doc:
        page = on_page(doc, number)
        if page.rect.is_empty or page.rect.is_infinite:
            raise PdfError("La página tiene dimensiones inválidas.")
        scale = min(width / page.rect.width, max_height / page.rect.height)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        return PageRaster(pix.tobytes("png"), pix.width, pix.height)


def display_box(page, rect):
    x0, y0, x1, y1 = rect
    return pymupdf.Rect(
        x0 * page.rect.width,
        y0 * page.rect.height,
        x1 * page.rect.width,
        y1 * page.rect.height,
    )


def normalized_box(page, box):
    bounds = page.rect
    return tuple(
        max(0, min(1, value / extent))
        for value, extent in zip(box, (bounds.width, bounds.height) * 2, strict=True)
    )


def text_in_regions(path, number, regions):
    with open_pdf(path) as document:
        page = on_page(document, number)
        # Word centers tolerate small differences between ink and typographic boxes.
        words = [
            (pymupdf.Rect(word[:4]) * page.rotation_matrix, word[4])
            for word in page.get_text("words", sort=True)
        ]
        return [
            " ".join(
                word for box, word in words if (box.tl + box.br) / 2 in display_box(page, region)
            )
            for region in regions
        ]


def add_annotation(page, instruction: RegionAnnotation):
    rect = display_box(page, instruction.rect)
    annot = page.add_rect_annot(rect * page.derotation_matrix)
    if instruction.style == "highlight":
        annot.set_colors(stroke=(0.82, 0.52, 0.02), fill=(1, 0.79, 0.18))
        annot.set_border(width=1)
        annot.update(opacity=0.28)
    else:
        annot.set_colors(stroke=(0.05, 0.44, 0.41))
        annot.set_border(width=1.6)
        annot.update()
    annot.set_info(title="Local Document Studio", content=instruction.note)
    annot.set_flags(annot.flags | pymupdf.PDF_ANNOT_IS_PRINT)
    return annot.rect * page.rotation_matrix


def stamp_page(page, *, draw=True):
    width, height = page.rect.width, page.rect.height
    font_size = min(9, width / 10, height / 5)
    text_width = pymupdf.get_text_length(STAMP, fontsize=font_size)
    margin = min(8, width / 20, height / 20)
    left = width - text_width - margin * 2
    box = pymupdf.Rect(left, margin, width - margin, margin + 1.65 * font_size)
    if not draw:
        return box
    page.draw_rect(
        box * page.derotation_matrix,
        color=None,
        fill=(1, 1, 1),
        fill_opacity=0.88,
    )
    position = pymupdf.Point(left + margin / 2, margin + 1.16 * font_size)
    page.insert_text(
        position * page.derotation_matrix,
        STAMP,
        fontsize=font_size,
        rotate=page.rotation,
        color=(0.11, 0.27, 0.29),
    )
