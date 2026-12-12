"""Client for the dedicated loopback ComfyUI instance."""

import json
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from re import fullmatch
from urllib.parse import urlencode

from .resources import managed_listener
from .visual_models import FLUX_WEIGHTS, MODEL_DIRECTORIES, MODELS

HOST = "127.0.0.1"
PORT = 8188
MAX_RESULT = 30 * 1024**2
MODEL_FILES = FLUX_WEIGHTS


class ComfyError(Exception):
    def __init__(self, message, code="comfy_error"):
        super().__init__(message)
        self.code = code


def execution_error(messages):
    for event, data in messages:
        if event != "execution_error":
            continue
        detail = f"{data.get('exception_type', '')} {data.get('exception_message', '')}".lower()
        if any(word in detail for word in ("out of memory", "outofmemory", "not enough memory")):
            return ComfyError("Memoria insuficiente. Reduce la resolución.", "out_of_memory")
    return ComfyError("ComfyUI no completó la inferencia.", "execution_error")


class ComfyClient:
    def __init__(self, port=PORT, *, runtime: Path | None = None, services=None):
        self.port = port
        self.runtime = runtime
        self.services = services

    def managed_pid(self):
        if self.services is not None:
            return self.services.listener("comfyui", self.port)
        return managed_listener(self.runtime, self.port) if self.runtime is not None else None

    def managed(self):
        return self.managed_pid() is not None

    def require_managed(self):
        if (self.runtime is not None or self.services is not None) and not self.managed():
            raise ComfyError("La instancia de ComfyUI de Studio no está disponible.", "unavailable")

    def idle(self):
        queue = self.request("/queue")
        return queue.get("queue_running") == [] and queue.get("queue_pending") == []

    def release_if_idle(self):
        if self.managed() and self.idle():
            self.request("/free", {"unload_models": True, "free_memory": True})

    @property
    def socket_url(self):
        return f"ws://{HOST}:{self.port}/ws"

    def request(self, path, body=None, *, binary=False, missing=False):
        self.require_managed()
        conn = HTTPConnection(HOST, self.port, timeout=3)
        limit = MAX_RESULT if binary else 2 * 1024**2
        try:
            headers = {"Content-Type": "application/json"} if body is not None else {}
            conn.request(
                "POST" if body is not None else "GET",
                path,
                None if body is None else json.dumps(body),
                headers,
            )
            with conn.getresponse() as response:
                if missing and response.status == 404:
                    return None
                if response.status >= 500:
                    raise ComfyError("ComfyUI no está disponible.", "unavailable")
                if response.status != 200:
                    raise ComfyError("ComfyUI rechazó la operación.", "rejected")
                data = response.read(limit + 1)
            if len(data) > limit:
                raise ComfyError("ComfyUI devolvió una respuesta demasiado grande.")
            return data if binary else json.loads(data or b"null")
        except (OSError, HTTPException) as exc:
            raise ComfyError("ComfyUI no está disponible.", "unavailable") from exc
        except ValueError as exc:
            raise ComfyError("ComfyUI devolvió una respuesta inválida.") from exc
        finally:
            conn.close()

    def inventory(self):
        stats = self.request("/system_stats")
        models = {kind: self.request(f"/models/{kind}") for kind in MODEL_DIRECTORIES}
        return {
            "available": True,
            "version": stats.get("system", {}).get("comfyui_version"),
            "inventory": models,
            "ready": any(
                all(name in models[kind] for kind, name in model.files.items())
                for model in MODELS.values()
            ),
        }

    def submit(self, job_id, workflow):
        receipt = self.request(
            "/prompt",
            {
                "prompt_id": job_id,
                "client_id": job_id,
                "prompt": workflow,
            },
        )
        if receipt.get("prompt_id") != job_id:
            raise ComfyError("ComfyUI no confirmó el identificador de trabajo.")

    def history(self, job_id):
        return self.request(f"/history/{job_id}").get(job_id)

    def state(self, job_id):
        job = self.request(f"/api/jobs/{job_id}", missing=True)
        return job.get("status") if job else None

    def cancel(self, job_id):
        self.request(f"/api/jobs/{job_id}/cancel", {})

    def result(self, item, prefix):
        filename = item.get("filename", "")
        if (
            item.get("type") != "output"
            or item.get("subfolder") != ""
            or not isinstance(filename, str)
            or not fullmatch(prefix + r"_[0-9]{5,}_.png", filename)
        ):
            raise ComfyError("ComfyUI devolvió una ruta de resultado inválida.")
        query = urlencode({"filename": filename, "type": "output"})
        return self.request(f"/view?{query}", binary=True)
