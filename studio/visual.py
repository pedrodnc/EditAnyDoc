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

from .comfy import PORT, ComfyClient, ComfyError, execution_error
from .export_policy import png_export
from .imaging import IMAGE_TYPES, open_image
from .storage import MAX_PDF_BYTES
from .visual_models import (
    DIMENSIONS,
    MODEL,
    MODEL_DIRECTORIES,
    MODELS,
    make_graph,
    reference_ids,
    reference_name,
    weights_for,
)

ACTIVE = {"queued", "running", "cancelling"}
LOG = logging.getLogger(__name__)


class VisualRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = MODEL
    workflow: Literal["generate", "edit"]
    profile: str = "default"
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    width: Literal[512, 768, 1024, 1280, 1536] = 1024
    height: Literal[512, 768, 1024, 1280, 1536] = 1024
    seed: Annotated[int, Field(ge=0, le=2**32 - 1)] | None = None
    source_id: UUID | None = None
    reference_ids: Annotated[list[UUID], Field(max_length=2)] = Field(default_factory=list)
    authorized: bool = False

    @model_validator(mode="after")
    def check_source(self):
        model = MODELS.get(self.model)
        if not model or self.workflow not in model.workflows or self.profile not in model.profiles:
            raise ValueError("Modelo, perfil o workflow incompatible.")
        if (self.workflow == "edit") != (self.source_id is not None):
            raise ValueError("La edición requiere una imagen principal.")
        if self.reference_ids and (
            not self.source_id
            or len(self.reference_ids) >= model.references
            or len(set(self.reference_ids + [self.source_id])) != len(self.reference_ids) + 1
        ):
            raise ValueError("Las referencias deben ser distintas y respetar el límite del modelo.")
        return self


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
        self.models_root = services.settings.comfy_models if services else None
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

    def latest(self, offset, limit, *, include_document=False):
        directories = self.store._checked(self.root / "jobs").glob("*")
        records = []
        for directory in directories:
            try:
                record = self.record(UUID(hex=directory.name))
                if include_document or not record.get("document_area"):
                    records.append(record)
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
        inventory = available["inventory"]
        if not available["available"] and self.models_root:
            inventory = {
                kind: [
                    path.name
                    for path in (self.models_root / kind).glob("*.safetensors")
                    if path.is_file()
                ]
                for kind in MODEL_DIRECTORIES
            }
        models = []
        for key, model in MODELS.items():
            profiles = []
            for name, profile in model.profiles.items():
                files = weights_for(key, name)
                missing = {
                    kind: file
                    for kind, file in files.items()
                    if file not in inventory.get(kind, [])
                }
                profiles.append(
                    {
                        "id": name,
                        "label": profile.label,
                        "steps": profile.steps,
                        "cfg": profile.cfg,
                        "available": not missing,
                        "missing": missing,
                    }
                )
            installed = any(profile["available"] for profile in profiles)
            models.append(
                {
                    "id": key,
                    "label": model.label,
                    "quantization": model.quantization,
                    "capabilities": model.capabilities,
                    "workflows": model.workflows,
                    "references": model.references,
                    "files": model.files,
                    "profiles": profiles,
                    "installed": installed,
                    "ready": installed and available["available"],
                }
            )
        return available | {
            "models": models,
            "dimensions": DIMENSIONS,
            "inventory": inventory,
            "ready": any(model["ready"] for model in models),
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
        active = [
            record
            for record in self.latest(0, None, include_document=True)
            if record["status"] in ACTIVE
        ]
        with self.guard:
            if active:
                for record in active[1:]:
                    record.update(
                        status="failed", error="Se interrumpió el servicio.", code="restart"
                    )
                    self.save(record)
                self._launch(active[0], recovering=True)

    def start(self, payload, *, document_area=None):
        settings = payload.model_dump(mode="json", exclude={"authorized"})
        sources = [self.source(key)[1] for key in reference_ids(settings)]
        with self.guard:
            if self.active:
                raise HTTPException(409, "Ya hay un trabajo de Estudio IA activo.")
            available = self.availability()
            if not available["available"]:
                raise HTTPException(503, "Inicia ComfyUI desde Estudio IA.")
            model = next(model for model in available["models"] if model["id"] == payload.model)
            profile = next(
                profile for profile in model["profiles"] if profile["id"] == payload.profile
            )
            if not profile["available"]:
                raise HTTPException(
                    503,
                    "Faltan pesos del perfil elegido: " + ", ".join(profile["missing"].values()),
                )
            if self.managed_client:
                if not self.client.idle():
                    raise HTTPException(
                        409, "La cola de ComfyUI de Studio ya tiene un trabajo activo."
                    )
                self.gpu.require_headroom("comfyui")
            key = uuid4()
            if settings["seed"] is None:
                settings["seed"] = secrets.randbits(32)
            record = {
                "id": str(key),
                "status": "queued",
                "progress": 0,
                "source": sources[0] if sources else None,
                "references": sources[1:],
                "settings": settings,
                "weights": weights_for(payload.model, payload.profile),
                "parameters": {
                    "steps": profile["steps"],
                    "cfg": profile["cfg"],
                    "batch_size": 1,
                    "sampler": "euler",
                },
                "created_at": datetime.now(UTC).isoformat(),
                "comfyui_version": available["version"],
            }
            if document_area is not None:
                record["document_area"] = document_area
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
        for source in reference_ids(settings):
            self.source(source)
        output = self.store._checked(self.folder("jobs", record["id"]) / "result.png")
        output.write_bytes(normalized)
        record["result_sha256"] = hashlib.sha256(normalized).hexdigest()

    def _work(self, record, cancel, recovering):
        record = record.copy()
        key = record["id"]
        prefix = "lds-" + UUID(key).hex
        references = reference_ids(record["settings"])
        inputs = [
            self.runtime / "input" / reference_name(prefix, i) for i in range(len(references))
        ]
        started = monotonic()
        final = "failed"
        submitted = recovering
        try:
            graph, record["workflow_sha256"] = make_graph(record)
            with self._socket(key) as socket:
                if not recovering and not cancel.is_set():
                    for reference, key_source in zip(inputs, references, strict=True):
                        original, _ = self.source(key_source)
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
                history, cancelled = (
                    self._wait(record, cancel, socket, started)
                    if submitted
                    else (None, cancel.is_set())
                )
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
                for reference in inputs:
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
        references = record.get("references", [])
        sources = ([source] if source else []) + references
        for item in sources:
            self.source(item["id"])
        params = dict(record["settings"])
        prompt = params.pop("prompt")
        params.pop("source_id")
        params.pop("reference_ids", None)
        params.update(record.get("parameters", {}))
        provenance = {
            "schema": "local-document-studio/visual-1",
            "classification": "derivado-ia" if source else "generado-ia",
            "job_id": record["id"],
            "created_at": record["created_at"],
            "comfyui_version": record["comfyui_version"],
            "weights": record.get("weights") or weights_for(params.get("model", MODEL)),
            "workflow_sha256": record["workflow_sha256"],
            "settings": params,
            "source_sha256": source["sha256"] if source else None,
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            "result_sha256": record["result_sha256"],
        }
        if references:
            provenance["reference_sha256"] = [item["sha256"] for item in references]
        with Image.open(io.BytesIO(result)) as image:
            data = png_export(image, provenance)
        for item in sources:
            self.source(item["id"])
        return data


def routes(service, mutation):
    router = APIRouter(prefix="/api/visual")
    write = [Depends(mutation)]

    def public_job(key):
        record = service.record(key)
        if record.get("document_area"):
            raise HTTPException(404, "El trabajo pertenece al editor de documentos.")
        return record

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
        return public_job(key)

    @router.delete("/jobs/{key}", dependencies=write)
    def cancel(key: UUID):
        public_job(key)
        return service.cancel(key)

    @router.get("/jobs/{key}/result")
    def result(key: UUID):
        public_job(key)
        _, data = service.result(key)
        return Response(data, media_type="image/png")

    @router.post("/jobs/{key}/export", dependencies=write)
    def export(key: UUID):
        public_job(key)
        data = service.export(key)
        if service.artifacts:
            record = service.record(key)
            sources = [item["sha256"] for item in record.get("references", [])]
            if record["source"]:
                sources.insert(0, record["source"]["sha256"])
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
