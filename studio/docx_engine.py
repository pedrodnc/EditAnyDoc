"""Inspect DOCX and change individual runs while retaining unrelated package parts."""

from io import BytesIO
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile
from zlib import error as ZlibError

from docx import Document
from docx.exceptions import InvalidXmlError
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.ns import qn
from docx.table import Table, _Cell
from lxml import etree

from .pdf import PdfError

MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MAIN = "word/document.xml"
UNSUPPORTED = {
    "ins": "Control de cambios",
    "del": "Control de cambios",
    "moveFrom": "Control de cambios",
    "moveTo": "Control de cambios",
    "fldSimple": "Campos de Word",
    "fldChar": "Campos de Word",
    "sdt": "Controles de contenido",
    "txbxContent": "Cuadros de texto",
    "footnoteReference": "Notas a pie de página",
    "endnoteReference": "Notas al final",
    "altChunk": "Contenido alternativo",
    "oMath": "Ecuaciones",
    "object": "Objetos incrustados",
    "commentRangeStart": "Comentarios",
    "numPr": "Listas y numeración",
    "hyperlink": "Hipervínculos",
    "tbl": "Tablas anidadas",
    "gridSpan": "Celdas combinadas",
    "vMerge": "Celdas combinadas",
}
BLOCKING = {
    "ins",
    "del",
    "moveFrom",
    "moveTo",
    "fldSimple",
    "fldChar",
    "sdt",
    "altChunk",
    "object",
    "commentRangeStart",
}


def validate_package(path: Path):
    with ZipFile(path) as package:
        members = package.infolist()
        names = {entry.filename for entry in members}
        if (
            len(members) > 1600
            or len(names) != len(members)
            or sum(entry.file_size for entry in members) > 100 * 1024**2
            or not {MAIN, "[Content_Types].xml", "_rels/.rels"} <= names
        ):
            raise PdfError("El paquete DOCX supera los límites o está incompleto.")
        for entry in members:
            name = entry.filename
            parts = PurePosixPath(name).parts
            if (
                name.startswith(("/", "\\"))
                or "\\" in name
                or ":" in name
                or ".." in parts
                or entry.flag_bits & 1
                or name.lower().startswith(("_xmlsignatures/", "word/embeddings/", "word/activex/"))
                or "vbaproject" in name.lower()
            ):
                raise PdfError("El DOCX contiene partes protegidas o no admitidas.")
            if not name.lower().endswith((".xml", ".rels")):
                continue
            if entry.file_size > 8 * 1024**2:
                raise PdfError("Una parte XML del DOCX supera el límite.")
            root = etree.fromstring(
                package.read(entry), etree.XMLParser(resolve_entities=False, no_network=True)
            )
            if root.getroottree().docinfo.doctype:
                raise PdfError("El DOCX contiene declaraciones XML no admitidas.")
            if name.endswith(".rels"):
                for link in root:
                    kind = link.get("Type", "").rsplit("/", 1)[-1]
                    if (link.get("TargetMode") == "External" and kind != "hyperlink") or kind in {
                        "vbaProject",
                        "oleObject",
                        "package",
                        "control",
                        "aFChunk",
                        "signature",
                    }:
                        raise PdfError("El DOCX contiene contenido activo o vinculado.")
            if name == "[Content_Types].xml" and not any(
                entry.get("PartName") == "/" + MAIN
                and entry.get("ContentType") == MEDIA_TYPE + ".main+xml"
                for entry in root
            ):
                raise PdfError("Usa un documento DOCX estándar.")


def open_docx(path: Path):
    try:
        validate_package(path)
        doc = Document(path)
        if str(doc.part.partname) != "/" + MAIN or doc.element.body is None:
            raise PdfError("El DOCX no contiene un cuerpo de documento válido.")
        return doc
    except (
        BadZipFile,
        EOFError,
        ZlibError,
        PackageNotFoundError,
        etree.LxmlError,
        ValueError,
        KeyError,
        TypeError,
        RuntimeError,
        NotImplementedError,
    ) as exc:
        if isinstance(exc, PdfError):
            raise
        raise PdfError("El archivo no contiene un DOCX válido y compatible.") from exc


def features(document):
    flags = set()
    for part in document.part.package.parts:
        name = str(part.partname)
        if name != "/" + MAIN and not name.startswith(("/word/header", "/word/footer")):
            continue
        if not hasattr(part, "element"):
            continue
        for node in part.element.iter():
            if not isinstance(node.tag, str):
                continue
            name = node.tag.rsplit("}", 1)[-1]
            if name == "tbl" and not any(
                parent.tag == qn("w:tbl") for parent in node.iterancestors()
            ):
                continue
            if name in UNSUPPORTED:
                flags.add(name)
    return flags


def typography(font):
    color = font.color.rgb
    return {
        "font": font.name,
        "size_pt": font.size.pt if font.size is not None else None,
        "bold": font.bold,
        "italic": font.italic,
        "underline": bool(font.underline) if font.underline is not None else None,
        "color": str(color) if color is not None else None,
    }


def edit_targets(document, flags):
    if flags & BLOCKING or document.settings.element.find(qn("w:documentProtection")) is not None:
        return {}
    targets = {}
    for p_index, paragraph in enumerate(document.paragraphs):
        for r_index, run in enumerate(paragraph.runs):
            if 0 < len(run.text) <= 4000 and all(
                child.tag in {qn("w:t"), qn("w:rPr")} for child in run.element
            ):
                targets[f"{p_index}-{r_index}"] = run
    return targets


def inspect(path: Path):
    doc = open_docx(path)
    try:
        return inspect_structure(doc)
    except (InvalidXmlError, AttributeError, KeyError, TypeError, ValueError) as exc:
        raise PdfError("La estructura de Word contiene propiedades no válidas.") from exc


def inspect_structure(doc):
    flags = features(doc)
    targets = edit_targets(doc, flags)
    blocks = []
    p_index = 0
    budget = 120_000
    for block in doc.iter_inner_content():
        if isinstance(block, Table):
            rows = []
            for row in block.rows[:30]:
                cells = [_Cell(cell, block).text[:1000] for cell in row._tr.tc_lst[:20]]
                budget -= sum(map(len, cells))
                rows.append(cells)
                if budget <= 0:
                    break
            blocks.append(
                {
                    "kind": "table",
                    "rows": rows,
                    "style": block.style.name,
                    "limited": len(block.rows) > 30 or block._column_count > 20,
                }
            )
        else:
            runs = [
                {
                    "id": key if key in targets else None,
                    "text": run.text[:4000],
                    **typography(run.font),
                    "style": run.style.name,
                }
                for index, run in enumerate(block.runs[:100])
                if (key := f"{p_index}-{index}")
            ]
            budget -= sum(len(run["text"]) for run in runs)
            blocks.append(
                {
                    "kind": "paragraph",
                    "text": block.text[:8000],
                    "style": block.style.name,
                    "runs": runs,
                }
            )
            p_index += 1
        if budget <= 0 or len(blocks) == 500:
            break
    styles = [
        {"name": style.name, "type": style.type.name, **typography(style.font)}
        for style in doc.styles
        if hasattr(style, "font")
    ][:300]
    limitations = {UNSUPPORTED[tag] for tag in flags}
    if doc.settings.element.find(qn("w:documentProtection")) is not None:
        limitations.add("Protección de edición de Word")
    return {
        "blocks": blocks,
        "styles": styles,
        "sections": len(doc.sections),
        "images": sum(
            1
            for rel in doc.part.package.parts
            if str(rel.partname).startswith("/word/media/")
            and rel.content_type.startswith("image/")
        ),
        "limitations": sorted(limitations),
        "limited": budget <= 0 or len(blocks) == 500,
    }


def export(path: Path, changes: dict[str, str]):
    doc = open_docx(path)
    targets = edit_targets(doc, features(doc))
    if not changes or changes.keys() - targets.keys():
        raise PdfError("Selecciona texto editable del cuerpo del documento.")
    for key, text in changes.items():
        targets[key].text = text
    # Keep every other OPC part byte-for-byte, including headers, images and relationships.
    output = BytesIO()
    with ZipFile(path) as original, ZipFile(output, "w", ZIP_DEFLATED) as copy:
        for member in original.infolist():
            data = (
                etree.tostring(doc.element, encoding="UTF-8")
                if member.filename == MAIN
                else (original.read(member))
            )
            copy.writestr(member.filename, data)
    return output.getvalue()
