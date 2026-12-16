"""Structure of OCR in reading coordinates, independent of the displayed PDF rotation."""

import re
from hashlib import sha256
from itertools import pairwise
from json import dumps
from statistics import median

LAYOUT_VERSION = 1


def rotated_point(x, y, angle):
    return {0: (x, y), 90: (1 - y, x), 180: (1 - x, 1 - y), 270: (y, 1 - x)}[angle]


def rotated_rect(rect, angle):
    x0, y0, x1, y1 = rect
    a, b = rotated_point(x0, y0, angle), rotated_point(x1, y1, angle)
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])]


def bounds(rectangles):
    left, top, right, bottom = zip(*rectangles, strict=True)
    return [min(left), min(top), max(right), max(bottom)]


def cuts(indices, rectangles, axis, gap):
    groups = []
    high = -1
    for index in sorted(indices, key=lambda i: rectangles[i][axis]):
        rect = rectangles[index]
        if not groups or rect[axis] - high > gap:
            groups.append([])
            high = -1
        groups[-1].append(index)
        high = max(high, rect[axis + 2])
    return groups


def order_sections(indices, rectangles, height, depth=0):
    if len(indices) < 2 or depth >= 12:
        return [indices]
    bands = cuts(indices, rectangles, 1, height * 1.65)
    if len(bands) == 1:
        columns = cuts(indices, rectangles, 0, max(0.018, height))
        # A horizontal gutter alone can also separate successive indented lines.
        column_bounds = [bounds(rectangles[index] for index in col) for col in columns]
        if len(columns) > 1 and all(
            min(left[3], right[3]) - max(left[1], right[1]) > height * 0.45
            for left, right in pairwise(column_bounds)
        ):
            bands = columns
    if len(bands) == 1:
        return [indices]
    return [
        section for band in bands for section in order_sections(band, rectangles, height, depth + 1)
    ]


def paragraphs(indices, rectangles, height):
    rows = cuts(indices, rectangles, 1, -height * 0.35)
    groups = []
    previous = None
    for row in rows:
        for index in sorted(row, key=lambda i: rectangles[i][0]):
            x0, y0, x1, y1 = rectangles[index]
            if previous is not None:
                a, b, c, d = previous
                overlap = min(x1, c) - max(x0, a)
                same = (
                    overlap >= 0.45 * min(x1 - x0, c - a)
                    and y0 > b
                    and -height * 0.35 <= y0 - d <= height * 1.15
                )
            else:
                same = False
            if not same:
                groups.append([])
            groups[-1].append(index)
            previous = (x0, y0, x1, y1)
    return groups


def word_geometry(region):
    text = region["text"]
    detected = iter(region.get("words", ()))
    word_box = next(detected, None)
    x0, y0, x1, y1 = region["rect"]
    count = max(1, len(text))
    words = []
    for match in re.finditer(r"\S+", text):
        start, end = match.span()
        if word_box and match.group() == word_box["text"]:
            rect = word_box["rect"]
            geometry = "ocr"
            word_box = next(detected, None)
        else:
            rect = [x0 + (x1 - x0) * start / count, y0, x0 + (x1 - x0) * end / count, y1]
            geometry = "estimated"
        words.append({"range": [start, end], "rect": rect, "geometry": geometry})
    return words


def document_layout(regions, rotation=0, tables=(), protected=()):
    rectangles = [region["rect"] for region in regions]
    line_ids = [index for index, region in enumerate(regions) if region["text"].strip()]
    height = median(rectangles[i][3] - rectangles[i][1] for i in line_ids) if line_ids else 0.02
    table_lines = {}
    for table in tables:
        left, top, right, bottom = table["rect"]
        members = {
            index
            for index in line_ids
            if left < (rectangles[index][0] + rectangles[index][2]) / 2 < right
            and top < (rectangles[index][1] + rectangles[index][3]) / 2 < bottom
        }
        if members:
            table_lines[len(rectangles)] = sorted(members)
            rectangles.append(table["rect"])
            line_ids = [index for index in line_ids if index not in members]
    reading_order = line_ids + list(table_lines)
    sections = order_sections(reading_order, rectangles, height) if reading_order else []
    # Keep indices aligned with the legacy transcription, which stores corrections by index.
    lines = [
        {"index": index, "rect": region["rect"], "words": word_geometry(region)}
        for index, region in enumerate(regions)
    ]
    regions_by_order = []
    for section in sections:
        groups = []
        for group in paragraphs(section, rectangles, height):
            for index in group:
                if index in table_lines:
                    if groups:
                        regions_by_order.append(layout_region(groups, rectangles))
                        groups = []
                    rows = cuts(table_lines[index], rectangles, 1, -height * 0.35)
                    regions_by_order.append(
                        {
                            "rect": rectangles[index],
                            "paragraphs": [
                                [i]
                                for row in rows
                                for i in sorted(row, key=lambda i: rectangles[i][0])
                            ],
                        }
                    )
                else:
                    if not groups or index == group[0]:
                        groups.append([])
                    groups[-1].append(index)
        if groups:
            regions_by_order.append(layout_region(groups, rectangles))
    identity = layout_identity(regions, rotation, lines, regions_by_order)
    return {
        "version": LAYOUT_VERSION,
        "id": identity,
        "rotation": rotation,
        "lines": lines,
        "regions": regions_by_order,
        "tables": tables,
        "protected": protected,
    }


def layout_region(groups, rectangles):
    return {
        "rect": bounds(rectangles[i] for group in groups for i in group),
        "paragraphs": groups,
    }


def layout_identity(regions, rotation, lines, regions_by_order):
    return sha256(
        dumps(
            [
                LAYOUT_VERSION,
                rotation,
                [region["text"] for region in regions],
                lines,
                regions_by_order,
            ],
            sort_keys=True,
        ).encode()
    ).hexdigest()
