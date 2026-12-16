import pymupdf

WIDTH, HEIGHT = 420, 595
SPANISH = ["ATLAS DE LUZ", "Ficha sintética: ÁGUILA y cañón"]
ENGLISH = ["AURORA ATLAS", "Synthetic Inventory Sheet"]
BODY = (
    "Águila, pingüino y cañón. «Edición útil», con viñetas • y 24 €. Este párrafo se ajusta "
    "dentro de un bloque de texto que conserva el plano, las líneas y las celdas."
    "\nSalto manual.\n\nSegundo párrafo: ¿qué cambió? ¡Sólo el texto!"
)
EDIT_RECT = (0.09, 0.22, 0.71, 0.51)


def scan(dpi=144, *, english=False):
    with pymupdf.open() as doc:
        page = doc.new_page(width=WIDTH, height=HEIGHT)
        lines = ENGLISH if english else SPANISH
        page.insert_text((42, 75), lines[0], fontsize=24)
        page.insert_text((42, 110), lines[1], fontsize=16)
        page.draw_rect((42, 150, 378, 380), color=(0.2, 0.6, 0.5), width=3)
        return page.get_pixmap(dpi=dpi).tobytes("png")


def evaluation_pdf():
    with pymupdf.open() as doc:
        page = doc.new_page(width=WIDTH, height=HEIGHT)
        page.draw_rect((0, 0, WIDTH, HEIGHT), fill=(0.96, 0.97, 0.94), width=0)
        page.insert_text((38, 51), "CUADERNO DE CARTOGRAFÍA", fontname="hebo", fontsize=18)
        page.insert_text((38, 155), "Marcador del cuerpo", fontsize=10)
        page.draw_rect((310, 120, 384, 280), color=(0.13, 0.37, 0.32), width=1.5)
        for y in (330, 355, 380):
            page.draw_line((38, y), (385, y), color=(0.36, 0.47, 0.48))
        page.draw_line((210, 330), (210, 380))
        page.insert_text((44, 347), "Registro", fontname="tiro")
        page.insert_text((216, 347), "41 unidades", fontname="cour")
        page.insert_text((44, 372), "Sector ficticio", fontname="tiro")
        page.insert_text((216, 372), "Norte", fontname="cour")
        page.insert_text((38, 562), "Taller ficticio · página 1", fontname="heit", fontsize=9)

        page = doc.new_page(width=WIDTH, height=HEIGHT)
        page.insert_image(page.rect, stream=scan(96))

        page = doc.new_page(width=WIDTH, height=HEIGHT)
        page.insert_image(page.rect, stream=scan(240))
        page.insert_text((42, 75), SPANISH[0], fontsize=24, render_mode=3)
        page.insert_text((42, 110), SPANISH[1], fontsize=16, render_mode=3)

        page = doc.new_page(width=WIDTH, height=HEIGHT)
        page.insert_image((0, 0, WIDTH, 410), stream=scan(144, english=True), keep_proportion=False)
        page.insert_text((42, 52), ENGLISH[0], fontsize=17, render_mode=3)
        page.insert_text((38, 458), "Texto vectorial junto al escaneo", fontsize=12)

        page = doc.new_page(width=WIDTH, height=HEIGHT)
        page.insert_image(page.rect, stream=scan(144, english=True))
        return doc.tobytes(deflate=True)
