import io

import pymupdf
from PIL import Image, ImageChops


def scan_pdf():
    with pymupdf.open() as source, pymupdf.open() as output:
        page = source.new_page(width=420, height=440)
        page.insert_text(
            (42, 87), "Inicio tramo central final", fontsize=21, color=(0.1, 0.17, 0.24)
        )
        page.insert_text((42, 135), "Muestra de estilo", fontsize=18, fontname="tibo")
        page.draw_rect((35, 160, 360, 196), width=1.3)
        page.draw_line((292, 160), (292, 196))
        page.insert_text((42, 190), "Datos tramo central fin", fontsize=20)
        image = Image.open(io.BytesIO(page.get_pixmap(matrix=pymupdf.Matrix(3, 3)).tobytes()))
        shade = Image.new("L", (image.width, 1))
        shade.putdata([185 + int(70 * abs(x / image.width - 0.4)) for x in range(image.width)])
        shadow = ImageChops.multiply(image, shade.resize(image.size).convert("RGB"))
        for index, bitmap in enumerate([shadow, image, shadow]):
            scan = output.new_page(width=420, height=440)
            stream = io.BytesIO()
            bitmap.save(stream, "PNG" if index == 1 else "JPEG", quality=86)
            scan.insert_image(scan.rect, stream=stream.getvalue())
            if index == 2:
                scan.set_cropbox(pymupdf.Rect(14, 24, 405, 420))
                scan.set_rotation(90)
        return output.tobytes(deflate=True)
