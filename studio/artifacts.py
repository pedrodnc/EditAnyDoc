"""UUID storage, inspection and export for DOCX, images and assembled PDFs."""

import json
from io import BytesIO
from typing import Annotated, Literal
from urllib.parse import unquote
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from PIL import Image
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from . import docx_engine, image_edit
from .assembly import compose
from .export_policy import download_name
from .imaging import IMAGE_TYPES, open_image
from .pdf import MAX_PAGES, PdfError
from .storage import MAX_PDF_BYTES, DocumentStore, pdf_name


def printable(value):
    if any(not char.isprintable() for char in value):
        raise ValueError("Usa texto imprimible en el fragmento.")
    return value


Text = Annotated[str, Field(max_length=4000), AfterValidator(printable)]
EditKey = Annotated[str, Field(pattern=r"^[0-9]{1,6}-[0-9]{1,6}$")]


class DocxExport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    authorized: bool = False
    changes: dict[EditKey, Text] = Field(max_length=100)


class PageSource(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["pdf", "image", "restored"]
    id: UUID
    page: int = Field(1, ge=1, le=MAX_PAGES)
    export_id: UUID | None = None


class Assembly(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pages: list[PageSource] = Field(min_length=1, max_length=MAX_PAGES)
    authorized: bool = False
    reviewed_restoration: bool = False


class Artifacts:
    def __init__(self, store: DocumentStore):
        self.store = store
        self.root = store.root / "artifacts"
        self.exports = self.root / "exports"
        self.export_store = store.export_store or store
        self.export_root = (
            self.export_store.root / "artifacts" if store.export_store else self.exports
        )

    def folder(self, section: str, key: UUID):
        return self.store._checked(self.root / section / key.hex)

    def source(self, section: Literal["docx", "image"], key: UUID):
        folder = self.folder(section, key)
        record = json.loads(self.store._checked(folder / "record.json").read_text("utf-8"))
        path = self.store._checked(folder / "original.bin")
        self.check(path, record)
        return path, record

    def check(self, path, record):
        if not self.store.matches_original(path, record):
            raise HTTPException(409, "El archivo original cambió desde su importación.")

    def receive(self, stage, section, name, mime):
        path = stage / "original.bin"
        key = uuid4()
        record = {
            "id": str(key),
            "name": name,
            "media_type": mime,
            "sha256": self.store.hash_pdf(path),
            "size": path.stat().st_size,
        }
        if section == "docx":
            details = docx_engine.inspect(path)
        else:
            image = open_image(path, alpha=True, media_type=mime)
            details = {"width": image.width, "height": image.height, "alpha": image.mode == "RGBA"}
            record.update(details, pages=1)
        self.store.write_json(stage / "record.json", record)
        destination = self.folder(section, key)
        destination.parent.mkdir(parents=True, exist_ok=True)
        stage.rename(destination)
        return record | details

    def publish(self, data, extension, mime, sources, kind, settings=None):
        key = uuid4()
        record = {
            "id": str(key),
            "name": download_name(extension, key),
            "media_type": mime,
            "sources": sources,
            "kind": kind,
            "settings": settings,
            "download": f"/api/artifacts/exports/{key}",
        }
        self.export_store.create_root()
        with self.export_store.staging() as stage:
            output = stage / "copy.bin"
            output.write_bytes(data)
            record["sha256"] = self.store.hash_pdf(output)
            self.store.write_json(stage / "record.json", record)
            destination = self.export_store._checked(self.export_root / key.hex)
            destination.parent.mkdir(parents=True, exist_ok=True)
            stage.rename(destination)
        return record

    def export_record(self, key: UUID):
        target = self.export_store
        folder = target._checked(self.export_root / key.hex)
        if target is not self.store and not (folder / "record.json").is_file():
            target = self.store
            folder = self.folder("exports", key)
        record = json.loads(target._checked(folder / "record.json").read_text("utf-8"))
        return target._checked(folder / "copy.bin"), record

    def list_exports(self):
        records = []
        roots = [(self.store, self.exports)]
        if self.export_store is not self.store:
            roots.append((self.export_store, self.export_root))
        for target, root in roots:
            for path in root.glob("*/record.json"):
                try:
                    meta = target._checked(path)
                    records.append((meta.stat().st_mtime_ns, json.loads(meta.read_text("utf-8"))))
                except (FileNotFoundError, ValueError):
                    continue
        for target, output, document in self.store.pdf_exports():
            try:
                output = target._checked(output)
                document_id = UUID(hex=document)
                export_id = UUID(hex=output.stem)
                _, original = self.store.document(document_id)
                record = {
                    "id": str(export_id),
                    "kind": "pdf",
                    "name": download_name("pdf", export_id, stem=original["name"][:-4]),
                    "download": f"/api/documents/{document_id}/exports/{export_id}",
                }
                records.append((output.stat().st_mtime_ns, record))
            except (FileNotFoundError, ValueError):
                continue
        records.sort(key=lambda item: item[0], reverse=True)
        return [record for _, record in records[:100]]


def routes(service: Artifacts, restoration, mutation):
    router = APIRouter(prefix="/api/artifacts")
    write = [Depends(mutation)]
    store = service.store

    @router.post("/docx", status_code=201, dependencies=write)
    @router.post("/image", status_code=201, dependencies=write)
    async def upload(request: Request):
        section = request.url.path.rsplit("/", 1)[-1]
        mime = request.headers.get("content-type", "").split(";", 1)[0].lower()
        if mime not in ({docx_engine.MEDIA_TYPE} if section == "docx" else IMAGE_TYPES.values()):
            raise HTTPException(415, "Formato de importación no admitido.")
        try:
            name = unquote(request.headers.get("x-document-name", ""), errors="strict")
            stem, ext = name.rsplit(".", 1)
            pdf_name(stem + ".pdf")
            expected = (
                {"docx"}
                if section == "docx"
                else {
                    "image/jpeg": {"jpg", "jpeg"},
                    "image/png": {"png"},
                    "image/webp": {"webp"},
                    "image/tiff": {"tif", "tiff"},
                }[mime]
            )
            if ext.lower() not in expected:
                raise ValueError
        except ValueError as exc:
            raise PdfError("El nombre debe corresponder al formato seleccionado.") from exc
        with store.staging() as stage:
            size = 0
            with (stage / "original.bin").open("xb") as file:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_PDF_BYTES:
                        raise HTTPException(413, "El límite por archivo es de 50 MiB.")
                    file.write(chunk)
            return await run_in_threadpool(service.receive, stage, section, name, mime)

    @router.get("/docx/{key}")
    def details(key: UUID):
        path, record = service.source("docx", key)
        return record | docx_engine.inspect(path)

    @router.post("/docx/{key}/exports", status_code=201, dependencies=write)
    def export_docx(key: UUID, payload: DocxExport):
        path, record = service.source("docx", key)
        data = docx_engine.export(path, payload.changes)
        service.check(path, record)
        return service.publish(
            data,
            "docx",
            docx_engine.MEDIA_TYPE,
            [record["sha256"]],
            "docx",
            {"changes": payload.changes},
        )

    @router.post("/image/{key}/preview", dependencies=write)
    def preview_image(key: UUID, payload: image_edit.ImageSettings):
        path, _ = service.source("image", key)
        image = image_edit.process(path, payload)
        image.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
        return Response(image_edit.encode(image), media_type="image/png")

    @router.post("/image/{key}/exports", status_code=201, dependencies=write)
    def export_image(key: UUID, payload: image_edit.ImageExport):
        path, record = service.source("image", key)
        data = image_edit.encode(image_edit.process(path, payload), payload.format)
        service.check(path, record)
        return service.publish(
            data,
            image_edit.EXTENSIONS[payload.format],
            IMAGE_TYPES[payload.format],
            [record["sha256"]],
            "image",
            payload.model_dump(exclude={"authorized"}),
        )

    @router.post("/assemble", status_code=201, dependencies=write)
    def assemble(payload: Assembly):
        entries, originals, cache = [], {}, {}
        raster_pixels = 0
        for item in payload.pages:
            identity = (item.kind, item.id, item.export_id)
            if identity not in cache:
                if item.kind == "pdf":
                    path, record = store.document(item.id)
                    service.check(path, record)
                    originals[path] = record
                    if item.export_id:
                        path = store.export_path(path, item.export_id)
                        if not path.is_file():
                            raise FileNotFoundError(path.name)
                        digest = store.hash_pdf(path)
                        originals[path] = {"sha256": digest}
                    else:
                        digest = record["sha256"]
                    source = path
                elif item.kind == "image":
                    path, record = service.source("image", item.id)
                    originals[path] = record
                    digest = record["sha256"]
                    if item.export_id is None:
                        source = open_image(path, alpha=True)
                    else:
                        copy, info = service.export_record(item.export_id)
                        if info["kind"] != "image" or info["sources"] != [digest]:
                            raise PdfError("La copia seleccionada no corresponde a la imagen.")
                        service.check(copy, info)
                        originals[copy] = info
                        with Image.open(copy, formats=list(IMAGE_TYPES)) as image:
                            source = image.copy()
                        digest = info["sha256"]
                elif item.kind == "restored" and item.export_id is None:
                    if not payload.reviewed_restoration:
                        raise HTTPException(403, "Confirma la revisión visual de la restauración.")
                    with restoration.lock:
                        job = restoration.find(item.id)
                        data = restoration.export(job)
                        originals[job.original] = job.record
                        digest = job.record["sha256"]
                    with Image.open(BytesIO(data), formats=["PNG"]) as image:
                        source = image.copy()
                else:
                    raise PdfError("La fuente no admite ese identificador de copia.")
                if isinstance(source, Image.Image):
                    raster_pixels += source.width * source.height
                    if raster_pixels > 60_000_000:
                        raise PdfError("Las imágenes de la composición superan 60 MP distintos.")
                cache[identity] = source, digest
            source, digest = cache[identity]
            if item.kind != "pdf" and item.page != 1:
                raise IndexError(item.page)
            entries.append((item.kind, source, digest, item.page))
        data = compose(entries)
        for path, record in originals.items():
            service.check(path, record)
        return service.publish(
            data,
            "pdf",
            "application/pdf",
            [entry[2] for entry in entries],
            "assembly",
            {"pages": [item.model_dump(mode="json") for item in payload.pages]},
        )

    @router.get("/exports")
    def exports():
        return service.list_exports()

    @router.get("/exports/{key}")
    def download(key: UUID):
        path, record = service.export_record(key)
        return FileResponse(
            path,
            media_type=record["media_type"],
            filename=record["name"],
        )

    return router
