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


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    authorized: bool
    annotations: Annotated[list[RegionAnnotation], Field(min_length=1, max_length=100)]
