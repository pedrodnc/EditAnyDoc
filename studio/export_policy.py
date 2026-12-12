"""Clean exports carry provenance in metadata and local records."""

import json
from io import BytesIO

from PIL import PngImagePlugin

PROVENANCE_KEY = "LocalDocumentStudio.Provenance"


def pdf_provenance(document, record):
    metadata = dict(document.metadata or {})
    previous = metadata.get("keywords") or ""
    entry = f"{PROVENANCE_KEY}=" + json.dumps(record, separators=(",", ":"), ensure_ascii=True)
    metadata["keywords"] = "\n".join(filter(None, (previous, entry)))
    document.set_metadata(metadata)


def png_export(image, record, *, key=PROVENANCE_KEY):
    info = PngImagePlugin.PngInfo()
    info.add_itxt(key, json.dumps(record, ensure_ascii=False))
    output = BytesIO()
    image.save(output, format="PNG", pnginfo=info)
    return output.getvalue()


def download_name(extension, key, *, stem=None):
    label = f"{stem}-exportacion" if stem else "exportacion"
    return f"{label}-{key.hex[:8]}.{extension}"
