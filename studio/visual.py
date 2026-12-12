"""Persistent local generation jobs, independent of the document and OCR pipeline."""

import hashlib
import io
import json
import logging
import secrets
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from .comfy import MODEL_FILES, PORT, ComfyClient, ComfyError, execution_error
from .export_policy import png_export
from .imaging import IMAGE_TYPES, open_image
from .storage import MAX_PDF_BYTES

MODEL = "flux2-klein-4b"
LABEL = "FLUX.2 [klein] 4B · FP8"
DIMENSIONS = (512, 768, 1024, 1280, 1536)
ACTIVE = {"queued", "running", "cancelling"}
WORKFLOWS = Path(__file__).with_name("workflows")
LOG = logging.getLogger(__name__)


class VisualRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: Literal["flux2-klein-4b"] = MODEL
    workflow: Literal["generate", "edit"]
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    width: Literal[512, 768, 1024, 1280, 1536] = 1024
    height: Literal[512, 768, 1024, 1280, 1536] = 1024
    seed: Annotated[int, Field(ge=0, le=2**32 - 1)] | None = None
    source_id: UUID | None = None
    authorized: bool = False

    @model_validator(mode="after")
    def check_source(self):
        if (self.workflow == "edit") != (self.source_id is not None):
            raise ValueError("La edición requiere una imagen y la generación solo una instrucción.")
        return self


def make_graph(record):
    name = record["settings"]["workflow"]
    raw = (WORKFLOWS / f"flux2-klein-{name}.json").read_bytes()
    graph = json.loads(raw)
    settings = record["settings"]
    graph["4"]["inputs"]["text"] = settings["prompt"]
    for node in ("6", "7"):
        graph[node]["inputs"].update(width=settings["width"], height=settings["height"])
    graph["10"]["inputs"]["noise_seed"] = settings["seed"]
    prefix = "lds-" + UUID(record["id"]).hex
    graph["13"]["inputs"]["filename_prefix"] = prefix
    if name == "edit":
        graph["14"]["inputs"]["image"] = prefix + ".png"
    return graph, hashlib.sha256(raw).hexdigest()


def png_bytes(image, metadata=None):
    data = io.BytesIO()
    image.save(data, format="PNG", pnginfo=metadata)
    return data.getvalue()


class VisualService:
    def __init__(
        self, store, client=None, runtime=None, *, gpu=None, artifacts=None, services=None
    ):
        self.store = store
        self.runtime = runtime or Path.home() / "AI" / "work" / "local-document-studio-comfyui"
        self.client = client or ComfyClient(
            services.settings.comfy_port if services else PORT,
            runtime=self.runtime,
            services=services,
        )
        self.managed_client = client is None
        self.gpu = gpu
        self.artifacts = artifacts
        self.root = store.root / "visual"
        self.guard = Lock()
        self.disk_guard = Lock()
        self.active = None

    def folder(self, section, key):
        return self.store._checked(self.root / section / UUID(str(key)).hex)

    def metadata(self, directory):
        return self.store._checked(directory / "record.json")

    def record(self, key):
        with self.disk_guard:
            return json.loads(self.metadata(self.folder("jobs", key)).read_text("utf-8"))

    def latest(self, offset, limit):
        directories = self.store._checked(self.root / "jobs").glob("*")
        records = []
        for directory in directories:
            try:
                records.append(self.record(UUID(hex=directory.name)))
            except (ValueError, FileNotFoundError):
                continue
        records.sort(key=lambda job: job["created_at"], reverse=True)
        end = offset + limit if limit is not None else None
        return records[offset:end]

    def _progress_record(self, record, progress):
        with self.guard:
            if self.active[1].is_set():
                return
            record.update(progress=progress, status="running")
            self.save(record)

    def save(self, record):
        with self.disk_guard:
            self.store.write_json(self.metadata(self.folder("jobs", record["id"])), record)

    def availability(self):
        try:
            available = self.client.inventory()
        except ComfyError:
            available = {"available": False, "version": None, "ready": False, "inventory": {}}
        return available | {
            "models": [
                {
                    "id": MODEL,
                    "label": LABEL,
                    "ready": available["ready"],
                    "files": MODEL_FILES,
                    "workflows": ["generate", "edit"],
                }
            ],
            "dimensions": DIMENSIONS,
        }

    def source(self, key):
        directory = self.folder("images", key)
        original = self.store._checked(directory / "original.image")
        try:
            source = json.loads(self.metadata(directory).read_text("utf-8"))
        except FileNotFoundError:
            if self.artifacts is None:
                raise
            return self.artifacts.source("image", UUID(str(key)))
        if not self.store.matches_original(original, source):
            raise ComfyError("La imagen original cambió desde su importación.", "source_changed")
        return original, source

    def import_image(self, stage, media_type):
        path = stage / "original.image"
        image = open_image(path, media_type=media_type)
        # Re-encode previews without private EXIF and preserve the original bytes separately.
        image.thumbnail((1536, 1536), Image.Resampling.LANCZOS)
        (stage / "preview.png").write_bytes(png_bytes(image))
        key = uuid4()
        source = {"id": str(key), "sha256": self.store.hash_pdf(path), "media_type": media_type}
        self.store.write_json(stage / "record.json", source)
        destination = self.folder("images", key)
        destination.parent.mkdir(parents=True, exist_ok=True)
        stage.rename(destination)
        return source

    def _launch(self, record, recovering=False):
        cancel = Event()
        if record["status"] == "cancelling":
            cancel.set()
        worker = Thread(target=self._work, args=(record, cancel, recovering), daemon=True)
        if recovering and self.gpu:
            self.gpu.reserve("comfyui")
        self.active = (record["id"], cancel, worker)
        try:
            worker.start()
        except Exception:
            self.active = None
            if self.gpu:
                self.gpu.release("comfyui")
            raise

    def initialize(self):
        active = [record for record in self.latest(0, None) if record["status"] in ACTIVE]
        with self.guard:
            if active:
                for record in active[1:]:
                    record.update(
                        status="failed", error="Se interrumpió el servicio.", code="restart"
                    )
                    self.save(record)
                self._launch(active[0], recovering=True)

    def start(self, payload):
        source = self.source(payload.source_id)[1] if payload.source_id else None
        with self.guard:
            if self.active:
                raise HTTPException(409, "Ya hay un trabajo de Estudio IA activo.")
            available = self.availability()
            if not available["ready"]:
                raise HTTPException(503, "Inicia ComfyUI e instala los pesos del modelo.")
            if self.managed_client:
                if not self.client.idle():
                    raise HTTPException(
                        409, "La cola de ComfyUI de Studio ya tiene un trabajo activo."
                    )
                self.gpu.require_headroom("comfyui")
            key = uuid4()
            settings = payload.model_dump(mode="json", exclude={"authorized"})
            if settings["seed"] is None:
                settings["seed"] = secrets.randbits(32)
            record = {
                "id": str(key),
                "status": "queued",
                "progress": 0,
                "source": source,
                "settings": settings,
                "created_at": datetime.now(UTC).isoformat(),
                "comfyui_version": available["version"],
            }
            if self.gpu:
                self.gpu.reserve("comfyui")
            try:
                with self.store.staging() as stage:
                    self.store.write_json(stage / "record.json", record)
                    destination = self.folder("jobs", key)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    stage.rename(destination)
                self._launch(record)
            except Exception:
                if self.gpu:
                    self.gpu.release("comfyui")
                raise
        return record.copy()

    def prepare_restoration(self):
        if self.managed_client and self.client.managed() and not self.client.idle():
            raise HTTPException(409, "ComfyUI de Studio aún tiene un trabajo activo.")

    def cancel(self, key):
        with self.guard:
            record = self.record(key)
            if self.active and self.active[0] == str(key) and record["status"] in ACTIVE:
                record["status"] = "cancelling"
                self.save(record)
                self.active[1].set()
            return record

    def close(self):
        with self.guard:
            active = self.active
            if active:
                active[1].set()
        if active:
            active[2].join()

    def _socket(self, key):
        try:
            self.client.require_managed()
            return connect(
                f"{self.client.socket_url}?clientId={key}",
                proxy=None,
                open_timeout=2,
                close_timeout=0.25,
                max_size=2 * 1024**2,
            )
        except (ComfyError, OSError, WebSocketException):
            return nullcontext(None)

    def _progress(self, socket, record):
        if socket is None:
            return
        try:
            message = json.loads(socket.recv(timeout=0.25))
        except (TimeoutError, WebSocketException, ValueError):
            return
        data = message.get("data", {})
        if data.get("prompt_id") != record["id"] or message.get("type") != "progress":
            return
        if data.get("node") == "11" and data.get("max"):
            progress = min(95, 10 + round(85 * data["value"] / data["max"]))
            if progress > record["progress"]:
                self._progress_record(record, progress)

    def _wait(self, record, cancel, socket, started):
        key = record["id"]
        deadline = started + 900
        sleeper = Event()
        abort_deadline = None
        cancel_deadline = None
        while True:
            requested = cancel.is_set() or monotonic() >= deadline
            try:
                history = self.client.history(key)
                if history:
                    return (None if requested else history), cancel.is_set()
                status = self.client.state(key)
                if requested and cancel_deadline is None:
                    self.client.cancel(key)
                    cancel_deadline = monotonic() + 30
                if status is None:
                    if requested:
                        return None, cancel.is_set()
                    raise ComfyError("ComfyUI perdió el trabajo.", "job_lost")
                if status == "in_progress" and record["status"] == "queued":
                    self._progress_record(record, 5)
            except ComfyError as exc:
                if exc.code != "unavailable":
                    raise
                abort_deadline = abort_deadline or monotonic() + 15
                if monotonic() >= abort_deadline:
                    raise
            else:
                abort_deadline = None
            if cancel_deadline and monotonic() >= cancel_deadline:
                raise ComfyError("ComfyUI no confirmó la cancelación.", "cancel_timeout")
            self._progress(socket, record)
            sleeper.wait(0.25)

    def _save_result(self, record, history, prefix):
        status = history.get("status", {})
        if not status.get("completed"):
            raise execution_error(status.get("messages", []))
        images = history.get("outputs", {}).get("13", {}).get("images", [])
        if len(images) != 1:
            raise ComfyError("ComfyUI no devolvió la imagen esperada.")
        times = {
            event: entry["timestamp"]
            for event, entry in status.get("messages", [])
            if "timestamp" in entry
        }
        if "execution_start" in times and "execution_success" in times:
            record["execution_ms"] = times["execution_success"] - times["execution_start"]
        data = self.client.result(images[0], prefix)
        settings = record["settings"]
        expected = (settings["width"], settings["height"])
        try:
            with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
                if image.size != expected:
                    raise ComfyError("ComfyUI devolvió dimensiones distintas a las solicitadas.")
                normalized = png_bytes(image.convert("RGB"))
        except (OSError, Image.DecompressionBombError) as exc:
            raise ComfyError("ComfyUI devolvió un PNG inválido.") from exc
        if record["source"]:
            self.source(record["source"]["id"])
        output = self.store._checked(self.folder("jobs", record["id"]) / "result.png")
        output.write_bytes(normalized)
        record["result_sha256"] = hashlib.sha256(normalized).hexdigest()

    def _work(self, record, cancel, recovering):
        record = record.copy()
        key = record["id"]
        prefix = "lds-" + UUID(key).hex
        reference = self.runtime / "input" / (prefix + ".png")
        started = monotonic()
        final = "failed"
        submitted = recovering
        try:
            graph, record["workflow_sha256"] = make_graph(record)
            with self._socket(key) as socket:
                if not recovering and not cancel.is_set():
                    if record["source"]:
                        original, _ = self.source(record["source"]["id"])
                        image = open_image(original)
                        image.thumbnail(
                            (record["settings"]["width"], record["settings"]["height"]),
                            Image.Resampling.LANCZOS,
                        )
                        reference.parent.mkdir(parents=True, exist_ok=True)
                        reference.write_bytes(png_bytes(image))
                    if not cancel.is_set():
                        try:
                            self.client.submit(key, graph)
                            submitted = True
                        except ComfyError as exc:
                            if exc.code != "unavailable":
                                raise
                            submitted = True  # A timeout may occur after the server enqueues.
                history, cancelled = self._wait(record, cancel, socket, started)
            if cancelled:
                final = "cancelled"
            elif history is None:
                raise ComfyError("ComfyUI superó el tiempo de ejecución.", "timeout")
            else:
                self._save_result(record, history, prefix)
                final = "completed"
        except ComfyError as exc:
            record.update(error=str(exc), code=exc.code)
        except Exception as exc:
            LOG.error("Error interno de Estudio IA (%s).", type(exc).__name__)
            record.update(error="Estudio IA no pudo guardar el trabajo.", code="internal")
        finally:
            if self.managed_client and submitted:
                try:
                    self.client.release_if_idle()
                except ComfyError:
                    LOG.warning("ComfyUI de Studio no confirmó la solicitud de liberar memoria.")
            try:
                reference.unlink(missing_ok=True)
                for temp in (self.runtime / "output").glob(prefix + "_*.png"):
                    temp.unlink(missing_ok=True)
            except OSError:
                LOG.warning("No se pudo limpiar un archivo temporal de Estudio IA.")
            with self.guard:
                if final == "completed" and cancel.is_set():
                    final = "cancelled"
                    output = self.store._checked(self.folder("jobs", key) / "result.png")
                    try:
                        output.unlink(missing_ok=True)
                    except OSError:
                        LOG.warning("No se pudo limpiar un resultado cancelado.")
                record.update(status=final, total_ms=round((monotonic() - started) * 1000))
                record["progress"] = 100 if final == "completed" else record["progress"]
                try:
                    self.save(record)
                finally:
                    self.active = None
                    if self.gpu:
                        self.gpu.release("comfyui")

    def result(self, key):
        record = self.record(key)
        if record["status"] != "completed":
            raise HTTPException(409, "El trabajo todavía carece de un resultado disponible.")
        result = self.store._checked(self.folder("jobs", key) / "result.png").read_bytes()
        if hashlib.sha256(result).hexdigest() != record["result_sha256"]:
            raise HTTPException(409, "El resultado cambió desde su creación.")
        return record, result

    def export(self, key):
        record, result = self.result(key)
        source = record["source"]
        if source:
            self.source(source["id"])
        params = dict(record["settings"])
        prompt = params.pop("prompt")
        params.pop("source_id")
        provenance = {
            "schema": "local-document-studio/visual-1",
            "classification": "derivado-ia" if source else "generado-ia",
            "job_id": record["id"],
            "created_at": record["created_at"],
            "comfyui_version": record["comfyui_version"],
            "weights": MODEL_FILES,
            "workflow_sha256": record["workflow_sha256"],
            "settings": params,
            "source_sha256": source["sha256"] if source else None,
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            "result_sha256": record["result_sha256"],
        }
        with Image.open(io.BytesIO(result)) as image:
            data = png_export(image, provenance)
        if source:
            self.source(source["id"])
        return data


def routes(service, mutation):
    router = APIRouter(prefix="/api/visual")
    write = [Depends(mutation)]

    @router.get("/status")
    def status():
        return service.availability()

    @router.post("/images", status_code=201, dependencies=write)
    async def upload(request: Request):
        media_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
        if media_type not in IMAGE_TYPES.values():
            raise HTTPException(415, "Envía una imagen PNG, JPEG, WebP o TIFF.")
        with service.store.staging() as stage:
            size = 0
            with (stage / "original.image").open("xb") as file:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_PDF_BYTES:
                        raise HTTPException(413, "El límite por imagen es de 50 MiB.")
                    file.write(chunk)
            return await run_in_threadpool(service.import_image, stage, media_type)

    @router.get("/images/{key}/preview")
    def preview(key: UUID):
        original, _ = service.source(key)
        path = service.store._checked(original.parent / "preview.png")
        if path.is_file():
            return Response(path.read_bytes(), media_type="image/png")
        image = open_image(original)
        image.thumbnail((1536, 1536), Image.Resampling.LANCZOS)
        return Response(png_bytes(image), media_type="image/png")

    @router.get("/jobs")
    def history(offset: int = 0, limit: int = 50):
        if offset < 0 or not 1 <= limit <= 100:
            raise HTTPException(422, "Paginación inválida.")
        return service.latest(offset, limit)

    @router.post("/jobs", status_code=202, dependencies=write)
    def start(payload: VisualRequest):
        return service.start(payload)

    @router.get("/jobs/{key}")
    def details(key: UUID):
        return service.record(key)

    @router.delete("/jobs/{key}", dependencies=write)
    def cancel(key: UUID):
        return service.cancel(key)

    @router.get("/jobs/{key}/result")
    def result(key: UUID):
        _, data = service.result(key)
        return Response(data, media_type="image/png")

    @router.post("/jobs/{key}/export", dependencies=write)
    def export(key: UUID):
        data = service.export(key)
        if service.artifacts:
            record = service.record(key)
            sources = [record["source"]["sha256"]] if record["source"] else []
            service.artifacts.publish(
                data, "png", "image/png", sources, "visual", {"job": str(key)}
            )
        return Response(
            data,
            media_type="image/png",
            headers={
                "Content-Disposition": f'attachment; filename="estudio-ia-{key.hex[:12]}.png"',
            },
        )

    return router
