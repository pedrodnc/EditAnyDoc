from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

DocumentKind = Literal["native", "scanned", "mixed", "unknown"]
Box = tuple[float, float, float, float]
Unit = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


@dataclass(frozen=True)
class PageRaster:
    """PNG in displayed page orientation with a known pixel size."""

    png: bytes
    width: int
    height: int


class RegionAnnotation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: Annotated[int, Field(ge=1)]
    rect: tuple[Unit, Unit, Unit, Unit]
    style: Literal["outline", "highlight"] = "outline"
    note: Annotated[str, Field(max_length=1000)] = ""

    @model_validator(mode="after")
    def check_extent(self):
        x0, y0, x1, y1 = self.rect
        if x1 - x0 < 0.005 or y1 - y0 < 0.005:
            raise ValueError("La región seleccionada es demasiado pequeña.")
        return self


class TemplateBlock(RegionAnnotation):
    text: Annotated[str, Field(min_length=1, max_length=4000)]
    family: Literal["sans", "serif", "mono"] = "sans"
    size: Annotated[float, Field(ge=5, le=96)] = 12
    color: Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")] = "#182532"
    line_height: Annotated[float, Field(ge=1, le=3)] = 1.15
    align: Literal["left", "center", "right"] = "left"
    indent: Annotated[float, Field(ge=0, le=72)] = 0
    paragraph_gap: Annotated[float, Field(ge=0, le=72)] = 4

    @model_validator(mode="after")
    def check_text(self):
        if not self.text.strip() or any(
            not char.isprintable() and char != "\n" for char in self.text
        ):
            raise ValueError("El texto debe contener caracteres imprimibles.")
        return self


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    authorized: bool
    annotations: Annotated[list[RegionAnnotation], Field(max_length=100)]
    blocks: Annotated[list[TemplateBlock], Field(max_length=50)] = Field(default_factory=list)
    template_authorized: bool = False

    @model_validator(mode="after")
    def has_operations(self):
        if not (self.annotations or self.blocks):
            raise ValueError("Añade al menos una anotación o un bloque.")
        return self
