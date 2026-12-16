"""Isolated CPU worker. Coordinates are relative to the upright crop."""

import base64
import io
import json
import math
import re
import sys

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FLOW_CLOSE = "close"


def boundaries(job, ink, x, w):
    text = job["text"]
    width = ink.shape[1]
    stops = np.linspace(0, width, len(text) + 1)
    runs = np.flatnonzero(np.diff(np.r_[False, ink.any(axis=0), False])).reshape(-1, 2)
    letters = [i for i, c in enumerate(text) if not c.isspace()]
    exact = len(runs) == len(letters) and bool(letters)
    if exact:
        for i, (a, b) in zip(letters, runs, strict=True):
            stops[i] = a if i == 0 or text[i - 1].isspace() else (stops[i] + a) / 2
            stops[i + 1] = b
    else:
        for word in job["words"]:
            a, b = word["range"]
            left, _, right, _ = word["rect"]
            stops[a : b + 1] = np.linspace(left * w - x, right * w - x, b - a + 1)
        for i in range(1, len(stops) - 1):
            if runs.size:
                choices = (runs[:-1, 1] + runs[1:, 0]) / 2
                if choices.size:
                    nearest = min(choices, key=lambda p: abs(p - stops[i]))
                    if abs(nearest - stops[i]) < ink.shape[0] * 0.23:
                        stops[i] = nearest
    stops[0] = 0
    stops[-1] = width
    return np.maximum.accumulate(stops.clip(0, width)).round().astype(int), (
        dict(zip(letters, runs, strict=True)) if exact else {}
    )


def estimate(ink, colors, text, faces, scale):
    x, y, width, height = cv.boundingRect(ink.astype(np.uint8))
    fallback = {
        "family": "Arial",
        "variant": 0,
        "size": round(ink.shape[0] / scale, 2),
        "color": "#222222",
        "baseline": round(ink.shape[0] * 0.8),
    }
    if not height or not faces or not text.strip() or len(text) > 350:
        return fallback
    pixels = colors[ink]
    dark = pixels[np.argsort(pixels.mean(axis=1))[: max(1, len(pixels) // 3)]]
    color = "#{:02x}{:02x}{:02x}".format(*tuple(np.median(dark, axis=0).astype(int)[::-1]))
    target = ink[y : y + height, x : x + width].astype(np.float32)
    best = float("inf")
    for name, variant, path in faces:
        font = ImageFont.truetype(path, 60)
        sample = font.getmask(text, mode="L")
        bitmap = np.asarray(sample, dtype=np.uint8).reshape(sample.size[::-1])
        a, b, c, d = cv.boundingRect((bitmap > 60).astype(np.uint8))
        if not c or not d:
            continue
        shape = cv.resize(
            bitmap[b : b + d, a : a + c], (width, height), interpolation=cv.INTER_AREA
        )
        loss = np.mean(np.abs(shape / 255 - target)) + 0.16 * abs(c / d * height / width - 1)
        if loss < best:
            best = loss
            size = 60 * width / c
            top = font.getbbox(text, anchor="ls")[1] + b
            fallback = {
                "family": name,
                "variant": variant,
                "size": round(size / scale, 2),
                "color": color,
                "baseline": round(y - top * size / 60),
            }
    return fallback


_FONTS = {}


def face_for(faces, style):
    return next(
        (
            path
            for name, variant, path in faces
            if (name, variant) == (style["family"], int(style["variant"]))
        ),
        None,
    )


def metrics(path, size):
    key = (path, max(1, int(size)))
    if key not in _FONTS:
        _FONTS[key] = ImageFont.truetype(path, key[1])
    return _FONTS[key]


def measure(path, size, text):
    return metrics(path, size).getlength(text)


def styled(base, options):
    style = dict(base)
    for key in ("family", "variant", "color", "size"):
        if options.get(key) is not None:
            style[key] = options[key]
    return style


def sequence(job):
    """Literals and retained slices in reading order with their override key."""
    text = job["text"]
    cursor = 0
    pieces = []
    for start, end, literal, key, options in job["gaps"]:
        if start > cursor:
            pieces.append((text[cursor:start], None, None))
        if literal:
            pieces.append((literal, key, options))
        cursor = end
    if cursor < len(text):
        pieces.append((text[cursor:], None, None))
    return pieces


def rendered_text(job):
    text = job["text"]
    cursor = 0
    kept = []
    for start, end, literal, _, _ in job["gaps"]:
        kept.append(text[cursor:start])
        kept.append(literal)
        cursor = end
    kept.append(text[cursor:])
    return "".join(kept)


def analyse(image, gray, protected, job, lines, faces, scale):
    h, w = gray.shape
    x, y, r, b = [round(c * d) for c, d in zip(job["rect"], (w, h, w, h), strict=False)]
    if r <= x or b <= y:
        return None
    roi = gray[y:b, x:r]
    safe = protected[y:b, x:r].copy()
    for index, other in enumerate(lines):
        if index == job["index"]:
            continue
        left, top, right, bottom = [round(v * e) for v, e in zip(other, (w, h, w, h), strict=False)]
        if left < r and right > x and top < b and bottom > y:
            safe[max(0, top - y) : bottom - y, max(0, left - x) : right - x] = 255
    k = max(3, (b - y) // 2 | 1)
    background = cv.morphologyEx(roi, cv.MORPH_CLOSE, np.ones((k, k), np.uint8))
    ink = cv.subtract(background, roi) > 30
    ink[safe > 0] = False
    stops, glyphs = boundaries(job, ink, x, w)
    style = estimate(ink, image[y:b, x:r], job["text"], faces, scale)
    return {
        "box": (x, y, r, b),
        "ink": ink,
        "safe": safe,
        "stops": stops,
        "glyphs": glyphs,
        "style": style,
    }


def strokes(meta):
    dilated = cv.dilate(meta["ink"].astype(np.uint8) * 255, np.ones((7, 7), np.uint8))
    dilated[meta["safe"] > 0] = 0
    return dilated


def paint_strokes(mask, meta):
    x, y, _, _ = meta["box"]
    layer = strokes(meta)
    mask[y : y + layer.shape[0], x : x + layer.shape[1]] |= layer


def retain(job, meta, faces, scale, w, mask):
    """Keep every surviving glyph; replace only the selected windows."""
    x, y, r, b = meta["box"]
    stops, glyphs = meta["stops"], meta["glyphs"]
    layer = strokes(meta)
    spans = []
    needs_flow = False
    for start, end, literal, key, options in job["gaps"]:
        left, right = int(stops[start]), int(stops[end])
        if start < end:
            if start and job["text"][start - 1].isspace():
                left = max(0, left - 3)
            if end < len(job["text"]) and job["text"][end].isspace():
                right = min(r - x, right + 3)
        left = min(r - x, max(0, left + round(options.get("left", 0) * scale)))
        right = max(left, min(r - x, right + round(options.get("right", 0) * scale)))
        if glyphs:
            lower = max((int(box[1]) for i, box in glyphs.items() if i < start), default=0)
            upper = min((int(box[0]) for i, box in glyphs.items() if i >= end), default=r - x)
            left = min(upper, max(lower, left))
            right = min(upper, max(left, right))
        style = styled(meta["style"], options)
        if literal and start == end and end == len(job["text"]):
            path = face_for(faces, style)
            room = max(0, round(job["width"] * w) - (x + left))
            wanted = round(measure(path, round(style["size"] * scale), literal)) if path else room
            right = left + min(room, max(1, wanted))
        span = {
            "key": key,
            "start": start,
            "end": end,
            "text": literal,
            "style": style,
            "baseline_shift": options.get("baseline", 0) * scale,
            "rect_px": (x + left, y, x + right, b),
            "ambiguous": not glyphs
            or left == right
            or any(word["geometry"] == "estimated" for word in job["words"]),
        }
        span["blocked"] = meta["safe"][:, left:right] > 0
        if literal:
            path = face_for(faces, style)
            width = measure(path, round(style["size"] * scale), literal) if path else 0
            flow = options.get("flow")
            if flow == FLOW_CLOSE or (flow != "keep" and (not path or width > right - left)):
                needs_flow = True
        if job["text"][start:end].strip():
            mask[y:b, x + left : x + right] |= layer[:, left:right]
        spans.append(span)
    if job.get("consume"):
        needs_flow = True
    return spans, needs_flow


def flow_words(pieces, base, faces, scale):
    """Keep contiguous styled fragments together when a word crosses an edit boundary."""
    words = []
    word = []
    missing = False
    for text, _, options in pieces:
        style = styled(base, options or {})
        path = face_for(faces, style)
        size = max(1, round(style["size"] * scale))
        for token in re.findall(r"\s+|\S+", text):
            if token.isspace():
                if word:
                    words.append(word)
                    word = []
            elif path:
                word.append(
                    {
                        "text": token,
                        "size": size,
                        "font": path,
                        "color": style["color"],
                        "width": measure(path, size, token),
                        "baseline_shift": (options or {}).get("baseline", 0) * scale,
                    }
                )
            else:
                missing = True
    if word:
        words.append(word)
    return words, missing


def flow_rows(job, meta, faces, scale, w, h, mask):
    """Recompose the whole line inside the free space of its block."""
    x, y, r, b = meta["box"]
    base = meta["style"]
    line_height = max(1.0, b - y)
    step = max(round(base["size"] * scale * 1.05), round(job.get("step", line_height / h) * h))
    bottom = min(h, max(y + line_height, round(job["bottom"] * h)))
    right = min(w, round(job["width"] * w))
    if right - x < line_height:
        right = min(w, r + round(line_height))
    rows_limit = max(1, int((bottom - y) // step))

    pieces = sequence(job)
    for other in job.get("consume") or ():
        pieces.append((" " + job["consumed"][other], None, None))
    paint_strokes(mask, meta)

    rows = []
    row = []
    cursor = 0.0
    overflow = False
    words, missing = flow_words(pieces, base, faces, scale)
    for word in words:
        width = sum(fragment["width"] for fragment in word)
        space = measure(word[0]["font"], word[0]["size"], " ") if row else 0.0
        if row and cursor + space + width > right - x:
            rows.append(row)
            row = []
            cursor = space = 0.0
        cursor += space
        for fragment in word:
            fragment["x"] = x + cursor
            cursor += fragment["width"]
        row.append(word)
        if width > right - x:
            overflow = True
    if row:
        rows.append(row)
    if len(rows) > rows_limit:
        overflow = True
        rows = rows[:rows_limit]

    draws = []
    visuals = []
    for number, words in enumerate(rows):
        fragments = [fragment for word in words for fragment in word]
        left = fragments[0]["x"]
        edge = fragments[-1]["x"] + fragments[-1]["width"]
        top = y + number * step
        blocked = meta["safe"][
            max(0, int(top - y)) : min(h - y, int(top - y + step)),
            max(0, int(left - x)) : min(w - x, int(edge - x) + 4),
        ]
        if blocked.size and np.any(blocked):
            overflow = True
        for fragment in fragments:
            draws.append(
                {
                    "text": fragment["text"],
                    "x": fragment["x"],
                    "baseline": top + base["baseline"] + fragment["baseline_shift"],
                    "font": fragment["font"],
                    "size": fragment["size"],
                    "color": fragment["color"],
                    "rect": (left, top, edge + 4, top + step),
                }
            )
        visuals.append(
            {
                "rect": [left / w, top / h, (edge + 4) / w, (top + step) / h],
                "text": " ".join("".join(fragment["text"] for fragment in word) for word in words),
                "size": base["size"],
                "style": base,
            }
        )
    spans = []
    for start, end, literal, key, options in job["gaps"]:
        spans.append(
            {
                "key": key,
                "start": start,
                "end": end,
                "text": literal,
                "style": styled(base, options),
                "rect_px": (x, y, r, b),
                "advances": [0],
                "ambiguous": False,
                "overflow": overflow,
            }
        )
    return draws, visuals, spans, overflow, missing


def gap_draws(job, meta, faces, scale, w, h, spans):
    """In-place composition for lines that keep the surviving glyph positions."""
    x, y, r, b = meta["box"]
    base = meta["style"]
    draws = []
    overflow = False
    missing = False
    for span in spans:
        text = span["text"]
        if not text:
            continue
        path = face_for(faces, span["style"])
        if not path:
            missing = True
            span["overflow"] = True
            span["missingFont"] = True
            continue
        size = max(1, min(1024, round(span["style"]["size"] * scale)))
        left, top, right, bottom = span["rect_px"]
        width = measure(path, size, text)
        span["advances"] = [0]
        for char in text:
            span["advances"].append(
                min((right - left) / w, span["advances"][-1] + measure(path, size, char) / w)
            )
        if width > right - left:
            span["overflow"] = True
            overflow = True
        draw = {
            "text": text,
            "x": left,
            "baseline": y + base["baseline"] + span["baseline_shift"],
            "font": path,
            "size": size,
            "color": span["style"]["color"],
            "rect": (left, top, right, bottom),
        }
        blocked = span.get("blocked")
        if blocked is not None and blocked.shape == (bottom - top, right - left):
            draw["blocked"] = blocked
        draws.append(draw)
    edge = max([span["rect_px"][2] for span in spans] + [r])
    visuals = [
        {
            "rect": [x / w, y / h, edge / w, b / h],
            "text": rendered_text(job),
            "size": base["size"],
            "style": base,
        }
    ]
    return draws, visuals, overflow, missing


def public_span(span, w, h):
    left, top, right, bottom = span["rect_px"]
    return {
        "key": span["key"],
        "start": span["start"],
        "end": span["end"],
        "rect": [left / w, top / h, right / w, bottom / h],
        "text": span["text"],
        "style": span["style"],
        "advances": span.get("advances") or [0],
        "ambiguous": span["ambiguous"],
        "overflow": bool(span.get("overflow")),
        "missingFont": bool(span.get("missingFont")),
    }


def paint(patch, draw):
    """Blend one run of glyphs over the reconstructed background."""
    h, w = patch.shape[:2]
    left, top, right, bottom = [int(round(value)) for value in draw["rect"]]
    left, top = max(0, left), max(0, top)
    right, bottom = min(w, max(left + 1, right)), min(h, max(top + 1, bottom))
    canvas = Image.new("RGBA", (right - left, bottom - top))
    ImageDraw.Draw(canvas).text(
        (draw["x"] - left, draw["baseline"] - top),
        draw["text"],
        font=metrics(draw["font"], draw["size"]),
        anchor="ls",
        fill=draw["color"],
    )
    pixels = cv.cvtColor(np.asarray(canvas), cv.COLOR_RGBA2BGRA)
    blocked = draw.get("blocked")
    touched = False
    if blocked is not None and blocked.shape == pixels.shape[:2]:
        touched = bool(np.any(pixels[:, :, 3][blocked]))
        pixels[blocked] = 0
    destination = patch[top:bottom, left:right]
    alpha = pixels[:, :, 3:4].astype(np.float32) / 255
    merged = destination[:, :, :3] * (1 - alpha) + pixels[:, :, :3] * alpha
    opaque = destination[:, :, 3] > 0
    destination[opaque, :3] = merged[opaque].round().astype(np.uint8)
    destination[~opaque] = pixels[~opaque]
    return touched


def copy_sample_styles(gaps, metadata):
    for start, end, literal, key, options in gaps:
        sample = metadata.get(options.get("sample"))
        if sample:
            inherited = {
                name: sample["style"][name] for name in ("family", "variant", "size", "color")
            }
            options = inherited | options
        yield start, end, literal, key, options


def wrap_area(text, font, width):
    """Keep authored whitespace inside rows and explicit line breaks."""
    for paragraph in text.split("\n"):
        row = ""
        for token in re.findall(r"\s*\S+|\s+$", paragraph):
            if row.strip() and token.strip() and font.getlength(row + token) > width:
                yield row, True
                row = token.lstrip(" ")
            else:
                row += token
        yield row, False


def area_pixels(rect, shape):
    height, width = shape[:2]
    x, y, right, bottom = rect
    return (
        math.ceil(x * width),
        math.ceil(y * height),
        math.floor(right * width),
        math.floor(bottom * height),
    )


def area_rows(literal, font, align, left, end, bounds, baseline, step, *, fixed_baseline):
    x, y, right, bottom = bounds
    rows = []
    for index, (text, full) in enumerate(wrap_area(literal, font, end - left)):
        if not text.strip():
            continue
        length = font.getlength(text)
        remaining = end - left - length
        start = left + remaining * {"center": 0.5, "right": 1}.get(align, 0)
        if remaining < 0 or start < x or start + length > right:
            return None
        base_y = round(baseline + index * step)
        _, top, _, low = font.getbbox(text, anchor="ls")
        rows.append((text, full, start, length, base_y, base_y + top, base_y + low))
    minimum = -min(row[-2] for row in rows)
    maximum = bottom - y - max(row[-1] for row in rows)
    shift = 0 if fixed_baseline else min(max(0, minimum), maximum)
    if not minimum <= shift <= maximum:
        return None
    return shift, rows


def compose_area(area, metadata, image, patch, scale, faces):
    h, w = image.shape[:2]
    bounds = area_pixels(area["rect"], image.shape)
    x, y, right, bottom = bounds
    sample = metadata.get(area["sample"])
    refs = [metadata[index] for index in area["references"] if metadata.get(index)]
    base = (
        sample["style"]
        if sample
        else {
            "family": "Arial",
            "variant": 0,
            "size": 11,
            "color": "#222222",
            "baseline": 0,
        }
    )
    options = area["style"]
    style = styled(base, options)
    anchors = sorted(ref["box"][1] + ref["style"]["baseline"] for ref in refs)
    steps = sorted(
        b - a
        for a, b in zip(anchors, anchors[1:], strict=False)
        if b - a > style["size"] * scale * 0.8
    )
    leading = area["leading"] or (steps[len(steps) // 2] / scale if steps else style["size"] * 1.18)
    first = (
        anchors[0] - y if anchors and area["action"] == "replace" else style["size"] * scale * 0.8
    )
    baseline = first + options["baseline"] * scale
    left_offset = round(options["left"] * scale)
    right_offset = round(options["right"] * scale)
    left = x + left_offset
    end = right + right_offset
    if refs:
        left = max(left, min(ref["box"][0] for ref in refs) + left_offset)
        end = min(end, max(ref["box"][2] for ref in refs) + right_offset)
    justify = len(refs) >= 2 and refs[0]["box"][2] - left > (right - x) * 0.91
    align = area["align"] or ("justify" if justify else "left")
    response = {
        "style": style,
        "baseline": round((y + baseline) / scale, 2),
        "leading": round(leading, 2),
        "alignment": align,
        "visual": [],
        "overflow": False,
        "missingFont": False,
        "aiPixels": 0,
        "maskedPixels": 0,
    }
    roi = image[y:bottom, x:right]
    if right <= x or bottom <= y:
        return response | {"overflow": True}
    layer = patch[y:bottom, x:right]
    gray = cv.cvtColor(roi, cv.COLOR_BGR2GRAY)
    kernel = max(3, round(style["size"] * scale * 0.55) | 1)
    ink = cv.subtract(
        cv.morphologyEx(gray, cv.MORPH_CLOSE, np.ones((kernel, kernel), np.uint8)), gray
    )
    mask = cv.dilate((ink > 17).astype(np.uint8) * 255, np.ones((5, 5), np.uint8))
    if area["action"] == "replace":
        repair = cv.inpaint(roi, mask, 3, cv.INPAINT_NS)
        response["maskedPixels"] = int(np.count_nonzero(mask))
        if area.get("background"):
            raw = base64.b64decode(area["background"])
            generated = cv.imdecode(np.frombuffer(raw, np.uint8), cv.IMREAD_COLOR)
            candidate = cv.resize(generated, (right - x, bottom - y), interpolation=cv.INTER_LINEAR)
            delta = candidate.astype(np.int16) - repair
            safe = (mask > 0) & (delta.min(axis=2) >= -8) & (delta.max(axis=2) <= 24)
            repair[safe] = candidate[safe]
            response["aiPixels"] = int(np.count_nonzero(safe))
        layer[mask > 0, :3] = repair[mask > 0]
        layer[mask > 0, 3] = 255
    elif cv.countNonZero(ink) and np.count_nonzero(ink > 35) > max(5, scale * scale * 0.8):
        return response | {"occupied": True}
    if not area["text"].strip():
        return response
    path = face_for(faces, style)
    if path is None:
        return response | {"missingFont": True}
    # Keep the original text width when it fits. The marked rectangle owns any spare space.
    ends = (end, right) if end < right and not options["right"] else (end,)
    sizes = [style["size"]]
    if options.get("size") is None:
        sizes.extend(style["size"] * factor for factor in (0.95, 0.9, 0.85, 0.8))
    for size in sizes:
        font = metrics(path, round(size * scale))
        fitted_leading = leading if area["leading"] or steps else size * 1.18
        for end in ends:
            layout = area_rows(
                area["text"],
                font,
                align,
                left,
                end,
                bounds,
                baseline,
                fitted_leading * scale,
                fixed_baseline=bool(options["baseline"]),
            )
            if layout is not None:
                break
        if layout is not None:
            break
    else:
        return response | {"overflow": True}
    shift, rows = layout
    response["style"]["size"] = round(size, 2)
    response["baseline"] = round((y + baseline + shift) / scale, 2)
    response["leading"] = round(fitted_leading, 2)
    typography = Image.new("RGBA", (right - x, bottom - y))
    draw = ImageDraw.Draw(typography)
    for text, full, start, length, base_y, top, low in rows:
        base_y += shift
        words = re.findall(r"\S+|\s+", text)
        distributed = full and align == "justify" and sum(word.isspace() for word in words) > 0
        if distributed:
            gap = (end - start - length) / sum(word.isspace() for word in words)
            cursor = start
            for word in words:
                if not word.isspace():
                    draw.text(
                        (cursor - x, base_y), word, font=font, anchor="ls", fill=style["color"]
                    )
                cursor += font.getlength(word) + (gap if word.isspace() else 0)
        else:
            draw.text((start - x, base_y), text, font=font, anchor="ls", fill=style["color"])
        response["visual"].append(
            {
                "text": text,
                "size": style["size"],
                "rect": [
                    start / w,
                    (y + top + shift) / h,
                    (end if distributed else start + length) / w,
                    (y + low + shift) / h,
                ],
            }
        )
    image_layer = Image.fromarray(cv.cvtColor(layer, cv.COLOR_BGRA2RGBA))
    layer[:] = cv.cvtColor(
        np.array(Image.alpha_composite(image_layer, typography)), cv.COLOR_RGBA2BGRA
    )
    return response


def reconstruct(data):
    image = cv.imdecode(np.frombuffer(base64.b64decode(data["png"]), np.uint8), cv.IMREAD_COLOR)
    h, w = image.shape[:2]
    scale = data["scale"]
    faces = data["faces"]

    def pixels(rect):
        return [round(c * d) for c, d in zip(rect, (w, h, w, h), strict=True)]

    protected = np.zeros((h, w), np.uint8)
    for rect in data["protected"]:
        a, b, c, d = pixels(rect)
        protected[max(0, b - 2) : d + 2, max(0, a - 2) : c + 2] = 255
    gray = cv.cvtColor(image, cv.COLOR_BGR2GRAY)
    jobs = {job["index"]: job for job in data["jobs"]}
    meta = {
        index: analyse(image, gray, protected, job, data["lines"], faces, scale)
        for index, job in jobs.items()
    }
    mask = np.zeros((h, w), np.uint8)
    rows = {}
    paints = []
    consumed = set()
    for index in sorted(jobs):
        job = jobs[index]
        if index in consumed or meta[index] is None:
            continue
        job["gaps"] = list(copy_sample_styles(job["gaps"], meta))
        job["consumed"] = {}
        for other in job.get("consume") or ():
            if meta.get(other) is None or other in consumed:
                continue
            paint_strokes(mask, meta[other])
            job["consumed"][other] = jobs[other]["text"]
            rows[str(other)] = {
                "removed": True,
                "mode": "removed",
                "visual": [],
                "spans": [],
                "stops": [],
                "overflow": False,
                "missingFont": False,
            }
            consumed.add(other)
        spans, needs_flow = retain(job, meta[index], faces, scale, w, mask)
        if needs_flow:
            draws, visuals, spans, overflow, missing = flow_rows(
                job, meta[index], faces, scale, w, h, mask
            )
        else:
            draws, visuals, overflow, missing = gap_draws(
                job, meta[index], faces, scale, w, h, spans
            )
        rows[str(index)] = {
            "stops": ((meta[index]["stops"] + meta[index]["box"][0]) / w).tolist(),
            "spans": [public_span(span, w, h) for span in spans],
            "style": meta[index]["style"],
            "mode": "flow" if needs_flow else "retain",
            "overflow": overflow,
            "missingFont": missing,
            "visual": visuals,
        }
        paints.extend(draw | {"index": index} for draw in draws)
    clean = cv.inpaint(image, mask, 3, cv.INPAINT_NS)
    patch = cv.cvtColor(clean, cv.COLOR_BGR2BGRA)
    patch[mask == 0] = 0
    for draw in paints:
        if paint(patch, draw):
            rows[str(draw["index"])]["overflow"] = True
    areas = {
        area["id"]: compose_area(area, meta, image, patch, scale, faces)
        for area in data.get("areas", [])
    }
    result = {
        "png": base64.b64encode(cv.imencode(".png", patch)[1]).decode(),
        "rows": rows,
        "areas": areas,
    }
    if data.get("compose"):
        base = Image.fromarray(cv.cvtColor(image, cv.COLOR_BGR2RGB)).convert("RGBA")
        layer = Image.fromarray(cv.cvtColor(patch, cv.COLOR_BGRA2RGBA))
        stream = io.BytesIO()
        Image.alpha_composite(base, layer).convert("RGB").save(stream, "PNG")
        result["page"] = base64.b64encode(stream.getvalue()).decode()
    return result


if __name__ == "__main__":
    print(json.dumps(reconstruct(json.load(sys.stdin))))
