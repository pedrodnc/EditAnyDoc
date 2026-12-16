import hashlib
import os
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import unquote
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from .artifacts import Artifacts
from .artifacts import routes as artifact_routes
from .comfy import ComfyError
from .config import ROOT, load_settings
from .contracts import ExportRequest
from .document_ai import AreaAiRequest, DocumentAI
from .export_policy import download_name
from .fonts import font_catalog
from .localized import Preview, preview
from .ocr import OCR_LOCK, OcrError, OcrService
from .pdf import PdfError, inspect_document, inspect_page, render_page
from .resources import GpuCoordinator, managed_listener
from .restoration import RestorationService
from .restoration import routes as restoration_routes
from .services import ServiceError, Services
from .storage import MAX_PDF_BYTES, DocumentStore, pdf_name
from .template import checked_copy
from .visual import VisualService
from .visual import routes as visual_routes


def local_mutation(request: Request):
    # A browser from an unrelated origin cannot send this header without CORS approval.
    if request.headers.get("x-document-studio") != "1":
        raise HTTPException(403, "Solicitud local no reconocida.")


def create_app(
    work_dir: Path | None = None,
    *,
    comfy_client=None,
    comfy_runtime=None,
    settings=None,
    frontend_dist=None,
    managed=False,
) -> FastAPI:
    if work_dir is None and settings is None:
        settings = load_settings()
    store = DocumentStore(work_dir or settings.work_dir, settings.export_dir if settings else None)
    services = Services(settings) if settings else None
    ocr = OcrService(store, settings=settings)
    artifacts = Artifacts(store)
    gpu = GpuCoordinator()
    visual = VisualService(
        store,
        comfy_client,
        comfy_runtime or (settings.comfy_runtime if settings else None),
        gpu=gpu,
        artifacts=artifacts,
        services=services if comfy_runtime is None else None,
    )
    restoration = RestorationService(
        store,
        ocr,
        gpu=gpu,
        visual=visual,
        artifacts=artifacts,
        settings=settings,
    )
    document_ai = DocumentAI(store, ocr, visual)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        store.create_root()
        if store.export_store:
            store.export_store.create_root()
        visual.initialize()
        try:
            yield
        finally:
            await run_in_threadpool(restoration.close)
            await run_in_threadpool(visual.close)
            if managed and services:
                await run_in_threadpool(services.stop, "comfyui")

    app = FastAPI(title="Local Document Studio", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def private_responses(request: Request, call_next: Callable):
        length = request.headers.get("content-length")
        if length and length.isdecimal():
            limit = (
                MAX_PDF_BYTES
                if request.url.path
                in {
                    "/api/documents",
                    "/api/restoration/images",
                    "/api/visual/images",
                    "/api/artifacts/docx",
                    "/api/artifacts/image",
                }
                else 512 * 1024
            )
            if int(length) > limit:
                return JSONResponse({"detail": "La solicitud supera el tamaño permitido."}, 413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        return response

    @app.exception_handler(PdfError)
    async def bad_pdf(_request: Request, exc: PdfError):
        return JSONResponse({"detail": str(exc)}, 422)

    @app.exception_handler(OcrError)
    async def ocr_error(_request: Request, exc: OcrError):
        return JSONResponse({"detail": str(exc)}, exc.status)

    @app.exception_handler(IndexError)
    async def missing_page(_request: Request, _exc: IndexError):
        return JSONResponse({"detail": "La página no existe."}, 404)

    @app.exception_handler(FileNotFoundError)
    async def missing_file(_request: Request, _exc: FileNotFoundError):
        return JSONResponse({"detail": "El archivo solicitado no existe."}, 404)

    @app.exception_handler(ComfyError)
    async def comfy_error(_request: Request, exc: ComfyError):
        status = {"source_changed": 409, "unavailable": 503}.get(exc.code, 502)
        return JSONResponse({"detail": str(exc), "code": exc.code}, status)

    app.include_router(restoration_routes(restoration, local_mutation))
    app.include_router(visual_routes(visual, local_mutation))

    app.include_router(artifact_routes(artifacts, restoration, local_mutation))

    @app.get("/api/document-fonts")
    def document_fonts():
        return font_catalog()

    @app.get("/api/resources")
    def resources():
        pid = (
            services.listener("comfyui", settings.comfy_port)
            if services
            else managed_listener(visual.runtime, visual.client.port)
        )
        status = visual.availability()
        return gpu.snapshot(pid) | {
            "comfyui_ready": status["ready"],
            "restoration": restoration.engines(),
            "ocr_ready": ocr.available(),
        }

    @app.get("/api/runtime")
    def runtime_status():
        return {
            "ocr": OCR_LOCK.locked(),
            "restoration": bool(restoration.thread and restoration.thread.is_alive()),
            "visual": visual.active is not None,
            "gpu_owner": gpu.owner,
            "comfy_on_demand": bool(managed and settings and settings.comfy_on_demand),
            "engines": {
                "OCR": ocr.available(),
                **{
                    ("SwinIR" if item["id"] == "swinir" else "OpenCV"): item["available"]
                    for item in restoration.engines()
                },
            },
        }

    if managed and settings and settings.comfy_on_demand:

        @app.post("/api/runtime/comfyui", dependencies=[Depends(local_mutation)])
        def start_comfyui():
            gpu.reserve("comfyui")
            try:
                return services.start("comfyui")
            except ServiceError as exc:
                raise HTTPException(503, str(exc)) from exc
            finally:
                gpu.release("comfyui")

        @app.delete("/api/runtime/comfyui", dependencies=[Depends(local_mutation)])
        def cancel_comfyui_start():
            services.cancel_start("comfyui")
            return {"status": "ok"}

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.post("/api/documents", status_code=201, dependencies=[Depends(local_mutation)])
    async def import_document(request: Request):
        if request.headers.get("content-type", "").split(";", 1)[0] != "application/pdf":
            raise HTTPException(415, "Envía el archivo como application/pdf.")
        try:
            name = pdf_name(unquote(request.headers.get("x-document-name", ""), errors="strict"))
        except (ValueError, UnicodeError) as exc:
            raise HTTPException(422, "Nombre de archivo PDF inválido.") from exc
        with store.staging() as stage:
            path = stage / "original.pdf"
            digest = hashlib.sha256()
            size = 0
            with path.open("xb") as file:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_PDF_BYTES:
                        raise HTTPException(413, "El límite por PDF es de 50 MiB.")
                    digest.update(chunk)
                    file.write(chunk)
            with path.open("rb") as file:
                if not file.read(5).startswith(b"%PDF-"):
                    raise PdfError("El archivo no contiene una cabecera PDF válida.")
            info = await run_in_threadpool(inspect_document, path)
            record = store.publish(
                stage, name, info["kind"], info["pages"], size, digest.hexdigest()
            )
        return record | info

    @app.get("/api/documents/{doc_id}")
    def details(doc_id: UUID):
        path, record = store.document(doc_id)
        return record | inspect_document(path)

    @app.get("/api/documents/{doc_id}/original")
    def original(doc_id: UUID):
        path, _ = store.document(doc_id)
        return FileResponse(path, media_type="application/pdf")

    @app.get("/api/documents/{doc_id}/pages/{number}")
    def page_details(doc_id: UUID, number: int):
        path, _ = store.document(doc_id)
        return inspect_page(path, number)

    @app.get("/api/documents/{doc_id}/pages/{number}/preview")
    def page_preview(
        doc_id: UUID, number: int, width: Annotated[int, Query(ge=100, le=1600)] = 900
    ):
        path, _ = store.document(doc_id)
        raster = render_page(path, number, width)
        return Response(raster.png, media_type="image/png")

    def ocr_source(doc_id: UUID, export_id: UUID | None):
        original, record = store.document(doc_id)
        if not store.matches_original(original, record):
            raise HTTPException(409, "El archivo original cambió desde su importación.")
        if export_id is None:
            return original, record
        copy = store.export_path(original, export_id)
        return copy, record | {"sha256": store.hash_pdf(copy)}

    @app.post("/api/documents/{doc_id}/pages/{number}/ocr", dependencies=[Depends(local_mutation)])
    def recognize_page(
        doc_id: UUID, number: int, language: Literal["es", "en"], export_id: UUID | None = None
    ):
        path, record = ocr_source(doc_id, export_id)
        return ocr.process(path, record, number, language)

    @app.post(
        "/api/documents/{doc_id}/pages/{number}/localized", dependencies=[Depends(local_mutation)]
    )
    def localized(doc_id: UUID, number: int, draft: Preview):
        path, record = ocr_source(doc_id, None)
        if not 1 <= number <= record["pages"]:
            raise IndexError(number)
        return preview(ocr, path, record, number, draft, document_ai.background)

    @app.post(
        "/api/documents/{doc_id}/pages/{number}/area-ai",
        status_code=202,
        dependencies=[Depends(local_mutation)],
    )
    def start_area_ai(doc_id: UUID, number: int, payload: AreaAiRequest):
        path, record = ocr_source(doc_id, None)
        if not 1 <= number <= record["pages"]:
            raise IndexError(number)
        if managed and settings and settings.comfy_on_demand and not visual.client.managed():
            start_comfyui()
        return document_ai.start(path, record, number, payload)

    @app.get("/api/documents/{doc_id}/pages/{number}/area-ai/{key}")
    def area_ai_status(doc_id: UUID, number: int, key: UUID):
        return document_ai.status(document_ai.record(key, doc_id, number))

    @app.delete(
        "/api/documents/{doc_id}/pages/{number}/area-ai/{key}",
        dependencies=[Depends(local_mutation)],
    )
    def cancel_area_ai(doc_id: UUID, number: int, key: UUID):
        document_ai.record(key, doc_id, number)
        return document_ai.status(visual.cancel(key))

    @app.get("/api/documents/{doc_id}/pages/{number}/area-ai/{key}/{version}")
    def area_ai_image(doc_id: UUID, number: int, key: UUID, version: Literal["before", "after"]):
        record = document_ai.record(key, doc_id, number)
        return Response(document_ai.image(record, version), media_type="image/png")

    @app.get("/api/documents/{doc_id}/pages/{number}/ocr")
    def cached_ocr(
        doc_id: UUID, number: int, language: Literal["es", "en"], export_id: UUID | None = None
    ):
        path, record = ocr_source(doc_id, export_id)
        if not 1 <= number <= record["pages"]:
            raise IndexError(number)
        return ocr.cached(path, record["sha256"], number, language)

    @app.get("/api/artifacts/image/{image_id}")
    def image_details(image_id: UUID):
        _, record = artifacts.source("image", image_id)
        return record

    @app.get("/api/artifacts/image/{image_id}/ocr")
    @app.post("/api/artifacts/image/{image_id}/ocr", dependencies=[Depends(local_mutation)])
    def image_ocr(request: Request, image_id: UUID, language: Literal["es", "en"]):
        path, record = artifacts.source("image", image_id)
        if request.method == "POST":
            return ocr.process(path, record | {"pages": 1}, 1, language, image=True)
        return ocr.cached(path, record["sha256"], 1, language)

    def verify_request(doc_id: UUID, payload: ExportRequest):
        original, record = store.document(doc_id)
        if any(
            operation.page > record["pages"] for operation in payload.annotations + payload.blocks
        ):
            raise HTTPException(422, "Una operación referencia una página inexistente.")
        if any(not 1 <= number <= record["pages"] for number in payload.direct_text):
            raise HTTPException(422, "Una edición directa referencia una página inexistente.")
        if not store.matches_original(original, record):
            raise HTTPException(409, "El archivo original cambió desde su importación.")
        return original, record

    @app.post(
        "/api/documents/{doc_id}/pages/{number}/working-preview",
        dependencies=[Depends(local_mutation)],
    )
    def working_preview(
        doc_id: UUID,
        number: int,
        payload: ExportRequest,
        scope: Literal["page", "document"] = "document",
    ):
        original, record = verify_request(doc_id, payload)
        _, preview = checked_copy(
            original,
            payload,
            number,
            sha256=record["sha256"],
            page_only=scope == "page",
            ocr=ocr,
            area_background=document_ai.background,
        )
        if not store.matches_original(original, record):
            raise HTTPException(409, "El archivo original cambió desde su importación.")
        return Response(preview, media_type="image/png")

    @app.post(
        "/api/documents/{doc_id}/exports", status_code=201, dependencies=[Depends(local_mutation)]
    )
    def export_document(doc_id: UUID, payload: ExportRequest):
        original, record = verify_request(doc_id, payload)
        data, _ = checked_copy(
            original,
            payload,
            sha256=record["sha256"],
            ocr=ocr,
            area_background=document_ai.background,
        )
        if not store.matches_original(original, record):
            raise HTTPException(409, "El archivo original cambió desde su importación.")
        export_id = uuid4()
        output = store.export_path(original, export_id, new=True)
        temporary = output.with_suffix(".tmp")
        try:
            with temporary.open("xb") as stream:
                stream.write(data)
            temporary.replace(output)
        finally:
            temporary.unlink(missing_ok=True)
        return {"id": str(export_id), "download": f"/api/documents/{doc_id}/exports/{export_id}"}

    @app.get("/api/documents/{doc_id}/exports/{export_id}")
    def download_export(doc_id: UUID, export_id: UUID):
        original, record = store.document(doc_id)
        output = store.export_path(original, export_id)
        if not output.is_file():
            raise FileNotFoundError(output.name)
        name = download_name("pdf", export_id, stem=Path(record["name"]).stem)
        return FileResponse(output, media_type="application/pdf", filename=name)

    if frontend_dist is not None:
        dist = Path(frontend_dist)
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
        app.mount("/pdfjs", StaticFiles(directory=dist / "pdfjs"), name="pdfjs")

        @app.get("/", include_in_schema=False)
        def frontend():
            return FileResponse(dist / "index.html")

    return app


app = create_app(
    frontend_dist=ROOT / "frontend/dist" if os.environ.get("LDS_SERVE_DIST") == "1" else None,
    managed=os.environ.get("LDS_MANAGED_API") == "1",
)
