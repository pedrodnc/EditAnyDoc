"""Decode untrusted local PNG/JPEG and normalize orientation and transparency."""

from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from .pdf import PdfError

MAX_PIXELS = 24_000_000


def open_image(path: Path) -> Image.Image:
    try:
        with Image.open(path, formats=["PNG", "JPEG"]) as image:
            width, height = image.size
            if (
                width * height > MAX_PIXELS
                or max(width, height) > 8192
                or getattr(image, "n_frames", 1) != 1
            ):
                raise PdfError("La imagen debe ser estática, de hasta 24 MP y 8192 px por lado.")
            normalized = ImageOps.exif_transpose(image)
            if "A" in normalized.getbands() or "transparency" in normalized.info:
                rgba = normalized.convert("RGBA")
                background = Image.new("RGB", rgba.size, "white")
                background.paste(rgba, mask=rgba.getchannel("A"))
                return background
            return normalized.convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise PdfError("La imagen no es un PNG o JPEG válido.") from exc
