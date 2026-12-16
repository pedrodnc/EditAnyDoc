from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

DocumentKind = Literal["native", "scanned", "ocr_layer", "mixed", "unknown"]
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
    family: Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,31}$")] = "sans"
    bold: bool = False
    italic: bool = False
    paragraph_break: Literal["newline", "blank_line"] = "newline"
    size: Annotated[float, Field(ge=5, le=96)] = 12
    color: Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")] = "#182532"
    line_height: Annotated[float, Field(ge=1, le=3)] = 1.15
    align: Literal["left", "center", "right", "justify"] = "left"
    indent: Annotated[float, Field(ge=0, le=72)] = 0
    paragraph_gap: Annotated[float, Field(ge=0, le=72)] = 4

    @model_validator(mode="after")
    def check_text(self):
        if not self.text.strip() or any(
            not char.isprintable() and char != "\n" for char in self.text
        ):
            raise ValueError("El texto debe contener caracteres imprimibles.")
        return self


class Keep(BaseModel):
    start: StrictInt
    end: StrictInt


class Insert(BaseModel):
    text: Annotated[str, Field(max_length=12000)]


class Adjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample: int | None = None
    family: Annotated[str | None, Field(default=None, max_length=32)] = None
    variant: int | None = Field(default=None, ge=0, le=3)
    size: float | None = Field(default=None, ge=1, le=144)
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    baseline: float = Field(default=0, ge=-24, le=24)
    left: float = Field(default=0, ge=-24, le=24)
    right: float = Field(default=0, ge=-24, le=24)
    # keep: the tail keeps its position; close: recompose the line; auto: only when needed.
    flow: Literal["keep", "close", "auto"] = "auto"


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    adjustments: Annotated[dict[str, Adjustment], Field(max_length=256)] = Field(
        default_factory=dict
    )
    pieces: Annotated[list[Keep | Insert], Field(max_length=512)]
    joinNext: bool = False  # noqa: N815 - the draft schema is camelCase on the wire.


class Addition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Annotated[str, Field(min_length=1, max_length=64)]
    point: tuple[Unit, Unit]
    text: Annotated[str, Field(max_length=12000)]


class EditArea(BaseModel):
    """A confirmed physical region in the OCR reading coordinate space."""

    model_config = ConfigDict(extra="forbid")
    id: Annotated[str, Field(min_length=1, max_length=64)]
    rect: tuple[Unit, Unit, Unit, Unit]
    action: Literal["replace", "add"]
    text: Annotated[str, Field(max_length=4000)] = ""
    sample: Annotated[int | None, Field(ge=0)] = None
    style: Adjustment = Field(default_factory=Adjustment)
    leading: Annotated[float | None, Field(ge=3, le=180)] = None
    align: Literal["left", "center", "right", "justify"] | None = None
    background: str | None = None

    @model_validator(mode="after")
    def check_area(self):
        x0, y0, x1, y1 = self.rect
        if x1 - x0 < 0.005 or y1 - y0 < 0.005:
            raise ValueError("El área de edición es demasiado pequeña.")
        if any(not char.isprintable() and char != "\n" for char in self.text):
            raise ValueError("El texto debe contener caracteres imprimibles.")
        if self.action == "add" and not self.text.strip():
            raise ValueError("Escribe el párrafo que quieres añadir.")
        if self.background is not None:
            from uuid import UUID

            UUID(self.background)
        return self


class PageDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str
    language: Literal["es", "en"]
    lines: Annotated[dict[int, Change], Field(max_length=128)] = Field(default_factory=dict)
    additions: Annotated[list[Addition], Field(max_length=40)] = Field(default_factory=list)
    areas: Annotated[list[EditArea], Field(max_length=40)] = Field(default_factory=list)
    method: Literal["auto", "localized", "page", "text"] = "auto"


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    authorized: bool = False  # Accepted for clients using the old contract.
    annotations: Annotated[list[RegionAnnotation], Field(max_length=100)] = Field(
        default_factory=list
    )
    blocks: Annotated[list[TemplateBlock], Field(max_length=50)] = Field(default_factory=list)
    template_authorized: bool = False
    direct_text: Annotated[dict[int, PageDraft], Field(max_length=40)] = Field(default_factory=dict)
