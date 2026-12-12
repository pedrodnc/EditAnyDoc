"""Decode and normalize supported single-frame images."""

from pathlib import Path
from typing import Literal

from PIL import Image, ImageOps, UnidentifiedImageError

from .pdf import PdfError

MAX_PIXELS = 24_000_000
IMAGE_TYPES = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp", "TIFF": "image/tiff"}


def validate_size(width: int, height: int):
    if width * height > MAX_PIXELS or max(width, height) > 8192:
        raise PdfError("La imagen debe tener hasta 24 MP y 8192 px por lado.")


def open_image(path: Path, *, alpha=False, media_type: str | None = None) -> Image.Image:
    try:
        with Image.open(path, formats=list(IMAGE_TYPES)) as image:
            validate_size(*image.size)
            if getattr(image, "n_frames", 1) != 1:
                raise PdfError("Selecciona una imagen de un solo fotograma o página.")
            if media_type and IMAGE_TYPES[image.format] != media_type:
                raise PdfError("El contenido de la imagen no coincide con su formato declarado.")
            normalized = ImageOps.exif_transpose(image)
            if "A" in normalized.getbands() or "transparency" in normalized.info:
                rgba = normalized.convert("RGBA")
                return rgba if alpha else flatten(rgba)
            return normalized.convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise PdfError("La imagen no es un PNG, JPEG, WebP o TIFF compatible.") from exc


def flatten(image: Image.Image, background: Literal["white", "black"] = "white"):
    if image.mode != "RGBA":
        return image.convert("RGB")
    result = Image.new("RGB", image.size, background)
    result.paste(image, mask=image.getchannel("A"))
    return result
