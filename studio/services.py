"""Local service ownership, probes and lifecycle commands shared by Windows entry points."""

import argparse
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
from logging.handlers import RotatingFileHandler
from pathlib import Path
from time import monotonic, sleep
from uuid import UUID, uuid4

import psutil

from .config import ROOT, ConfigError, load_settings, settings_path, write_json

HOST = "127.0.0.1"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SERVICES = ("api", "vite", "comfyui")
PDFJS = ("cmaps", "standard_fonts", "wasm", "iccs")


class ServiceError(ValueError):
    pass


def service_log(settings, name):
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.Logger(name, getattr(logging, settings.log_level))
    handler = RotatingFileHandler(
        settings.log_dir / f"{name}.log", maxBytes=1024**2, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    return logger


@contextmanager
def lifecycle_log(settings, name):
    logger = service_log(settings, name)
    try:
        yield logger
    finally:
        for handler in logger.handlers:
            handler.close()


@contextmanager
def file_lock(path, timeout=0):
    import msvcrt

    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = monotonic() + timeout
    with path.open("a+b") as stream:
        while True:
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError as exc:
                if monotonic() >= deadline:
                    raise ServiceError(
                        "Ya hay una operación sobre este servicio. Vuelve a intentarlo."
                    ) from exc
                sleep(0.1)
        try:
            yield
        finally:
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def get_json(port, route, timeout=0.6):
    conn = HTTPConnection(HOST, port, timeout=timeout)
    try:
        conn.request("GET", route)
        with conn.getresponse() as reply:
            if reply.status == 200:
                return json.loads(reply.read(64 * 1024))
    except (ValueError, OSError, HTTPException):
        pass
    finally:
        conn.close()
    return None


def port_free(port):
    try:
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind((HOST, port))
    except OSError:
        return False
    return True


def arguments(name, token):
    return ["-m", "studio.service_worker", name, token]


def process_record(process):
    return {"pid": process.pid, "started": process.create_time(), "exe": process.exe()}


def same_process(process, record):
    try:
        return (
            process.pid == record["pid"]
            and process.is_running()
            and process.create_time() == record["started"]
            and Path(process.exe()) == Path(record["exe"])
        )
    except (psutil.Error, KeyError, TypeError, OSError):
        return False


def listener(processes, port):
    for process in processes:
        try:
            if any(
                conn.status == psutil.CONN_LISTEN and conn.laddr == (HOST, port)
                for conn in process.net_connections(kind="tcp4")
            ):
                return process.pid
        except psutil.Error:
            continue
    return None


class Services:
    def __init__(self, settings):
        self.settings = settings
        self.root = settings.state_dir
        self.ports = dict(
            zip(SERVICES, (settings.api_port, settings.vite_port, settings.comfy_port), strict=True)
        )

    def record_path(self, name):
        return self.root / f"{name}.json"

    def record(self, name):
        try:
            item = json.loads(self.record_path(name).read_text("utf-8"))
            if (
                UUID(hex=item["token"]).hex == item["token"]
                and type(item["pid"]) is int
                and item["pid"] > 0
                and type(item["port"]) is int
                and 1024 <= item["port"] <= 65535
                and item["mode"] in ("production", "development")
            ):
                return item
        except (ValueError, TypeError, OSError, KeyError, AttributeError):
            pass
        return None

    def stop_path(self, name, item):
        return self.root / f"{name}-{item['token']}.stop"

    def process(self, name, item):
        if item:
            try:
                proc = psutil.Process(item["pid"])
                if same_process(proc, item) and proc.cmdline()[1:] == arguments(
                    name, item["token"]
                ):
                    return proc
            except psutil.Error:
                pass
        return None

    def family(self, name, item):
        owner = self.process(name, item)
        if owner is None:
            return []
        try:
            return [owner, *owner.children(recursive=True)]
        except psutil.Error:
            return []

    def listener(self, name, port):
        item = self.record(name)
        if item and item["port"] == port:
            return listener(self.family(name, item), port)
        return None

    def healthy(self, name, item):
        processes = self.family(name, item)
        pid = listener(processes, item["port"])
        if pid is None:
            return False
        path = "/system_stats" if name == "comfyui" else "/api/health"
        data = get_json(item["port"], path)
        if not isinstance(data, dict):
            return False
        if name == "comfyui":
            ok = bool((data.get("system") or {}).get("comfyui_version"))
        else:
            ok = data.get("status") == "ok"
        return ok and listener(self.family(name, item), item["port"]) == pid

    def status(self, name):
        item = self.record(name)
        proc = self.process(name, item)
        port = item["port"] if proc else self.ports[name]
        if proc:
            if self.stop_path(name, item).exists():
                state = "stopping"
            elif self.healthy(name, item):
                state = "ready"
            elif (self.root / f"{name}.starting").is_file():
                state = "starting"
            else:
                state = "unavailable"
        elif not port_free(port):
            state = "occupied"
        else:
            state = "stopped"
        return {
            "state": state,
            "port": port,
            "pid": proc.pid if proc else None,
            "mode": item["mode"] if proc else None,
        }

    def dependencies(self, name, mode):
        if name == "api":
            build = ROOT / "frontend/dist"
            if mode == "production" and (
                not (build / "index.html").is_file()
                or not (build / "assets").is_dir()
                or not all((build / "pdfjs" / key).is_dir() for key in PDFJS)
            ):
                raise ServiceError(
                    "Falta la compilación local. Ejecuta npm.cmd --prefix frontend run build."
                )
        if name == "vite" and (
            not shutil.which("node.exe") or not (ROOT / "frontend/node_modules/vite").is_dir()
        ):
            raise ServiceError("Faltan Node.js o Vite. Revisa las dependencias de desarrollo.")
        if name == "comfyui":
            from .visual_models import MODELS

            if (
                not self.settings.comfy_python.is_file()
                or not (self.settings.comfy_install / "ComfyUI/main.py").is_file()
            ):
                raise ServiceError("Falta el entorno de ComfyUI Portable.")
            packages = self.settings.comfy_python.parent / "Lib/site-packages"
            if not all((packages / name).is_dir() for name in ("torch", "aiohttp", "yaml")):
                raise ServiceError("Faltan dependencias en el entorno de ComfyUI Portable.")
            if not any(
                all(
                    (self.settings.comfy_models / kind / file).is_file()
                    for kind, file in model.files.items()
                )
                for model in MODELS.values()
            ):
                raise ServiceError("Faltan pesos de un modelo visual compatible.")

    def start(self, name, mode="production"):
        started = monotonic()
        port = self.ports[name]
        with (
            file_lock(self.root / f"{name}.lock"),
            lifecycle_log(self.settings, f"control-{name}") as log,
        ):
            previous = self.record(name)
            if self.process(name, previous):
                if (
                    previous["mode"] == mode
                    and previous["port"] == port
                    and self.healthy(name, previous)
                ):
                    return {
                        "message": "El servicio ya está listo.",
                        "already_ready": True,
                        "port": port,
                    }
                raise ServiceError(
                    "El servicio ya está registrado. Deténlo antes de cambiar de modo o puerto."
                )
            token = uuid4().hex
            pending = self.root / f"{name}.starting"
            write_json(pending, token)
            log.info("arranque solicitado")
            try:
                return self._start(name, mode, port, started, previous, token, log)
            except ServiceError as exc:
                log.error("arranque fallido | %s", exc)
                raise
            except (OSError, psutil.Error) as exc:
                log.error("fallo de infraestructura | %s", type(exc).__name__)
                raise ServiceError(
                    "Windows no pudo iniciar el servicio. Consulta el registro."
                ) from exc
            finally:
                pending.unlink(missing_ok=True)
                if not self.process(name, self.record(name)):
                    self.stop_path(name, {"token": token}).unlink(missing_ok=True)

    def _start(self, name, mode, port, started, previous, token, log):
        if not port_free(port):
            raise ServiceError(f"El puerto {port} está ocupado.")
        self.dependencies(name, mode)
        if name == "comfyui":
            from fastapi import HTTPException as ApiError

            from .resources import GpuCoordinator

            api = self.record("api")
            if api and self.listener("api", api["port"]):
                active = get_json(api["port"], "/api/runtime")
                if active and active.get("gpu_owner") == "swinir":
                    raise ServiceError("SwinIR está usando la GPU. Espera o cancela ese trabajo.")
            try:
                GpuCoordinator().require_headroom("comfyui")
            except ApiError as exc:
                raise ServiceError(exc.detail) from exc
        if self.stop_path(name, {"token": token}).exists():
            raise ServiceError("Arranque cancelado.")
        env = os.environ | {"LDS_SETTINGS_SNAPSHOT": self.settings.model_dump_json()}
        process = subprocess.Popen(
            [sys.executable, *arguments(name, token)],
            cwd=ROOT,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=HIDDEN,
        )
        item = None
        try:
            item = process_record(psutil.Process(process.pid)) | {
                "token": token,
                "port": port,
                "mode": mode,
            }
            write_json(self.record_path(name), item)
            if previous:
                self.stop_path(name, previous).unlink(missing_ok=True)
            window = (
                self.settings.comfy_startup_seconds
                if name == "comfyui"
                else self.settings.startup_seconds
            )
            while monotonic() - started < window and process.poll() is None:
                if self.stop_path(name, item).is_file():
                    raise ServiceError("Arranque cancelado.")
                if self.healthy(name, item):
                    seconds = round(monotonic() - started, 3)
                    log.info("listo | %.3f s", seconds)
                    return {"message": "Servicio listo.", "seconds": seconds, "port": port}
                sleep(0.15)
            if process.poll() is not None:
                raise ServiceError("El proceso salió durante el arranque. Consulta el registro.")
            raise ServiceError("El servicio agotó el tiempo de arranque. Consulta el registro.")
        except BaseException:
            if item and self.process(name, item):
                self._stop(name, item, log)
            elif item is None and process.poll() is None:
                # The child has not been authorized to launch anything.
                process.kill()
                process.wait(timeout=5)
            raise

    def cancel_start(self, name):
        try:
            token = json.loads((self.root / f"{name}.starting").read_text("utf-8"))
            if UUID(hex=token).hex == token:
                self.stop_path(name, {"token": token}).touch()
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def request_cancel(self, name):
        item = self.record(name)
        if self.process(name, item):
            self.stop_path(name, item).touch()

    def stop(self, name, *, seconds=None):
        self.cancel_start(name)
        self.request_cancel(name)
        with file_lock(self.root / f"{name}.lock", (seconds or self.settings.shutdown_seconds) + 6):
            with lifecycle_log(self.settings, f"control-{name}") as log:
                item = self.record(name)
                if self.process(name, item):
                    return self._stop(name, item, log, seconds=seconds)
                if item:
                    self.stop_path(name, item).unlink(missing_ok=True)
                self.record_path(name).unlink(missing_ok=True)
                return {"message": "El servicio ya está detenido."}

    def _stop(self, name, item, log, *, seconds=None):
        started = monotonic()
        self.stop_path(name, item).touch()
        until = started + (seconds or self.settings.shutdown_seconds)
        forced = False
        while (proc := self.process(name, item)) is not None:
            if monotonic() >= until:
                # The outer venv redirector can have a separate controller child.
                workers = [
                    member
                    for member in self.family(name, item)
                    if self._is_worker(member, name, item)
                ]
                for member in reversed(workers):
                    try:
                        member.kill()
                        member.wait(timeout=5)
                    except psutil.NoSuchProcess:
                        pass
                if self.process(name, item):
                    try:
                        proc.kill()
                        proc.wait(timeout=5)
                    except psutil.NoSuchProcess:
                        pass
                forced = True
                break
            sleep(0.1)
        self.record_path(name).unlink(missing_ok=True)
        self.stop_path(name, item).unlink(missing_ok=True)
        seconds = round(monotonic() - started, 3)
        log.log(
            logging.WARNING if forced else logging.INFO,
            "parada | %.3f s | forzada=%s",
            seconds,
            forced,
        )
        return {"message": "Servicio detenido.", "seconds": seconds, "forced": forced}

    @staticmethod
    def _is_worker(process, name, item):
        try:
            return process.is_running() and process.cmdline()[1:] == arguments(name, item["token"])
        except psutil.Error:
            return False

    def start_studio(self, mode):
        with file_lock(self.root / "studio.lock"):
            api = self.start("api", mode)
            try:
                ui = self.start("vite", mode) if mode == "development" else api
            except (ServiceError, OSError):
                if not api.get("already_ready"):
                    self.stop("api")
                raise
        return ui | {
            "url": f"http://{HOST}:{ui['port']}",
            "open_browser": self.settings.open_browser,
        }

    def stop_studio(self):
        for name in SERVICES:
            self.cancel_start(name)
        # FastAPI drains its jobs before stopping any ComfyUI it started as a child.
        with file_lock(self.root / "studio.lock", self.settings.shutdown_seconds + 8):
            results = {
                "vite": self.stop("vite"),
                "api": self.stop("api", seconds=self.settings.shutdown_seconds * 2),
                "comfyui": self.stop("comfyui"),
            }
        return {"message": "Servicios de Studio detenidos.", "services": results}

    def diagnostics(self):
        from .telemetry import diagnostics

        return diagnostics(self)

    def report(self):
        from .telemetry import report

        return report(self)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=("start", "stop", "restart", "cancel", "status", "diagnose", "config")
    )
    parser.add_argument("target", choices=("studio", "comfyui"), nargs="?", default="studio")
    parser.add_argument("--dev", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.action == "config":
            path = settings_path()
            if not path.exists():
                write_json(path, load_settings().model_dump(mode="json"))
            print(json.dumps({"message": "Configuración local.", "path": str(path)}))
            return 0
        services = Services(load_settings())
        if args.action == "status":
            result = services.report()
        elif args.action == "diagnose":
            result = services.diagnostics()
        elif args.action == "cancel":
            for name in SERVICES if args.target == "studio" else ("comfyui",):
                services.cancel_start(name)
            result = {"message": "Cancelación solicitada."}
        elif args.target == "comfyui":
            result = (
                services.start("comfyui") if args.action == "start" else services.stop("comfyui")
            )
            if args.action == "restart":
                result = services.start("comfyui")
        else:
            result = services.stop_studio() if args.action in ("stop", "restart") else {}
            if args.action != "stop":
                result = services.start_studio("development" if args.dev else "production")
        print(json.dumps(result, ensure_ascii=False))
    except (ConfigError, ServiceError, OSError, psutil.Error) as exc:
        detail = str(exc) if isinstance(exc, (ConfigError, ServiceError)) else type(exc).__name__
        print(json.dumps({"error": detail}, ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
