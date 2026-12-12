from io import BytesIO
from math import ceil, floor
from typing import Annotated, Literal

from PIL import Image, ImageDraw, ImageEnhance
from pydantic import BaseModel, ConfigDict, Field

from .contracts import Unit
from .imaging import flatten, open_image, validate_size
from .pdf import PdfError

Box = tuple[Unit, Unit, Unit, Unit]
Format = Literal["PNG", "JPEG", "WEBP", "TIFF"]
EXTENSIONS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp", "TIFF": "tiff"}


class ImageSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    crop: Box | None = None
    rotation: Literal[0, 90, 180, 270] = 0
    size: (
        tuple[Annotated[int, Field(ge=1, le=8192)], Annotated[int, Field(ge=1, le=8192)]] | None
    ) = None
    brightness: float = Field(1, ge=0, le=3)
    contrast: float = Field(1, ge=0, le=3)
    redact: list[Box] = Field(default_factory=list, max_length=50)
    background: Literal["preserve", "white", "black"] = "preserve"


class ImageExport(ImageSettings):
    format: Format = "PNG"
    authorized: bool = False


def pixel_box(image, box):
    x0, y0, x1, y1 = box
    if not (x0 < x1 and y0 < y1):
        raise PdfError("La región debe tener área positiva.")
    return (
        floor(x0 * image.width),
        floor(y0 * image.height),
        ceil(x1 * image.width),
        ceil(y1 * image.height),
    )


def process(path, settings: ImageSettings):
    image = open_image(path, alpha=True)
    for box in settings.redact:
        left, top, right, bottom = pixel_box(image, box)
        ImageDraw.Draw(image).rectangle((left, top, right - 1, bottom - 1), fill="black")
    if settings.crop:
        image = image.crop(pixel_box(image, settings.crop))
    if settings.rotation:
        image = image.transpose(
            {
                90: Image.Transpose.ROTATE_270,
                180: Image.Transpose.ROTATE_180,
                270: Image.Transpose.ROTATE_90,
            }[settings.rotation]
        )
    if settings.size:
        validate_size(*settings.size)
        image = image.resize(settings.size, Image.Resampling.LANCZOS)
    if settings.brightness != 1 or settings.contrast != 1:
        alpha = image.getchannel("A") if image.mode == "RGBA" else None
        image = ImageEnhance.Brightness(image.convert("RGB")).enhance(settings.brightness)
        image = ImageEnhance.Contrast(image).enhance(settings.contrast)
        if alpha is not None:
            image.putalpha(alpha)
    if settings.background != "preserve":
        image = flatten(image, settings.background)
    image.info.clear()
    return image


def encode(image, fmt: Format = "PNG"):
    if fmt == "JPEG":
        image = flatten(image)
    buffer = BytesIO()
    options = {
        "JPEG": {"quality": 95},
        "WEBP": {"lossless": True},
        "TIFF": {"compression": "tiff_deflate"},
    }
    image.save(buffer, format=fmt, **options.get(fmt, {}))
    return buffer.getvalue()
