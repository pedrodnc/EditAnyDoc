"""Local image/page restoration jobs and conservative derivative export."""

import hashlib
import io
import json
import os
import subprocess
from collections import OrderedDict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from time import perf_counter
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from PIL import Image
from pydantic import BaseModel, Field

from .export_policy import png_export
from .imaging import IMAGE_TYPES, MAX_PIXELS, open_image
from .ocr import ENGINE as OCR_ENGINE
from .ocr import OCR_LOCK, OcrError, OcrService
from .pdf import PdfError, render_page
from .storage import MAX_PDF_BYTES, DocumentStore

MAX_EDGE = 4096
MAX_JOBS = 6
ENGINES = {"opencv": "OpenCV · ajustes convencionales", "swinir": "SwinIR · artefactos JPEG"}
SWINIR_MODEL = "SwinIR-M color JPEG30 v0.0"


class Settings(BaseModel):
    engine: Literal["opencv", "swinir"] = "opencv"
    scale: Literal[1, 2] = 1
    denoise: bool = False
    illumination: bool = True
    contrast: bool = True
    strength: Annotated[int, Field(ge=10, le=100)] = 60


class StartRequest(Settings):
    source: Literal["document", "image"]
    source_id: UUID
    page: Annotated[int, Field(ge=1, le=250)] = 1
    language: Literal["es", "en"] = "es"


class Review(BaseModel):
    reviewed: bool
    authorized: bool = False


class Cancelled(Exception):
    pass


class EngineError(ValueError):
    pass


def pixel_budget(image: Image.Image, scale: int) -> None:
    if image.width * image.height * scale**2 > MAX_PIXELS:
        raise PdfError("La salida supera 24 MP. Reduce la resolución o elige escala 1×.")


def ocr_comparison(before: dict, after: dict) -> dict:
    def lines(result):
        return [
            normalized
            for region in result["regions"]
            if (normalized := " ".join(region["text"].split()))
        ]

    original, restored = lines(before), lines(after)
    differences = [
        {"before": original[i:j], "after": restored[k:m]}
        for tag, i, j, k, m in SequenceMatcher(None, original, restored).get_opcodes()
        if tag != "equal"
    ]
    state = "unverified" if not original and not restored else "changed" if differences else "match"
    return {"state": state, "differences": differences, "engine": OCR_ENGINE}


@dataclass
class Job:
    id: UUID
    request: StartRequest
    original: Path
    record: dict
    directory: Path
    cancel: Event = field(default_factory=Event)
    state: str = "running"
    progress: int = 0
    stage: str = "Preparando original"
    error: str | None = None
    comparison: dict | None = None
    metrics: dict | None = None
    result_sha256: str | None = None

    def snapshot(self):
        return {
            "id": self.id,
            "state": self.state,
            "progress": self.progress,
            "stage": self.stage,
            "error": self.error,
            "comparison": self.comparison,
            "metrics": self.metrics,
        }


class RestorationService:
    def __init__(
        self,
        store: DocumentStore,
        ocr: OcrService,
        *,
        gpu=None,
        visual=None,
        artifacts=None,
        settings=None,
    ):
        ai = Path.home() / "AI"
        self.store = store
        self.ocr = ocr
        self.gpu = gpu
        self.visual = visual
        self.artifacts = artifacts
        self.python = Path(
            os.environ.get("LDS_RESTORATION_PYTHON", ai / "tools/pytorch/Scripts/python.exe")
        )
        self.models = Path(
            os.environ.get("LDS_SWINIR_MODELS", ai / "models/local-document-studio-swinir")
        )
        if settings is not None:
            self.python, self.models = settings.restoration_python, settings.swinir_models
        self.lock = Lock()
        self.jobs: OrderedDict[UUID, tuple[Job, TemporaryDirectory]] = OrderedDict()
        self.thread: Thread | None = None

    def engines(self):
        packages = self.python.parent.parent / "Lib/site-packages"
        cv = self.python.is_file() and (packages / "cv2").is_dir()
        swin = (
            cv
            and (packages / "torch").is_dir()
            and all(
                (self.models / name).is_file()
                for name in ("network_swinir.py", "swinir-color-jpeg30.pth")
            )
        )
        return [
            {"id": engine, "name": label, "available": swin if engine == "swinir" else cv}
            for engine, label in ENGINES.items()
        ]

    def source(self, payload):
        if payload.source == "document":
            original, record = self.store.document(payload.source_id)
        else:
            base = self.store._checked(self.store.root / f"image-{payload.source_id.hex}")
            original = self.store._checked(base / "original.image")
            metadata = self.store.sidecar(original, "image.json")
            try:
                record = json.loads(metadata.read_text("utf-8"))
            except FileNotFoundError:
                if self.artifacts is None:
                    raise
                original, record = self.artifacts.source("image", payload.source_id)
        if payload.page > record["pages"]:
            raise IndexError(payload.page)
        self.check_original(original, record)
        return original, record

    def check_original(self, original, record):
        if not self.store.matches_original(original, record):
            raise HTTPException(409, "El archivo original cambió desde su importación.")

    def start(self, payload):
        if not any(item["id"] == payload.engine and item["available"] for item in self.engines()):
            raise HTTPException(503, "El motor elegido o sus pesos locales no están instalados.")
        original, record = self.source(payload)
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise HTTPException(429, "Ya hay una restauración en curso.")
            while len(self.jobs) >= MAX_JOBS:
                _, (_, old_directory) = self.jobs.popitem(last=False)
                old_directory.cleanup()
            cuda = self.gpu and payload.engine == "swinir"
            directory = None
            if cuda:
                self.gpu.reserve("swinir")
            try:
                directory = TemporaryDirectory(prefix="restoration-", dir=self.store.root)
                job = Job(uuid4(), payload, original, record, Path(directory.name))
                self.thread = Thread(target=self.run, args=(job,), daemon=True)
                self.jobs[job.id] = (job, directory)
                try:
                    self.thread.start()
                except Exception:
                    self.jobs.pop(job.id)
                    raise
            except Exception:
                if cuda:
                    self.gpu.release("swinir")
                if directory is not None:
                    directory.cleanup()
                raise
            return job.snapshot()

    def find(self, job_id):
        entry = self.jobs.get(job_id)
        if entry is None:
            raise HTTPException(404, "La restauración ya no está disponible.")
        return entry[0]

    def close(self):
        with self.lock:
            for job, _ in self.jobs.values():
                job.cancel.set()
        if self.thread:
            self.thread.join()
        for _, directory in self.jobs.values():
            directory.cleanup()
        self.jobs.clear()

    def mark(self, job, progress, stage):
        with self.lock:
            if job.cancel.is_set():
                raise Cancelled
            job.progress = max(job.progress, progress)
            job.stage = stage

    def run_process(self, job, command, *, timeout, source=None, stage):
        stdout = job.directory / "worker.json"
        started = perf_counter()
        if job.cancel.is_set():
            raise Cancelled
        with stdout.open("wb") as target, (source or Path(os.devnull)).open("rb") as input_file:
            process = subprocess.Popen(
                command,
                stdin=input_file,
                stdout=target,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            cuda = self.gpu and source is None and job.request.engine == "swinir"
            if cuda:
                self.gpu.worker(process.pid, True)
            try:
                while process.poll() is None:
                    if job.cancel.wait(0.12):
                        raise Cancelled
                    if perf_counter() - started > timeout:
                        raise EngineError("El proceso agotó su tiempo máximo.")
                    if source is None:
                        try:
                            progress = int((job.directory / "progress").read_text("ascii"))
                        except (OSError, ValueError):
                            continue
                        self.mark(job, min(progress, 59), stage)
            finally:
                if process.poll() is None:
                    # Windows venv python.exe can launch a child interpreter. Kill the tree
                    # so CUDA and inherited files are released before publishing cancellation.
                    try:
                        subprocess.run(
                            ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW,
                            timeout=5,
                        )
                    except (OSError, subprocess.TimeoutExpired):
                        pass
                    if process.poll() is None:
                        process.kill()
                    process.wait()
                if cuda:
                    self.gpu.worker(process.pid, False)
        if job.cancel.is_set():
            raise Cancelled
        if process.returncode:
            if stdout.read_bytes().strip() == b"oom":
                raise EngineError("La GPU agotó la memoria incluso con bloques reducidos.")
            raise EngineError(f"No se pudo completar el proceso: {stage}.")
        return json.loads(stdout.read_text("utf-8"))

    def recognition(self, job, filename, stage):
        with Image.open(job.directory / filename) as image:
            image.thumbnail((1600, 2200), Image.Resampling.LANCZOS)
            path = job.directory / "ocr-input.png"
            image.save(path)
        command = self.ocr.worker_command(job.request.language)
        return self.run_process(job, command, timeout=75, source=path, stage=stage)

    def verify_ocr(self, job):
        if not OCR_LOCK.acquire(blocking=False):
            return {"state": "unverified", "differences": [], "reason": "OCR ocupado. Reintenta."}
        try:
            self.mark(job, 66, "OCR del original")
            before = self.recognition(job, "source.png", "OCR del original")
            self.mark(job, 83, "OCR de la restauración")
            after = self.recognition(job, "result.png", "OCR de la restauración")
            result = ocr_comparison(before, after)
            return result | {
                "peak_ocr_ram_mib": max(before["peak_mib"], after["peak_mib"]),
            }
        except (OcrError, EngineError, OSError, ValueError):
            return {
                "state": "unverified",
                "differences": [],
                "reason": "El OCR local no pudo completar la comprobación.",
            }
        finally:
            OCR_LOCK.release()

    def run(self, job):
        started = perf_counter()
        request = job.request
        cuda = self.gpu and request.engine == "swinir"
        try:
            if cuda:
                self.visual.prepare_restoration()
                self.gpu.require_headroom("swinir")
            source_png = job.directory / "source.png"
            if request.source == "document":
                edge = 2400 if request.scale == 2 else MAX_EDGE
                raster = render_page(job.original, request.page, edge, edge)
                if raster.width * raster.height * request.scale**2 > MAX_PIXELS:
                    raise PdfError("La salida supera 24 MP. Elige escala 1×.")
                source_png.write_bytes(raster.png)
            else:
                image = open_image(job.original)
                pixel_budget(image, request.scale)
                image.save(source_png, compress_level=1)
            stage = "Restaurando imagen"
            self.mark(job, 12, stage)
            metrics = self.run_process(
                job,
                [
                    str(self.python.resolve()),
                    "-I",
                    str(Path(__file__).with_name("restoration_worker.py")),
                    str(job.directory),
                    str(self.models.resolve()),
                    json.dumps(Settings(**request.model_dump()).model_dump()),
                ],
                timeout=300,
                stage=stage,
            )
            if cuda:
                self.gpu.release("swinir")
                cuda = False
            comparison = self.verify_ocr(job)
            self.check_original(job.original, job.record)
            with self.lock:
                if job.cancel.is_set():
                    raise Cancelled
                job.metrics = metrics | {"total_ms": round((perf_counter() - started) * 1000)}
                job.result_sha256 = self.store.hash_pdf(job.directory / "result.png")
                job.comparison = comparison
                job.progress = 100
                job.state = "completed"
                job.stage = "Restauración completada"
            return
        except Cancelled:
            state, message = "cancelled", None
        except (EngineError, PdfError) as exc:
            state, message = "failed", str(exc)
        except HTTPException as exc:
            state, message = "failed", exc.detail
        except Exception:
            state, message = "failed", "No se pudo completar la restauración local."
        finally:
            if cuda:
                self.gpu.release("swinir")
        for path in job.directory.iterdir():
            try:
                path.unlink(missing_ok=True)
            except OSError:
                # The session cleanup also owns files still held by a terminated worker.
                pass
        with self.lock:
            job.state = "cancelled" if job.cancel.is_set() else state
            job.stage = (
                "Restauración cancelada" if job.state == "cancelled" else "Restauración fallida"
            )
            job.error = message if job.state == "failed" else None

    def export(self, job):
        if job.state != "completed" or job.comparison["state"] != "match":
            raise HTTPException(409, "Exportación bloqueada hasta verificar una coincidencia OCR.")
        self.check_original(job.original, job.record)
        result = (job.directory / "result.png").read_bytes()
        if hashlib.sha256(result).hexdigest() != job.result_sha256:
            raise HTTPException(409, "La restauración cambió tras la verificación OCR.")
        provenance = {
            "source_sha256": job.record["sha256"],
            "result_sha256": job.result_sha256,
            "job_id": str(job.id),
            "settings": job.request.model_dump(mode="json", exclude={"source_id"}),
            "runtime": job.metrics["runtime"],
            "model": SWINIR_MODEL if job.request.engine == "swinir" else None,
            "ocr": job.comparison["engine"],
        }
        with Image.open(io.BytesIO(result)) as restored:
            data = png_export(restored, provenance, key="Provenance")
        self.check_original(job.original, job.record)
        return data


def routes(service: RestorationService, local_mutation):
    router = APIRouter(prefix="/api/restoration")
    mutation = [Depends(local_mutation)]

    @router.get("/engines")
    def engines():
        return service.engines()

    @router.post("/images", status_code=201, dependencies=mutation)
    async def upload(request: Request):
        mime = request.headers.get("content-type")
        if mime not in IMAGE_TYPES.values():
            raise HTTPException(415, "Envía una imagen PNG, JPEG, WebP o TIFF.")
        store = service.store
        image_id = uuid4()
        with store.staging() as stage:
            path = stage / "original.image"
            digest = hashlib.sha256()
            count = 0
            with path.open("xb") as file:
                async for chunk in request.stream():
                    count += len(chunk)
                    if count > MAX_PDF_BYTES:
                        raise HTTPException(413, "El límite por imagen es de 50 MiB.")
                    digest.update(chunk)
                    file.write(chunk)
            # Decode independently of the MIME header.
            from fastapi.concurrency import run_in_threadpool

            await run_in_threadpool(open_image, path, media_type=mime)
            store.write_json(stage / "image.json", {"sha256": digest.hexdigest(), "pages": 1})
            stage.rename(store.root / f"image-{image_id.hex}")
        return {"id": image_id}

    @router.post("/jobs", status_code=202, dependencies=mutation)
    def start(payload: StartRequest):
        return service.start(payload)

    @router.get("/jobs/{job_id}")
    def status(job_id: UUID):
        with service.lock:
            return service.find(job_id).snapshot()

    @router.delete("/jobs/{job_id}", status_code=202, dependencies=mutation)
    def cancel(job_id: UUID):
        with service.lock:
            job = service.find(job_id)
            if job.state == "running":
                job.cancel.set()
                job.stage = "Cancelando…"
            return job.snapshot()

    @router.get("/jobs/{job_id}/preview/{variant}")
    def preview(job_id: UUID, variant: Literal["source", "result"]):
        with service.lock:
            job = service.find(job_id)
            if job.state != "completed":
                raise HTTPException(409, "La previsualización todavía no está disponible.")
            return Response((job.directory / f"{variant}.png").read_bytes(), media_type="image/png")

    @router.post("/jobs/{job_id}/export", dependencies=mutation)
    def export(job_id: UUID, review: Review):
        if not review.reviewed:
            raise HTTPException(403, "Confirma la revisión visual de la restauración.")
        with service.lock:
            job = service.find(job_id)
            data = service.export(job)
        if service.artifacts:
            service.artifacts.publish(
                data, "png", "image/png", [job.record["sha256"]], "restored", {"job": str(job_id)}
            )
        filename = f"copia-restaurada-{job_id.hex[:8]}.png"
        return Response(
            data,
            media_type="image/png",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
            },
        )

    return router
