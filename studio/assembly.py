"""Build a PDF from an explicitly ordered list of local pages."""

from contextlib import ExitStack
from io import BytesIO

import pymupdf

from .export_policy import pdf_provenance
from .imaging import flatten
from .pdf import MAX_PAGES, PDF_LOCK, PdfError, on_page

MAX_OUTPUT_BYTES = 100 * 1024**2


def compose(entries):
    with PDF_LOCK, ExitStack() as stack:
        output = stack.enter_context(pymupdf.open())
        documents = {}
        manifest = []
        for kind, source, digest, page_number in entries:
            if kind == "pdf":
                if source not in documents:
                    doc = stack.enter_context(pymupdf.open(source))
                    if not doc.is_pdf or doc.needs_pass or doc.is_encrypted:
                        raise PdfError("La fuente debe ser un PDF sin contraseña.")
                    doc.bake(annots=True, widgets=True)
                    documents[source] = doc
                doc = documents[source]
                on_page(doc, page_number)
                output.insert_pdf(
                    doc,
                    from_page=page_number - 1,
                    to_page=page_number - 1,
                    links=False,
                    annots=False,
                    widgets=False,
                )
            else:
                image = flatten(source)
                width, height = image.size
                scale = min(1, 1200 / max(width, height))
                page = output.new_page(width=max(20, width * scale), height=max(20, height * scale))
                buffer = BytesIO()
                image.save(buffer, format="PNG")
                page.insert_image(page.rect, stream=buffer.getvalue())
            manifest.append(f"{kind}:{digest}:{page_number}")
        if not 1 <= output.page_count <= MAX_PAGES:
            raise PdfError(f"La copia debe tener de 1 a {MAX_PAGES} páginas.")
        pdf_provenance(output, {"pages": manifest})
        result = output.tobytes(garbage=4, deflate=True)
    if len(result) > MAX_OUTPUT_BYTES:
        raise PdfError("La copia PDF supera 100 MiB.")
    return result
