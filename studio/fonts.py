"""Font families available for deterministic PDF composition."""

import os
import re
import struct
from functools import lru_cache
from pathlib import Path

import pymupdf

from .pdf import PdfError

VARIANTS = ("regular", "bold", "italic", "bold_italic")
BASE = {
    "sans": ("Helvetica", ("helv", "hebo", "heit", "hebi")),
    "serif": ("Times", ("tiro", "tibo", "tiit", "tibi")),
    "mono": ("Courier", ("cour", "cobo", "coit", "cobi")),
}
WINDOWS = {
    "win-arial": ("Arial", ("arial", "arialbd", "ariali", "arialbi")),
    "win-times": ("Times New Roman", ("times", "timesbd", "timesi", "timesbi")),
    "win-georgia": ("Georgia", ("georgia", "georgiab", "georgiai", "georgiaz")),
    "win-courier": ("Courier New", ("cour", "courbd", "couri", "courbi")),
    "win-calibri": ("Calibri", ("calibri", "calibrib", "calibrii", "calibriz")),
}


@lru_cache(maxsize=64)
def embedding_permitted(path: Path, size: int, modified_ns: int) -> bool:
    """Read the OpenType OS/2 embedding flags of a standalone TrueType face."""
    try:
        with path.open("rb") as file:
            signature, count = struct.unpack(">4sH", file.read(6))
            if signature != b"\x00\x01\x00\x00" or count > 128:
                return False
            file.seek(12)
            for _ in range(count):
                tag, _, offset, length = struct.unpack(">4sIII", file.read(16))
                if tag == b"OS/2" and length >= 10 and offset + length <= size:
                    file.seek(offset + 8)
                    flags = struct.unpack(">H", file.read(2))[0]
                    # Require editable or installable embedding. The face remains complete.
                    return flags & ~0x0108 == 0
    except (OSError, struct.error):
        pass
    return False


def windows_face(stem: str) -> Path | None:
    path = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts" / (stem + ".ttf")
    try:
        info = path.stat()
    except OSError:
        return None
    return path if embedding_permitted(path, info.st_size, info.st_mtime_ns) else None


def font_catalog():
    return [
        {"id": key, "name": label, "source": "pdf", "variants": list(VARIANTS)}
        for key, (label, _) in BASE.items()
    ] + [
        {
            "id": key,
            "name": label,
            "source": "windows",
            "variants": [
                variant for variant, stem in zip(VARIANTS, stems, strict=True) if windows_face(stem)
            ],
        }
        for key, (label, stems) in WINDOWS.items()
    ]


def resolve_font(family: str, bold: bool, italic: bool):
    variant = int(bold) + 2 * int(italic)
    if family in BASE:
        name = BASE[family][1][variant]
        return name, None, pymupdf.Font(name)
    if family in WINDOWS:
        path = windows_face(WINDOWS[family][1][variant])
        if path:
            name = family.replace("-", "") + str(variant)
            try:
                return name, str(path), pymupdf.Font(fontfile=str(path))
            except (OSError, RuntimeError) as exc:
                raise PdfError("Studio no pudo abrir la fuente seleccionada.") from exc
    raise PdfError(
        "La familia o variante elegida no está disponible para incrustación. Elige otra fuente."
    )


def family_key(name: str) -> str:
    """Map a catalog label or key to a resolvable family key."""
    if name in BASE or name in WINDOWS:
        return name
    for key, (label, _) in WINDOWS.items():
        if label.casefold() == name.casefold():
            return key
    for key, (label, _) in BASE.items():
        if label.casefold() == name.casefold():
            return key
    # The face named by the OCR estimate may not be installed: Arial is the local default.
    return "win-arial" if windows_face("arial") else "sans"


def embed_face(page, font_name: str, font_file: str | None, font, occupied: set[str]) -> str:
    """Register an embedded face once per page and repair its space mapping."""
    if font_file is None:
        return font_name
    name = "LDS" + font_name
    while name in occupied:
        name += "X"
    occupied.add(name)
    xref = page.insert_font(fontname=name, fontfile=font_file)
    document = page.parent
    kind, ref = document.xref_get_key(xref, "ToUnicode")
    if kind != "xref":
        raise PdfError("No se pudo asignar texto Unicode a la fuente incrustada.")
    cmap = int(ref.split()[0])
    stream = document.xref_stream(cmap)
    # Some Windows fonts share a glyph for U+0020 and U+00A0. The draft uses U+0020.
    # Override the automatically generated mapping so that regular space copies literally.
    glyph = f"<{font.has_glyph(32):04x}>".encode()
    fixed, count = re.subn(
        rb"^" + glyph + rb" <[0-9a-fA-F]+>$", glyph + b" <0020>", stream, flags=re.M
    )
    if count != 1:
        raise PdfError("No se pudo verificar el mapa de caracteres de la fuente incrustada.")
    if fixed != stream:
        document.update_stream(cmap, fixed)
    return name
