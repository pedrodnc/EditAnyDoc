from io import BytesIO

import pymupdf

TITLE = "Archivo Boreal - Inventario ficticio"
BODY = "Lote sintetico N-027. Material didactico."


def _raster_example(english=False):
    with pymupdf.open() as raster:
        page = raster.new_page(width=420, height=595)
        page.insert_text((42, 75), "AURORA ATLAS" if english else "ATLAS DE LUZ", fontsize=24)
        page.insert_text(
            (42, 110),
            "Synthetic Inventory Sheet" if english else "Ficha sintética: ÁGUILA y cañón",
            fontsize=16,
        )
        page.draw_rect((42, 150, 378, 380), color=(0.2, 0.6, 0.5), width=3)
        return page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5)).tobytes("png")


def sample_pdf(*pages: str, password: bool = False) -> bytes:
    with pymupdf.open() as doc:
        for kind in pages:
            page = doc.new_page(width=420, height=595)
            if kind in {"scanned", "scanned-en", "layered"}:
                page.insert_image(page.rect, stream=_raster_example(kind == "scanned-en"))
            if kind in {"native", "rotated", "layered"}:
                page.insert_text((42, 96), TITLE, fontsize=18)
                page.insert_text((42, 128), BODY, fontsize=11)
                page.draw_line((42, 149), (375, 149), color=(0.04, 0.45, 0.42), width=2)
                page.insert_text((42, 188), "Ubicacion ficticia: Estacion Linar", fontsize=12)
            if kind == "rotated":
                page.set_rotation(90)
        doc.set_metadata({"title": TITLE, "author": "Taller Ficticio del Norte"})
        out = BytesIO()
        if password:
            doc.save(
                out,
                encryption=pymupdf.PDF_ENCRYPT_AES_256,
                owner_pw="synthetic_owner",
                user_pw="synthetic_reader",
            )
        else:
            doc.save(out)
        return out.getvalue()
