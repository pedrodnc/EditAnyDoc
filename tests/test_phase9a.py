import pymupdf
import pytest

from studio.ocr import ENGINE, OcrService
from studio.ocr_layout import document_layout, rotated_point, rotated_rect
from studio.pdf import ocr_page
from studio.storage import DocumentStore
from tests.fixtures_phase9a import interaction_pdf


def region(text, rect, words=None):
    return {"text": text, "rect": rect, "words": words or []}


def test_reading_order_joins_lines_by_column_and_keeps_legacy_indices():
    regions = [
        region("Nota aislada", [0.1, 0.6, 0.8, 0.63]),
        region("Derecha dos", [0.56, 0.14, 0.82, 0.17]),
        region("Izquierda uno", [0.08, 0.1, 0.33, 0.13]),
        region("Derecha uno", [0.55, 0.1, 0.87, 0.13]),
        region("Izquierda dos", [0.08, 0.14, 0.36, 0.17]),
    ]
    layout = document_layout(regions)
    assert [item["paragraphs"] for item in layout["regions"]] == [[[2, 4]], [[3, 1]], [[0]]]
    assert [item["index"] for item in layout["lines"]] == list(range(5))
    assert document_layout(regions)["id"] == layout["id"]
    assert document_layout(regions, 90)["id"] != layout["id"]


def test_word_positions_distinguish_ocr_coordinates_and_interpolation():
    words = document_layout(
        [region("ñé €", [0.1, 0.2, 0.5, 0.25], [{"text": "ñé", "rect": [0.1, 0.2, 0.3, 0.25]}])]
    )["lines"][0]["words"]
    assert words[0] == {"range": [0, 2], "rect": [0.1, 0.2, 0.3, 0.25], "geometry": "ocr"}
    assert words[1] == {"range": [3, 4], "rect": [0.4, 0.2, 0.5, 0.25], "geometry": "estimated"}


def test_ruled_table_reads_cells_by_row_and_keeps_protection():
    regions = [
        region("Fila dos B", [0.55, 0.55, 0.8, 0.58]),
        region("Fila uno B", [0.55, 0.43, 0.8, 0.46]),
        region("Fila dos A", [0.1, 0.55, 0.35, 0.58]),
        region("Fila uno A", [0.1, 0.43, 0.35, 0.46]),
        region("Nota", [0.1, 0.8, 0.35, 0.83]),
    ]
    tables = [{"rect": [0.05, 0.4, 0.9, 0.6], "rules": [[0.05, 0.49, 0.9, 0.51]]}]
    layout = document_layout(regions, tables=tables, protected=[[0.4, 0.9, 0.6, 0.95]])
    assert [item["paragraphs"] for item in layout["regions"]] == [[[3], [1], [2], [0]], [[4]]]
    assert layout["tables"] == tables
    assert layout["protected"] == [[0.4, 0.9, 0.6, 0.95]]


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_normalized_rotation_round_trip(rotation):
    point = (0.25, 0.625)
    assert rotated_point(*rotated_point(*point, rotation), -rotation % 360) == point
    rect = [0.125, 0.25, 0.5, 0.75]
    assert rotated_rect(rotated_rect(rect, rotation), -rotation % 360) == rect


def test_pdf_crop_uses_displayed_extent_with_raster_upright(tmp_path):
    path = tmp_path / "scanned.pdf"
    path.write_bytes(interaction_pdf())
    raster, rotation, _ = ocr_page(path, 2)
    assert rotation == 90
    assert raster.height > raster.width
    with pymupdf.open(path) as doc:
        page = doc[1]
        assert page.rect.width > page.rect.height
        assert raster.height / raster.width == pytest.approx(
            page.rect.width / page.rect.height, abs=0.005
        )


def test_reuses_old_unrotated_ocr_and_pins_geometry_to_original(tmp_path):
    path = tmp_path / "original.pdf"
    path.write_bytes(interaction_pdf())
    store = DocumentStore(tmp_path)
    service = OcrService(store)
    digest = "f" * 64
    old = {"engine": ENGINE, "regions": [region("Una línea", [0.2, 0.2, 0.3, 0.3])]}
    for page in (1, 2):
        store.write_json(service.cache_path(path, digest, page, "es"), old)
    cached = service.cached(path, digest, 1, "es", allow_legacy=False)
    assert cached["cached"] and cached["layout"]["rotation"] == 0
    assert cached["layout"]["lines"][0]["words"][0]["geometry"] == "estimated"
    assert service.cached(path, digest, 2, "es", allow_legacy=False) is None
    assert "layout" not in service.cached(path, digest, 2, "es")
