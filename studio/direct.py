"""Direct text editing: compose the user's literal over the original raster.

The OCR layout lives in reading coordinates of the visible crop, so every step here
converts once to unrotated page points and never mixes display and reading spaces.
"""

import base64
import io
import json
import math
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf
from PIL import Image, ImageChops, ImageStat

from .contracts import Addition, Adjustment, Change, Insert, Keep, PageDraft
from .fonts import WINDOWS, embed_face, family_key, resolve_font, windows_face
from .ocr import OcrError
from .ocr_layout import LAYOUT_VERSION, layout_identity
from .pdf import PdfError, ocr_page_metadata, on_page, open_pdf, page_raster, upright_raster
from .scan_layers import ScanLayers, clear_scan_layers, scan_stencils, stencil_scale

WORKER_TIMEOUT = 90
EXPORT_PIXELS = 12_000_000
PREVIEW_PIXELS = 1600 * 2200
MAX_SCALE = 4.5
MAX_PAGES = 40

__all__ = [
    "Addition",
    "Adjustment",
    "Change",
    "Insert",
    "Keep",
    "PageDraft",
    "Patch",
    "apply_page",
    "build_patch",
    "gaps",
    "literal_text",
    "verify_page",
]


def gaps(text, change):
    offsets = {0: 0}
    units = 0
    for i, c in enumerate(text, 1):
        units += 2 if ord(c) > 65535 else 1
        offsets[units] = i
    result = []
    cursor = 0
    literal = ""
    for piece in change.pieces:
        if isinstance(piece, Insert):
            literal += piece.text
            continue
        if not (
            cursor <= piece.start < piece.end and piece.start in offsets and piece.end in offsets
        ):
            raise OcrError("Intervalo UTF-16 inválido.", 422)
        if literal or cursor < piece.start:
            result.append((offsets[cursor], offsets[piece.start], literal))
        cursor = piece.end
        literal = ""
    if literal or cursor < units:
        result.append((offsets[cursor], len(text), literal))
    return result


def literal_text(text, change) -> str:
    """The rendered text of one line: retained slices plus the user's literals."""
    kept = []
    cursor = 0
    for start, end, literal in gaps(text, change):
        kept.append(text[cursor:start])
        kept.append(literal)
        cursor = end
    kept.append(text[cursor:])
    return "".join(kept)


def load_layout(ocr, path, sha256, number, draft):
    cached = ocr.cached(path, sha256, number, draft.language)
    layout = (cached or {}).get("layout")
    if (
        not layout
        or layout.get("version") != LAYOUT_VERSION
        or layout["id"] != draft.source
        or layout_identity(
            cached["regions"], layout["rotation"], layout["lines"], layout["regions"]
        )
        != draft.source
    ):
        raise OcrError("La geometría OCR cambió. Recupera el reconocimiento del borrador.", 409)
    return cached, layout


def reading_rect(crop, rect):
    """Normalized reading coordinates to unrotated page points."""
    x0, y0, x1, y1 = rect
    return pymupdf.Rect(
        crop.x0 + x0 * crop.width,
        crop.y0 + y0 * crop.height,
        crop.x0 + x1 * crop.width,
        crop.y0 + y1 * crop.height,
    )


def group_members(regions):
    members = {}
    for region in regions:
        for group in region["paragraphs"]:
            for position, index in enumerate(group):
                members[index] = (group, position)
    return members


def job_specs(layout, draft):
    """Free space for every edited line plus the lines that supply a sample style."""
    lines = layout["lines"]
    members = group_members(layout["regions"])
    editable = sorted(draft.lines)
    for index in editable:
        if not 0 <= index < len(lines):
            raise OcrError("Línea OCR desconocida.", 422)
    jobs = {}
    for index in editable:
        group, position = members.get(index, ([index], 0))
        rect = lines[index]["rect"]
        height = rect[3] - rect[1]
        right = max(lines[i]["rect"][2] for i in group)
        below = [
            lines[i]["rect"][1]
            for i in range(len(lines))
            if i not in group
            and lines[i]["rect"][1] >= rect[3] - 0.002
            and lines[i]["rect"][0] < rect[2]
            and lines[i]["rect"][2] > rect[0]
        ]
        steps = sorted(
            lines[group[i + 1]]["rect"][1] - lines[group[i]]["rect"][1]
            for i in range(len(group) - 1)
            if lines[group[i + 1]]["rect"][1] > lines[group[i]]["rect"][1]
        )
        consume = []
        if draft.lines[index].joinNext and position + 1 < len(group):
            following = group[position + 1]
            if following not in draft.lines:
                consume.append(following)
        jobs[index] = {
            "index": index,
            "consume": consume,
            "width": min(0.995, right),
            "bottom": min(0.995, below[0]) if below else 0.995,
            "step": steps[len(steps) // 2] if steps else height * 1.18,
            "joinNext": draft.lines[index].joinNext,
        }
    samples = {index for job in jobs.values() for index in job["consume"]} | {
        options.sample
        for change in draft.lines.values()
        for options in change.adjustments.values()
        if options.sample is not None
    }
    for index in sorted(samples):
        if not 0 <= index < len(lines):
            raise OcrError("Muestra desconocida.", 422)
        if index not in jobs:
            jobs[index] = style_job(index, lines)
    return jobs


def style_job(index, lines):
    rect = lines[index]["rect"]
    return {
        "index": index,
        "consume": [],
        "width": rect[2],
        "bottom": rect[3],
        "step": (rect[3] - rect[1]) * 1.18,
        "joinNext": False,
        "sample": True,
    }


def nearest_line(layout, point):
    """The closest OCR line, preferring one that ends above the free-space point."""
    x, y = point
    best, distance = None, 4.0
    for index, line in enumerate(layout["lines"]):
        rect = line["rect"]
        dx = 0 if rect[0] - 0.02 <= x <= rect[2] + 0.02 else min(abs(x - rect[0]), abs(x - rect[2]))
        if rect[3] <= y:
            dy = y - rect[3]
        elif rect[1] >= y:
            dy = rect[1] - y
        else:
            dy = 0
        score = dy + dx * 0.5
        if score < distance:
            best, distance = index, score
    return best


def faces_inventory(*, paragraphs=False):
    families = list(WINDOWS.values())
    if paragraphs:
        # Paragraph pixels use Pillow; this face need not be embedded in the PDF.
        families.append(("Arial Narrow", ("arialn", "arialnb", "arialni", "arialnbi")))
    return [
        [name, index, str(face)]
        for name, stems in families
        for index, stem in enumerate(stems)
        if (face := windows_face(stem))
    ]


def area_specs(draft, layout, protected, jobs, regions, load_background):
    lines = layout["lines"]
    used = []
    ids = set()
    areas = []
    for edit in draft.areas:
        rect = pymupdf.Rect(edit.rect)
        if edit.id in ids or any(rect.intersects(other) for other in used):
            raise OcrError("Las zonas editadas deben ser independientes.", 422)
        ids.add(edit.id)
        used.append(rect)
        if any(rect.intersects(pymupdf.Rect(other)) for other in protected):
            raise OcrError(
                "La zona toca una regla o un elemento protegido. Ajusta sus bordes.", 422
            )
        covered = [i for i, line in enumerate(lines) if rect.intersects(pymupdf.Rect(line["rect"]))]
        if edit.action == "add" and covered:
            raise OcrError("El párrafo añadido se superpone a texto. Ajusta la zona.", 422)
        if any(
            not rect.contains(pymupdf.Rect(lines[i]["rect"])) or i in draft.lines for i in covered
        ):
            raise OcrError("La zona corta una línea o toca otra edición. Ajusta sus bordes.", 422)
        refs = sorted(covered, key=lambda i: lines[i]["rect"][1])
        sample = edit.sample
        if sample is None:
            sample = refs[-1] if refs else nearest_line(layout, edit.rect[:2])
        if sample is not None and not 0 <= sample < len(lines):
            raise OcrError("Muestra desconocida.", 422)
        for index in {*refs, sample} - {None}:
            jobs.setdefault(
                index,
                style_job(index, lines)
                | {
                    "text": regions[index]["text"],
                    "rect": lines[index]["rect"],
                    "words": lines[index]["words"],
                    "gaps": [],
                },
            )
        area = edit.model_dump() | {"references": refs, "sample": sample}
        if edit.background:
            if load_background is None:
                raise OcrError("La reconstrucción IA ya no está disponible.", 409)
            area["background"] = load_background(edit)
        areas.append(area)
    return areas


def worker(ocr, payload):
    try:
        process = subprocess.run(
            [str(ocr.python), "-I", str(Path(__file__).with_name("localized_worker.py"))],
            input=json.dumps(payload).encode(),
            capture_output=True,
            timeout=WORKER_TIMEOUT,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return json.loads(process.stdout)
    except subprocess.TimeoutExpired as exc:
        raise OcrError("La reconstrucción local agotó el tiempo de espera.", 504) from exc
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise OcrError("No se pudo reconstruir el fondo con OpenCV local.") from exc


@dataclass
class Patch:
    number: int
    route: str
    rotation: int
    crop: pymupdf.Rect
    scale: float
    size: tuple[int, int]
    patch: bytes
    composite: bytes
    display: bytes
    image_digest: bytes | None
    rows: dict
    jobs: dict
    layout: dict
    regions: list
    removed: list
    losses: list[str] = field(default_factory=list)
    issues: list[dict] = field(default_factory=list)
    additions: list[dict] = field(default_factory=list)
    addition_lines: list[tuple[pymupdf.Rect, str]] = field(default_factory=list)
    areas: list[dict] = field(default_factory=list)
    area_rows: dict = field(default_factory=dict)
    scan_layers: ScanLayers | None = None

    @property
    def edited(self):
        return [
            index
            for index in sorted(self.jobs)
            if not self.jobs[index].get("sample") or self.rows.get(str(index), {}).get("removed")
        ]

    def summary(self):
        return {
            "route": self.route,
            "losses": self.losses,
            "issues": self.issues,
            "lines": len(self.edited) + sum(area["action"] == "replace" for area in self.areas),
            "additions": len(self.additions) + sum(area["action"] == "add" for area in self.areas),
        }


def covering_image(page, images):
    """The single, unrotated, cover-sized image behind the visible crop, if any."""
    crop = page.rect
    if page.rotation:
        return None
    best = None
    for image in images:
        rect = pymupdf.Rect(image["bbox"])
        if not rect.contains(crop) or rect.height <= 0:
            continue
        placed = page.get_image_rects(image["xref"], transform=True)
        if len(placed) != 1:
            continue
        bounds, matrix = placed[0]
        if abs(matrix.b) > 1e-6 or abs(matrix.c) > 1e-6 or matrix.a <= 0 or matrix.d <= 0:
            continue
        # A stretched placement would not map the scan onto the page proportionally.
        ratio = (image["width"] / image["height"]) / (bounds.width / bounds.height)
        if abs(ratio - 1) > 0.02:
            continue
        if not bounds.contains(crop):
            continue
        if best is None or image["width"] * image["height"] > best["width"] * best["height"]:
            best = image
    return best


def choose_route(page, draft, layout, edits, images):
    if draft.method != "auto":
        return draft.method
    image = covering_image(page, images)
    if image and len(images) == 1:
        bounds = pymupdf.Rect(image["bbox"])
        crop = page.rect
        if all(
            bounds.contains(reading_rect(crop, layout["lines"][index]["rect"])) for index in edits
        ):
            return "localized"
    if any(
        pymupdf.Rect(item["bbox"]).intersects(page.rect * page.derotation_matrix) for item in images
    ):
        return "page"
    return "text"


ROUTE_LOSSES = {
    "stencil": [],
    "page": [
        "Esta ruta aplana la página: las imágenes superpuestas y el dibujo vectorial pasan a "
        "formar parte de un único fondo y la capa de texto se recompone desde el OCR. "
        "Los enlaces, las anotaciones y los campos se conservan."
    ],
    "text": [
        "La página no tiene imagen de fondo: el texto sustituido se compone como texto PDF "
        "y no se reconstruyen los píxeles de un escaneo."
    ],
    "localized": [],
}


def target_scale(page, images, limit_pixels):
    crop = page.rect * page.derotation_matrix
    scale = 2.0
    for image in images:
        rect = pymupdf.Rect(image["bbox"])
        if rect.width > 0 and rect.contains(crop):
            scale = max(scale, image["width"] / rect.width)
    area = max(1.0, crop.width * crop.height)
    return min(MAX_SCALE, scale, (limit_pixels / area) ** 0.5)


def pixmap_image(pix):
    if pix.n == 3:
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    converted = pymupdf.Pixmap(pymupdf.csRGB, pix)
    return Image.frombytes("RGB", (converted.width, converted.height), converted.samples)


def image_raster(pdf, page, image):
    """Native pixels of a covering scan, cropped to the visible area."""
    crop = page.rect
    bounds = pymupdf.Rect(image["bbox"])
    pix = pymupdf.Pixmap(pdf, image["xref"])
    if pix.alpha:
        pix = pymupdf.Pixmap(pix, 0)
    pil = pixmap_image(pix)
    scale = pix.width / bounds.width
    box = (
        max(0, round((crop.x0 - bounds.x0) * scale)),
        max(0, round((crop.y0 - bounds.y0) * scale)),
        min(pil.width, round((crop.x1 - bounds.x0) * scale)),
        min(pil.height, round((crop.y1 - bounds.y0) * scale)),
    )
    region = pil.crop(box)
    if region.width * region.height > EXPORT_PIXELS:
        factor = (EXPORT_PIXELS / (region.width * region.height)) ** 0.5
        region = region.resize(
            (max(1, int(region.width * factor)), max(1, int(region.height * factor))),
            Image.LANCZOS,
        )
        scale *= factor
    return region, scale, pix, bounds


def raster_png(image: Image.Image):
    stream = io.BytesIO()
    image.save(stream, "PNG")
    return stream.getvalue()


def build_patch(
    ocr, source, sha256, number, draft, *, preview=False, limit=EXPORT_PIXELS, area_background=None
):
    """Render the original, compose the literal and return everything the copy needs."""
    cached, layout = load_layout(ocr, source, sha256, number, draft)
    for index in draft.lines:
        if not 0 <= index < len(layout["lines"]):
            raise OcrError("Línea OCR desconocida.", 422)
    pix = bounds = None
    image = None
    render_scale = None
    with open_pdf(source) as pdf:
        page = on_page(pdf, number)
        rotation = page.rotation
        if rotation != layout["rotation"]:
            raise OcrError("El giro del documento cambió.", 409)
        crop = page.rect * page.derotation_matrix
        images = page.get_image_info(xrefs=True)
        scan_layers = (
            scan_stencils(page, images)
            if draft.areas and not draft.lines and not draft.additions
            else None
        )
        route = choose_route(page, draft, layout, sorted(draft.lines), images)
        if scan_layers and draft.method in {"auto", "localized"}:
            route = "stencil"
        if draft.areas and route == "text":
            raise OcrError(
                "Las zonas de párrafo requieren un escaneo. "
                "Para PDF nativo usa la selección de texto.",
                422,
            )
        if route == "localized":
            image = covering_image(page, images)
            if image is None or len(images) != 1:
                raise OcrError("La imagen de fondo no permite una edición localizada.", 409)
        protected = ocr_page_metadata(page)
        # Paragraph fit depends on actual raster pixels and font metrics.
        if preview and not draft.areas:
            raster = page_raster(page, 1600, 2200, -rotation)
            raster_image = Image.open(io.BytesIO(raster.png)).convert("RGB")
        elif image is not None:
            raster_image, _, pix, bounds = image_raster(pdf, page, image)
        else:
            render_scale = target_scale(page, images, limit)
            if scan_layers:
                render_scale = min(
                    stencil_scale(scan_layers.masks), MAX_SCALE, (limit / crop.get_area()) ** 0.5
                )
            raster_image = Image.open(
                io.BytesIO(upright_raster(page, render_scale, annots=False).png)
            ).convert("RGB")
    scale = render_scale or raster_image.width / crop.width
    jobs = job_specs(layout, draft)
    for index, job in jobs.items():
        job["text"] = cached["regions"][index]["text"]
        job["rect"] = layout["lines"][index]["rect"]
        job["words"] = layout["lines"][index]["words"]
        job["gaps"] = []
        if index in draft.lines:
            change = draft.lines[index]
            job["gaps"] = [
                [start, end, literal, f"{start}-{end}", options.model_dump(exclude_none=True)]
                for start, end, literal in gaps(job["text"], change)
                for options in (change.adjustments.get(f"{start}-{end}", Adjustment()),)
            ]
    additions = []
    for addition in draft.additions:
        sample = nearest_line(layout, addition.point)
        if sample is not None:
            if sample not in jobs:
                jobs[sample] = style_job(sample, layout["lines"]) | {
                    "text": cached["regions"][sample]["text"],
                    "rect": layout["lines"][sample]["rect"],
                    "words": layout["lines"][sample]["words"],
                    "gaps": [],
                    "sample": True,
                }
        else:
            jobs.setdefault(
                -1,
                {
                    "index": -1,
                    "consume": [],
                    "width": 0.9,
                    "bottom": 0.9,
                    "step": 0.02,
                    "joinNext": False,
                    "text": "",
                    "rect": [0, 0, 0.001, 0.001],
                    "words": [],
                    "gaps": [],
                    "sample": True,
                },
            )
        additions.append(
            {
                "id": addition.id,
                "point": list(addition.point),
                "text": addition.text,
                "sample": sample if sample is not None else -1,
            }
        )
    protected += [rule for table in layout["tables"] for rule in table["rules"]]
    areas = area_specs(
        draft,
        layout,
        protected,
        jobs,
        cached["regions"],
        (lambda edit: area_background(source, sha256, number, draft.source, edit))
        if area_background is not None
        else None,
    )
    payload = {
        "faces": faces_inventory(paragraphs=bool(areas)),
        "scale": scale,
        "png": base64.b64encode(raster_png(raster_image)).decode(),
        "jobs": [jobs[index] for index in sorted(jobs)],
        "lines": [line["rect"] for line in layout["lines"]],
        "protected": protected,
        "compose": not preview,
        "areas": areas,
    }
    result = worker(ocr, payload)
    patch_png = base64.b64decode(result["png"])
    issues = []
    for index in draft.lines:
        row = result["rows"].get(str(index), {})
        if row.get("overflow"):
            issues.append({"line": index + 1, "kind": "overflow"})
        if row.get("missingFont"):
            issues.append({"line": index + 1, "kind": "font"})
    area_rows = result.get("areas", {})
    for area in areas:
        row = area_rows[area["id"]]
        for key, issue in (
            ("overflow", "overflow"),
            ("missingFont", "font"),
            ("occupied", "occupied"),
        ):
            if row.get(key):
                issues.append({"area": area["id"], "kind": issue})
    removed = []
    for index, job in jobs.items():
        change = draft.lines.get(index)
        if change is None:
            continue
        for start, end, literal in gaps(job["text"], change):
            kept = job["text"][start:end]
            if kept.strip() and literal != kept:
                removed.append((index, kept))
    composed = composite_image(raster_png(raster_image), patch_png)
    return Patch(
        number=number,
        route=route,
        rotation=rotation,
        crop=crop,
        scale=scale,
        size=raster_image.size,
        patch=patch_png,
        composite=raster_png(composed),
        display=raster_png(display_image(composed, rotation)),
        image_digest=image.get("digest") if image is not None else None,
        rows=result["rows"],
        jobs=jobs,
        layout=layout,
        regions=cached["regions"],
        removed=removed,
        losses=ROUTE_LOSSES[route] if draft.lines or draft.areas else [],
        issues=issues,
        additions=additions,
        areas=[
            {key: value for key, value in area.items() if key != "background"} for area in areas
        ],
        area_rows=area_rows,
        scan_layers=scan_layers,
    )


def display_image(image: Image.Image, rotation: int):
    """The page rotation turns the reading raster into what the viewer shows."""
    return image.rotate(-rotation, expand=True) if rotation else image


def composite_image(raster_png, patch_png):
    original = Image.open(io.BytesIO(raster_png)).convert("RGB")
    layer = Image.open(io.BytesIO(patch_png)).convert("RGBA")
    if layer.size != original.size:
        layer = layer.resize(original.size, Image.LANCZOS)
    merged = original.copy()
    merged.paste(layer.convert("RGB"), (0, 0), layer.getchannel("A"))
    return merged


def hidden_face(page, text, state):
    try:
        # PyMuPDF replaces code points above U+00FF in built-in Helvetica.
        text.encode("latin-1")
        return "helv"
    except UnicodeEncodeError:
        pass
    if "face" not in state:
        name, file, font = resolve_font("win-arial", False, False)
        state["face"] = (
            name if file is None else embed_face(page, name, file, font, state["occupied"])
        )
        state["glyphs"] = font
    return state["face"]


def insert_hidden(page, crop, rect, text, size, state):
    text = " ".join(text.split())
    if not text:
        return
    face = hidden_face(page, text, state)
    font = state["helv"] if face == "helv" else state["glyphs"]
    insert_line(page, reading_rect(crop, rect), text, size, face, font, (0, 0, 0), render_mode=3)


def insert_line(page, box, text, size, face, font, color, *, render_mode=0):
    size = min(max(1.0, size), 96.0, box.height / (font.ascender - font.descender))
    origin = pymupdf.Point(box.x0, box.y0 + size * font.ascender)
    width = font.text_length(text, fontsize=size)
    fit = min(1.0, box.width / width) if width else 1.0
    page.insert_text(
        origin,
        text,
        fontsize=size,
        fontname=face,
        color=color,
        render_mode=render_mode,
        morph=(origin, pymupdf.Matrix(fit, 1)),
    )


def restore_links(page, links):
    current = {(tuple(item["from"]), item.get("uri")) for item in page.get_links()}
    for link in links:
        key = (tuple(link["from"]), link.get("uri"))
        if key in current:
            continue
        try:
            page.insert_link({k: v for k, v in link.items() if k != "xref"})
        except (TypeError, ValueError) as exc:
            raise PdfError("No se pudo conservar un enlace de la página editada.") from exc


def style_font(page, style, state):
    key = family_key(style.get("family") or "Arial")
    variant = int(style.get("variant") or 0)
    try:
        name, file, font = resolve_font(key, bool(variant & 1), bool(variant & 2))
    except PdfError:
        name, file, font = resolve_font("sans", bool(variant & 1), bool(variant & 2))
    if file is None:
        return name, font
    if name not in state["embedded"]:
        state["embedded"][name] = embed_face(page, name, file, font, state["occupied"])
    return state["embedded"][name], font


def insert_visible(page, crop, visual, state):
    text = visual["text"]
    if not text.strip():
        return
    style = visual.get("style") or {}
    face, font = style_font(page, style, state)
    kept = "".join(char for char in text if font.has_glyph(ord(char)))
    if not kept.strip():
        return
    box = reading_rect(crop, visual["rect"])
    size = float(visual["size"])
    color = pymupdf.sRGB_to_pdf(int(str(style.get("color") or "#222222")[1:], 16))
    insert_line(page, box, kept, size, face, font, color)


def insert_addition(page, patch: Patch, addition, state):
    text = addition["text"].replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return
    crop = patch.crop
    style = {"family": "Arial", "variant": 0, "size": 11, "color": "#222222"}
    sample = str(addition.get("sample"))
    if sample in patch.rows and patch.rows[sample].get("style"):
        style = dict(patch.rows[sample]["style"])
    face, font = style_font(page, style, state)
    size = min(48.0, max(4.0, float(style.get("size") or 11)))
    color = pymupdf.sRGB_to_pdf(int(str(style.get("color") or "#222222")[1:], 16))
    left = crop.x0 + addition["point"][0] * crop.width
    limit = crop.x1 - 12
    baseline = crop.y0 + addition["point"][1] * crop.height + size
    for paragraph in text.split("\n"):
        line = ""
        lines = []
        for word in paragraph.split(" "):
            candidate = f"{line} {word}".strip()
            if line and font.text_length(candidate, fontsize=size) > limit - left:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
        for line in lines:
            if line:
                box = pymupdf.Rect(
                    left,
                    baseline - size * font.ascender,
                    left + font.text_length(line, fontsize=size),
                    baseline - size * font.descender,
                )
                if box.x1 > limit or box.y1 > crop.y1:
                    raise OcrError(
                        f"El texto añadido no cabe en el espacio de la página {patch.number}.",
                        422,
                    )
                page.insert_text((left, baseline), line, fontsize=size, fontname=face, color=color)
                patch.addition_lines.append((box, line))
            baseline += size * 1.2


def replace_page_background(page, patch: Patch):
    """Replace this page's content and resource bindings, retaining its annotation objects."""
    document = page.parent
    document.xref_set_key(page.xref, "Contents", "null")
    document.xref_set_key(page.xref, "Resources", "<<>>")
    with pymupdf.open() as background:
        image_page = background.new_page(width=page.rect.width, height=page.rect.height)
        image_page.insert_image(image_page.rect, stream=patch.composite)
        page.show_pdf_page(page.rect, background, keep_proportion=False)


def apply_page(page, patch: Patch):
    """Write one page's direct edit into the open output document."""
    crop = patch.crop
    edited = patch.edited
    has_edits = bool(edited or patch.areas)
    if has_edits or patch.additions:
        page.parent.xref_set_key(page.xref, "Thumb", "null")
    links = [dict(item) for item in page.get_links()] if has_edits else []
    # Insert in crop-relative reading coordinates; the PDF rotation applies to all content.
    if patch.rotation:
        page.set_rotation(0)
    try:
        if has_edits:
            if patch.route == "page":
                replace_page_background(page, patch)
            elif patch.route == "stencil":
                replace_stencil_regions(page, patch)
            else:
                localized = patch.route == "localized"
                rects = [patch.layout["lines"][index]["rect"] for index in edited]
                rects.extend(area["rect"] for area in patch.areas)
                for rect in rects:
                    page.add_redact_annot(reading_rect(crop, rect), fill=False)
                page.apply_redactions(
                    images=(
                        pymupdf.PDF_REDACT_IMAGE_REMOVE
                        if localized
                        else pymupdf.PDF_REDACT_IMAGE_NONE
                    ),
                    graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                    text=pymupdf.PDF_REDACT_TEXT_REMOVE,
                )
                if localized:
                    page.insert_image(page.rect, stream=patch.composite)
        apply_text(page, patch)
    finally:
        if patch.rotation:
            page.set_rotation(patch.rotation)
    if has_edits and patch.route != "page":
        restore_links(page, links)


def replace_stencil_regions(page, patch):
    if patch.scan_layers is None:
        raise PdfError("La copia no tiene las máscaras del escaneo original.")
    rectangles = [reading_rect(patch.crop, area["rect"]) for area in patch.areas]
    try:
        clear_scan_layers(
            page.parent,
            patch.scan_layers,
            [
                rect
                for rect, area in zip(rectangles, patch.areas, strict=True)
                if area["action"] == "replace"
            ],
        )
    except ValueError as exc:
        raise PdfError("No se pudieron limpiar las muestras originales de la zona.") from exc
    composed = Image.open(io.BytesIO(patch.composite))
    width, height = composed.size
    for rect, area in zip(rectangles, patch.areas, strict=True):
        x0, y0, x1, y1 = area["rect"]
        pixels = (
            math.ceil(x0 * width),
            math.ceil(y0 * height),
            math.floor(x1 * width),
            math.floor(y1 * height),
        )
        # MuPDF rounds image bounds outwards. Keep the edges just inside their
        # pixels so PDF matrix rounding cannot add a row or column on reopening.
        inset = 0.02
        bounds = pymupdf.Rect(pixels) + (inset, inset, -inset, -inset)
        tile_rect = pymupdf.Rect(*(edge / patch.scale for edge in bounds))
        tile = raster_png(composed.crop(pixels))
        page.insert_image(tile_rect, stream=tile, keep_proportion=False)
        if area["action"] == "replace":
            page.add_redact_annot(rect, fill=False)
    if any(area["action"] == "replace" for area in patch.areas):
        page.apply_redactions(
            images=pymupdf.PDF_REDACT_IMAGE_NONE,
            graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
            text=pymupdf.PDF_REDACT_TEXT_REMOVE,
        )


def apply_text(page, patch: Patch):
    crop = patch.crop
    state = {
        "occupied": {record[4] for record in page.get_fonts()},
        "embedded": {},
        "helv": pymupdf.Font("helv"),
    }
    edited = patch.edited
    for index in edited:
        row = patch.rows[str(index)]
        for visual in row["visual"]:
            if patch.route == "text":
                insert_visible(page, crop, visual, state)
            else:
                insert_hidden(page, crop, visual["rect"], visual["text"], visual["size"], state)
    covered = {index for area in patch.areas for index in area["references"]}
    if patch.route == "page" and (edited or patch.areas):
        for index, region in enumerate(patch.regions):
            if index in edited or index in covered:
                continue
            rect = patch.layout["lines"][index]["rect"]
            size = min(48.0, max(4.0, (rect[3] - rect[1]) * crop.height * 0.8))
            insert_hidden(page, crop, rect, region["text"], size, state)
    for addition in patch.additions:
        insert_addition(page, patch, addition, state)
    for area in patch.areas:
        for visual in patch.area_rows[area["id"]]["visual"]:
            insert_hidden(page, crop, visual["rect"], visual["text"], visual["size"], state)


def delta(before: Image.Image, after: Image.Image):
    difference = ImageChops.difference(before.convert("RGB"), after.convert("RGB")).convert("L")
    stat = ImageStat.Stat(difference)
    over = difference.point([0] * 33 + [255] * 223).histogram()[255]
    return {
        "mean": round(stat.mean[0], 3),
        "max": stat.extrema[0][1],
        "over": round(over / max(1, before.width * before.height) * 100, 3),
    }


def outside_text(page, rects):
    """Characters, with their origin, whose boxes touch no edited rectangle.

    Compare characters rather than blocks: MuPDF regroups lines into blocks once
    an edited row leaves a paragraph, so the rows around it would appear or vanish
    as whole blocks although the copy kept them. Whitespace is skipped because
    extraction synthesises it from gaps.
    """
    kept = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", ()):
            for span in line["spans"]:
                for char in span["chars"]:
                    if char["c"].isspace():
                        continue
                    box = pymupdf.Rect(char["bbox"])
                    if any(box.intersects(rect) for rect in rects):
                        continue
                    kept.append((char["c"], *char["origin"]))
    return kept


def same_outside_text(before, after, tolerance=0.25):
    """Whether both pages keep the same characters at the same origins.

    Rewriting content streams may round text matrices, so origins match within
    a quarter point.
    """
    if len(before) != len(after):
        return False
    pending = {}
    for char, x, y in after:
        pending.setdefault((char, round(x), round(y)), []).append((x, y))
    for char, x, y in before:
        match = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                found = pending.get((char, round(x) + dx, round(y) + dy), [])
                for index, (other_x, other_y) in enumerate(found):
                    if abs(other_x - x) <= tolerance and abs(other_y - y) <= tolerance:
                        match = found, index
                        break
                if match:
                    break
            if match:
                break
        if match is None:
            return False
        found, index = match
        found.pop(index)
    return True


def has_only_composed_image(page, composite):
    # Resource enumeration includes nested Forms and images that are extractable but not painted.
    resources = {(image[0], image[1]) for image in page.get_images(full=True)}
    if len(resources) != 1:
        return False
    xref, soft_mask = resources.pop()
    if soft_mask:
        return False
    image = pymupdf.Pixmap(page.parent, xref)
    if any(item["digest"] != image.digest for item in page.get_image_info(hashes=True)):
        return False
    with Image.open(io.BytesIO(composite)) as composed:
        return (image.width, image.height) == composed.size and image.samples == composed.tobytes()


def display_raster(page, patch: Patch):
    """Render the visible page at the exact scale of the inserted image."""
    scale = patch.scale
    if patch.route == "localized":
        width, height = patch.size
        scale = width / page.rect.width
        if abs(scale * page.rect.height - height) > 1:
            scale = height / page.rect.height
    return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False, annots=False).tobytes(
        "png"
    )


def raster_box(page, box, actual):
    pixels = (
        (box + (-0.25, -0.25, 0.25, 0.25))
        * page.rotation_matrix
        * pymupdf.Matrix(actual.width / page.rect.width, actual.height / page.rect.height)
    )
    return tuple(pixels.irect)


def verify_additions(page, patch, background, actual):
    """Verify where the visible additions landed before comparing the rest of the raster."""
    for box, text in patch.addition_lines:
        clip = box + (-0.25, -0.25, 0.25, 0.25)
        area = raster_box(page, box, actual)
        visible = actual.crop(area)
        extracted = " ".join(page.get_text(clip=clip).split())
        if (
            " ".join(text.split()) not in extracted
            or not ImageChops.difference(background.crop(area), visible).getbbox()
        ):
            raise PdfError(f"No se pudo verificar el texto añadido de la página {patch.number}.")
        background.paste(visible, area)


def verify_stencil_outside(before, after, patch, actual):
    regions = [reading_rect(patch.crop, area["rect"]) for area in patch.areas]
    original = Image.open(io.BytesIO(display_raster(before, patch))).convert("RGB")
    renders = [(original, actual)]
    for scale in (1, 2):
        matrix = pymupdf.Matrix(scale, scale)
        layers = [
            pixmap_image(page.get_pixmap(matrix=matrix, alpha=False, annots=False))
            for page in (before, after)
        ]
        renders.append(layers)
    for original, copy in renders:
        for box in regions:
            region = raster_box(after, box, copy)
            original.paste(copy.crop(region), region)
        if ImageChops.difference(original, copy).getbbox():
            raise PdfError(f"Cambiaron píxeles fuera de las zonas de la página {patch.number}.")


def verify_page(before, after, patch: Patch):
    """Checks applied to the reopened copy: geometry, text layer, resources, render."""
    if (before.rect, before.cropbox, before.rotation) != (
        after.rect,
        after.cropbox,
        after.rotation,
    ):
        raise PdfError(f"La copia cambió la geometría de la página {patch.number}.")
    rects = [
        reading_rect(patch.crop, patch.layout["lines"][index]["rect"]) for index in patch.edited
    ]
    visual_rects = []
    for index, rect in zip(patch.edited, rects, strict=True):
        visuals = patch.rows[str(index)]["visual"]
        expected = " ".join(" ".join(visual["text"] for visual in visuals).split())
        for visual in visuals:
            box = reading_rect(patch.crop, visual["rect"])
            visual_rects.append(box)
            # Account for decimal rounding in the PDF text matrices.
            found = after.get_text("text", clip=box + (-0.25, -0.25, 0.25, 0.25))
            if " ".join(visual["text"].split()) not in " ".join(found.split()):
                raise PdfError(
                    f"El texto buscable de la página {patch.number} no coincide con la edición."
                )
        previous = " ".join(after.get_text("text", clip=rect).split())
        for line, removed in patch.removed:
            word = " ".join(removed.split())
            if line == index and word and word in previous and word not in expected:
                raise PdfError(
                    f"El texto sustituido sigue presente en la zona editada de la página "
                    f"{patch.number}."
                )
    for area in patch.areas:
        rows = patch.area_rows[area["id"]]["visual"]
        box = reading_rect(patch.crop, area["rect"])
        found = after.get_text("text", clip=box)
        if " ".join(found.split()) != " ".join(area["text"].split()):
            raise PdfError(
                f"La zona editada de la página {patch.number} no contiene el literal esperado."
            )
        if any(not box.contains(reading_rect(patch.crop, row["rect"])) for row in rows):
            raise PdfError(f"El párrafo rebasa la zona autorizada de la página {patch.number}.")
    if (
        patch.route in {"localized", "page"}
        and (patch.edited or patch.areas)
        and not has_only_composed_image(after, patch.composite)
    ):
        raise PdfError(
            "La copia no sustituyó por completo la imagen de la zona editada "
            f"en la página {patch.number}."
        )
    if patch.route in {"stencil", "localized", "text"}:
        excluded = (
            rects
            + visual_rects
            + [reading_rect(patch.crop, area["rect"]) for area in patch.areas]
            + [
                reading_rect(patch.crop, [0, addition["point"][1] - 0.02, 1, 1])
                for addition in patch.additions
            ]
        )
        if not same_outside_text(outside_text(before, excluded), outside_text(after, excluded)):
            raise PdfError(
                f"La copia alteró el texto ajeno a la intervención en la página {patch.number}."
            )
    actual = Image.open(io.BytesIO(display_raster(after, patch))).convert("RGB")
    background = display_raster(before, patch) if patch.route == "text" else patch.display
    expected = Image.open(io.BytesIO(background)).convert("RGB")
    if actual.size != expected.size:
        raise PdfError(f"La copia cambió la resolución de la página {patch.number}.")
    verify_additions(after, patch, expected, actual)
    if patch.route == "stencil":
        verify_stencil_outside(before, after, patch, actual)
    if patch.route == "text":
        # Native replacements remain PDF text. Compare appearance outside the old and new boxes.
        for box in rects + visual_rects:
            area = raster_box(after, box, actual)
            expected.paste(actual.crop(area), area)
    result = delta(expected, actual)
    if result["mean"] > 2.0 or result["over"] > 0.4:
        raise PdfError(
            f"El resultado visual de la página {patch.number} no coincide con la composición."
        )
    return result
