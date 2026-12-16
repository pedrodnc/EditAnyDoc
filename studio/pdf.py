from contextlib import contextmanager
from pathlib import Path
from threading import Lock

import pymupdf

from .contracts import DocumentKind, PageRaster, RegionAnnotation

MAX_PAGES = 250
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
        if not text:
            return "scanned"
        spans = [
            span
            for span in page.get_texttrace()
            if any(
                0 <= char[0] <= 0x10FFFF and not chr(char[0]).isspace() for char in span["chars"]
            )
        ]
        if spans and all(span["type"] == 3 or span["opacity"] <= 0 for span in spans):
            return "ocr_layer"
        return "mixed"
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


def hidden_text(line) -> bool:
    return any(
        span["text"].strip() and (not span["alpha"] or not span["char_flags"] & 24)
        for span in line["spans"]
    )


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
                    "contains_hidden": any(hidden_text(line) for line in lines),
                    "text_lines": [
                        {
                            "rect": normalized_box(
                                page, pymupdf.Rect(line["bbox"]) * page.rotation_matrix
                            ),
                            "text": "".join(span["text"] for span in line["spans"]),
                            "contains_hidden": hidden_text(line),
                        }
                        for line in lines
                    ],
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
        return page_raster(on_page(doc, number), width, max_height)


def page_raster(page, width, max_height, angle=0):
    bounds = page.rect * pymupdf.Matrix(angle)
    if bounds.is_empty or bounds.is_infinite:
        raise PdfError("La página tiene dimensiones inválidas.")
    scale = min(width / bounds.width, max_height / bounds.height)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale).prerotate(angle), alpha=False)
    return PageRaster(pix.tobytes("png"), pix.width, pix.height)


def upright_raster(page, scale, angle=None, *, annots=True):
    """Render the visible crop in reading orientation at an exact scale."""
    angle = page.rotation if angle is None else angle
    bounds = page.rect * pymupdf.Matrix(-angle)
    if bounds.is_empty or bounds.is_infinite or not 0 < scale < 16:
        raise PdfError("La página tiene dimensiones inválidas.")
    matrix = pymupdf.Matrix(scale, scale)
    if angle:
        matrix = matrix.prerotate(-angle)
    pix = page.get_pixmap(matrix=matrix, alpha=False, annots=annots)
    return PageRaster(pix.tobytes("png"), pix.width, pix.height)


def ocr_page_metadata(page):
    width, height = (page.rect * page.derotation_matrix).br
    rectangles = [link["from"] * page.derotation_matrix for link in page.get_links()]
    rectangles.extend(item.rect for item in page.annots() or ())
    rectangles.extend(item.rect for item in page.widgets() or ())
    return [
        [
            max(0, min(1, value / extent))
            for value, extent in zip(rect, (width, height) * 2, strict=True)
        ]
        for rect in rectangles
        if not rect.is_empty
    ]


def ocr_page(path, number, *, render=True):
    with open_pdf(path) as doc:
        page = on_page(doc, number)
        raster = page_raster(page, 1600, 2200, -page.rotation) if render else None
        return raster, page.rotation, ocr_page_metadata(page)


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
