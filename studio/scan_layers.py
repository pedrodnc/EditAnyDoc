"""Preserve unedited stencil layers in supported compound scans."""

import math
import re
from dataclasses import dataclass

import pymupdf
from PIL import Image, ImageStat


@dataclass(frozen=True)
class ScanLayers:
    background: dict | None
    masks: list[dict]


def scan_stencils(page, images):
    """Recognize axis-aligned compound scans over an opaque, cover-sized image."""
    if page.rotation or len(images) < 2:
        return None
    doc = page.parent
    masks = []
    backgrounds = []
    for image in images:
        xref = image["xref"]
        a, b, c, d, _, _ = image["transform"]
        if not xref or a <= 0 or d <= 0 or abs(b) + abs(c) > 1e-6:
            return None
        if doc.xref_get_key(xref, "ImageMask") == ("bool", "true"):
            masks.append(image)
        else:
            backgrounds.append(image)
    if len(backgrounds) != 1 or not pymupdf.Rect(backgrounds[0]["bbox"]).contains(page.rect):
        return None
    background = backgrounds[0]
    xref = background["xref"]
    if (
        background["bpc"] != 8
        or background["colorspace"] not in (1, 3)
        or doc.xref_get_key(xref, "Decode")[0] != "null"
        or doc.xref_get_key(xref, "SMask")[0] != "null"
        or doc.xref_get_key(xref, "Mask")[0] != "null"
    ):
        return None
    filters = doc.xref_get_key(xref, "Filter")[1]
    if "DCTDecode" in filters or "JPXDecode" in filters:
        # These codecs downsample in the decoder. Rewriting the whole stream as raw
        # samples changes its appearance at some zoom levels outside the rectangles.
        background = None
    elif len(doc.xref_stream(xref) or b"") != (
        background["width"] * background["height"] * background["colorspace"]
    ):
        return None
    keys = {item["xref"] for item in images}
    if len(keys) != len(images) or any(
        keys.intersection(row[0] for row in other.get_images(full=True))
        for other in doc
        if other.number != page.number
    ):
        return None
    return ScanLayers(background, masks)


def stencil_scale(images):
    return max(item["width"] / pymupdf.Rect(item["bbox"]).width for item in images)


def pixel_box(rectangle, bounds, sx, sy):
    clip = rectangle & bounds
    if not clip:
        return None
    box = (
        math.ceil((clip.x0 - bounds.x0) * sx),
        math.ceil((clip.y0 - bounds.y0) * sy),
        math.floor((clip.x1 - bounds.x0) * sx),
        math.floor((clip.y1 - bounds.y0) * sy),
    )
    return box if box[2] > box[0] and box[3] > box[1] else None


def write_pixels(doc, xref, original, cleaned):
    if cleaned != original:
        doc.xref_set_key(xref, "DecodeParms", "null")
        doc.update_stream(xref, cleaned)


def clear_paper(doc, background, rectangles):
    xref = background["xref"]
    bounds = pymupdf.Rect(background["bbox"])
    size = background["width"], background["height"]
    raw = doc.xref_stream(xref)
    paper = Image.frombytes("L" if background["colorspace"] == 1 else "RGB", size, raw)
    for rectangle in rectangles:
        box = pixel_box(rectangle, bounds, size[0] / bounds.width, size[1] / bounds.height)
        if box:
            median = tuple(map(int, ImageStat.Stat(paper.crop(box)).median))
            paper.paste(median[0] if paper.mode == "L" else median, box)
    write_pixels(doc, xref, raw, paper.tobytes())


def clear_scan_layers(doc, scan, rectangles):
    """Clear samples fully inside the physical rectangles, without resampling."""
    if not rectangles:
        return
    if scan.background:
        clear_paper(doc, scan.background, rectangles)
    for mask in scan.masks:
        xref = mask["xref"]
        width, height = mask["width"], mask["height"]
        bounds = pymupdf.Rect(mask["bbox"])
        sx, sy = width / bounds.width, height / bounds.height
        stride = (width + 7) // 8
        samples = doc.xref_stream(xref)
        if samples is None or len(samples) != stride * height:
            raise ValueError("No se pudo interpretar la máscara original del escaneo.")
        ink = Image.frombytes("1", (width, height), samples)
        decode = doc.xref_get_key(xref, "Decode")
        reverse = decode[0] == "array" and re.sub(r"\s", "", decode[1]) == "[10]"
        for rectangle in rectangles:
            box = pixel_box(rectangle, bounds, sx, sy)
            if box:
                ink.paste(0 if reverse else 255, box)
        write_pixels(doc, xref, samples, ink.tobytes())
