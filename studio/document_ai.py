"""Use the managed visual engine to repair paper inside a confirmed PDF area."""

import base64
import io
import math
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from PIL import Image, ImageStat
from pydantic import BaseModel, ConfigDict

from .contracts import EditArea, PageDraft, Unit
from .direct import area_specs, load_layout
from .ocr import OcrError
from .pdf import ocr_page_metadata, on_page, open_pdf, upright_raster
from .visual import VisualRequest, png_bytes
from .visual_models import QWEN

CANVAS = (1024, 512)
PAPER_PROMPT = (
    "This is a crop of a scanned document centered inside a padded canvas. "
    "Remove all printed text in the crop and reconstruct the clean original paper behind it. "
    "Match the untouched paper color and lighting. Keep the same framing and resolution. "
    "Leave it completely blank, without letters, symbols, drawings or borders."
)


class AreaAiRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str
    language: Literal["es", "en"]
    rect: tuple[Unit, Unit, Unit, Unit]


def model_input(image, rect):
    """Crop inward to keep neighboring pixels out of the model input."""
    x, y, right, bottom = rect
    min_x, min_y = math.ceil(x * image.width), math.ceil(y * image.height)
    max_x, max_y = math.floor(right * image.width), math.floor(bottom * image.height)
    if max_x <= min_x or max_y <= min_y:
        raise OcrError("La zona de reconstrucción es demasiado pequeña.", 422)
    original = image.crop((min_x, min_y, max_x, max_y))
    ratio = min(CANVAS[0] / original.width, CANVAS[1] / original.height)
    size = (max(1, round(original.width * ratio)), max(1, round(original.height * ratio)))
    resized = original.resize(size, Image.Resampling.LANCZOS)
    offset = ((CANVAS[0] - size[0]) // 2, (CANVAS[1] - size[1]) // 2)
    color = tuple(int(level) for level in ImageStat.Stat(original).median)
    canvas = Image.new("RGB", CANVAS, color)
    canvas.paste(resized, offset)
    return canvas, (*offset, offset[0] + size[0], offset[1] + size[1])


class DocumentAI:
    def __init__(self, store, ocr, visual):
        self.store = store
        self.ocr = ocr
        self.visual = visual

    def start(self, path, record, number, request: AreaAiRequest):
        if request.rect[2] - request.rect[0] < 0.005 or request.rect[3] - request.rect[1] < 0.005:
            raise OcrError("La zona de reconstrucción es demasiado pequeña.", 422)
        draft = PageDraft(
            source=request.source,
            language=request.language,
            areas=[EditArea(id="background", rect=request.rect, action="replace")],
        )
        cached, layout = load_layout(self.ocr, path, record["sha256"], number, draft)
        with open_pdf(path) as doc:
            page = on_page(doc, number)
            protected = ocr_page_metadata(page)
            protected += [rule for table in layout["tables"] for rule in table["rules"]]
            area_specs(draft, layout, protected, {}, cached["regions"], None)
            crop = page.rect * page.derotation_matrix
            scale = min(3.0, 1800 / crop.width, 2500 / crop.height)
            raster = upright_raster(page, scale, annots=False)
        with Image.open(io.BytesIO(raster.png)) as raw:
            canvas, frame = model_input(raw.convert("RGB"), request.rect)
        with self.store.staging() as stage:
            (stage / "original.image").write_bytes(png_bytes(canvas))
            crop = self.visual.import_image(stage, "image/png")
        requested = VisualRequest(
            model=QWEN,
            profile="lightning",
            workflow="edit",
            prompt=PAPER_PROMPT,
            source_id=crop["id"],
            width=CANVAS[0],
            height=CANVAS[1],
            authorized=True,
        )
        scope = {
            "document": record["id"],
            "sha256": record["sha256"],
            "page": number,
            "source": request.source,
            "rect": list(request.rect),
            "frame": list(frame),
        }
        job = self.visual.start(requested, document_area=scope)
        return self.status(job)

    def record(self, key, doc_id, number):
        record = self.visual.record(key)
        scope = record.get("document_area")
        if not scope or scope["document"] != str(doc_id) or scope["page"] != number:
            raise FileNotFoundError(str(key))
        return record

    @staticmethod
    def status(record):
        fields = (
            "id",
            "status",
            "progress",
            "error",
            "execution_ms",
            "total_ms",
            "result_sha256",
            "comfyui_version",
        )
        return {key: record[key] for key in fields if key in record}

    def image(self, record, version):
        if version == "before":
            path, _ = self.visual.source(record["source"]["id"])
            data = path.read_bytes()
        else:
            _, data = self.visual.result(record["id"])
        with Image.open(io.BytesIO(data)) as image:
            return png_bytes(image.crop(tuple(record["document_area"]["frame"])))

    def background(self, path, sha256, number, source, edit):
        key = UUID(edit.background)
        try:
            record = self.record(key, UUID(hex=path.parent.name), number)
        except (FileNotFoundError, ValueError) as exc:
            raise OcrError("No se encuentra la reconstrucción IA de esta zona.", 409) from exc
        scope = record["document_area"]
        if (scope["sha256"], scope["source"], scope["rect"]) != (sha256, source, list(edit.rect)):
            raise OcrError("La reconstrucción IA corresponde a otra región o borrador.", 409)
        try:
            result = self.image(record, "after")
        except HTTPException as exc:
            raise OcrError("La reconstrucción IA aún no está disponible.", 409) from exc
        return base64.b64encode(result).decode("ascii")
