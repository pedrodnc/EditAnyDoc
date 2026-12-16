import pymupdf

from .fixtures_phase8 import HEIGHT, WIDTH

LEFT = ["Primer texto de prueba", "Segunda línea de prueba", "Tercera línea de prueba"]
RIGHT = ["Registro de la derecha", "Segundo renglón derecho", "Tercer renglón derecho"]


def interaction_pdf():
    with pymupdf.open() as source, pymupdf.open() as output:
        page = source.new_page(width=WIDTH, height=HEIGHT)
        for index, (left, right) in enumerate(zip(LEFT, RIGHT, strict=True)):
            y = 75 + index * 21
            page.insert_text((37, y), left, fontsize=14)
            page.insert_text((231, y), right, fontsize=14)
        for y in (335, 369, 403):
            page.draw_line((37, y), (385, y), width=1.1)
        for x in (37, 210, 385):
            page.draw_line((x, 335), (x, 403), width=1.1)
        page.insert_text((47, 357), "Unidades 41", fontsize=13)
        page.insert_text((218, 357), "Sector norte", fontsize=13)
        page.insert_text((47, 392), "Unidades 32", fontsize=13)
        page.insert_text((218, 392), "Sector sur", fontsize=13)
        raster = page.get_pixmap(dpi=180).tobytes("png")
        for index in range(3):
            scan = output.new_page(width=WIDTH, height=HEIGHT)
            scan.insert_image(scan.rect, stream=raster)
            if index == 1:
                scan.set_cropbox(pymupdf.Rect(10, 20, WIDTH - 10, HEIGHT - 15))
                scan.set_rotation(90)
            if index == 2:
                scan.insert_text((37, 490), "Texto vectorial visible", fontsize=14)
                scan.insert_text((37, 75), "Capa OCR interferente", fontsize=14, render_mode=3)
        return output.tobytes(deflate=True)
