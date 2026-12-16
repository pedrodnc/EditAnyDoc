"""Editor preview for 9A/9B drafts. Composition is shared with the exported copy."""

import base64

from .direct import (
    Addition,
    Adjustment,
    Change,
    Insert,
    Keep,
    PageDraft,
    build_patch,
    gaps,
    literal_text,
)

__all__ = [
    "Addition",
    "Adjustment",
    "Change",
    "Insert",
    "Keep",
    "PageDraft",
    "Preview",
    "build_patch",
    "gaps",
    "literal_text",
    "preview",
]

Preview = PageDraft


def preview(ocr, path, record, number, draft, area_background=None):
    patch = build_patch(
        ocr,
        path,
        record["sha256"],
        number,
        draft,
        preview=True,
        area_background=area_background,
    )
    return {
        "png": base64.b64encode(patch.patch).decode(),
        "rows": patch.rows,
        "areas": patch.area_rows,
        "route": patch.route,
        "losses": patch.losses,
        "issues": patch.issues,
        "removed": [[index, text] for index, text in patch.removed],
        "lines": patch.summary()["lines"],
        "additions": patch.summary()["additions"],
    }
