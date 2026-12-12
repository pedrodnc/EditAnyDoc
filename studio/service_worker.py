"""Run one authenticated, contained service and cooperate with the controller."""

import ctypes
import os
import shutil
import subprocess
import sys
from threading import Thread
from time import monotonic, sleep

import psutil

from .config import ROOT, load_settings
from .services import HIDDEN, HOST, SERVICES, ServiceError, Services, lifecycle_log
from .windows_job import contain_service


class SafeHandler:
    @staticmethod
    def configure(log):
        import logging

        class Events(logging.Handler):
            def emit(self, record):
                # Uvicorn exception messages can contain request data or file paths.
                kind = record.exc_info[0].__name__ if record.exc_info else "evento del servidor"
                log.log(record.levelno, "servidor | %s", kind)

        logger = logging.getLogger("uvicorn")
        logger.handlers[:] = [Events()]
        logger.propagate = False


def api(settings, stopping, mode, log):
    import uvicorn

    SafeHandler.configure(log)
    if mode == "production":
        os.environ["LDS_SERVE_DIST"] = "1"
    os.environ["LDS_MANAGED_API"] = "1"
    server = uvicorn.Server(
        uvicorn.Config(
            "studio.app:app",
            host=HOST,
            port=settings.api_port,
            access_log=False,
            log_config=None,
            timeout_graceful_shutdown=max(1, settings.shutdown_seconds // 2),
        )
    )

    def watch():
        while not stopping.is_file():
            sleep(0.1)
        server.should_exit = True

    Thread(target=watch, daemon=True).start()
    server.run()
    if not server.started and not stopping.is_file():
        raise ServiceError("Uvicorn no inició.")


def comfy_command(settings):
    runtime = settings.comfy_runtime
    for name in ("input", "temp", "output", "user"):
        (runtime / name).mkdir(parents=True, exist_ok=True)
    config = runtime / "extra_model_paths.yaml"
    base = settings.comfy_models.as_posix().replace("'", "''")
    config.write_text(
        f"studio:\n  base_path: '{base}'\n  diffusion_models: diffusion_models\n"
        "  text_encoders: text_encoders\n  vae: vae\n  loras: loras\n",
        encoding="utf-8",
    )
    return [
        str(settings.comfy_python),
        "-s",
        "ComfyUI/main.py",
        "--listen",
        HOST,
        "--port",
        str(settings.comfy_port),
        "--offline",
        "--disable-all-custom-nodes",
        "--disable-auto-launch",
        "--disable-assets",
        "--disable-metadata",
        "--disable-product-tips",
        "--preview-method",
        "none",
        "--extra-model-paths-config",
        str(config),
        *[
            value
            for key in ("input", "temp", "output", "user")
            for value in (f"--{key}-directory", str(runtime / key))
        ],
    ]


def console_interrupt(pid):
    # This helper attaches to the fresh, private console created for ComfyUI.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.FreeConsole()
    if not kernel.AttachConsole(pid):
        return 1
    try:
        if not kernel.SetConsoleCtrlHandler(None, True):
            return 1
        if not kernel.GenerateConsoleCtrlEvent(0, 0):  # CTRL_C_EVENT
            return 1
        sleep(0.2)
        return 0
    finally:
        kernel.FreeConsole()


def engine(name, settings, stopping):
    if name == "vite":
        command = [shutil.which("node.exe"), "scripts/dev-service.mjs"]
        cwd = ROOT / "frontend"
        flags = HIDDEN
        startup = None
    else:
        command = comfy_command(settings)
        cwd = settings.comfy_install
        flags = subprocess.CREATE_NEW_CONSOLE
        startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
    env = os.environ | {
        "LDS_API_PORT": str(settings.api_port),
        "LDS_VITE_PORT": str(settings.vite_port),
    }
    # Engine consoles can contain prompts and paths. Keep only the lifecycle record.
    child = subprocess.Popen(
        command,
        cwd=cwd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
        creationflags=flags,
        startupinfo=startup,
    )
    try:
        while child.poll() is None:
            if stopping.is_file():
                if name == "vite":
                    child.stdin.close()
                else:
                    subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "studio.service_worker",
                            "interrupt",
                            str(child.pid),
                        ],
                        cwd=ROOT,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=HIDDEN,
                        timeout=4,
                        check=False,
                    )
                # The controller applies the bounded fallback to the contained job.
                child.wait()
                return
            sleep(0.15)
        if not stopping.is_file():
            raise ServiceError(f"El motor terminó con código {child.returncode}.")
    finally:
        if child.stdin:
            child.stdin.close()


def run(name, token):
    settings = load_settings()
    services = Services(settings)
    deadline = monotonic() + 8
    item = None
    while monotonic() < deadline:
        candidate = services.record(name)
        if candidate and candidate["token"] == token and services.process(name, candidate):
            current = psutil.Process()
            if candidate["pid"] in {current.pid, current.ppid()}:
                item = candidate
                break
        sleep(0.05)
    if item is None:
        return 1
    stopping = services.stop_path(name, item)
    with lifecycle_log(settings, name) as log:
        try:
            contain_service()
            if stopping.is_file():
                return 0
            log.info("proceso inicializado")
            if name == "api":
                api(settings, stopping, item["mode"], log)
            else:
                engine(name, settings, stopping)
            log.info("parada ordenada")
        except (Exception, SystemExit) as exc:
            detail = str(exc) if isinstance(exc, ServiceError) else type(exc).__name__
            log.error("fallo del proceso | %s", detail)
            return 1
    return 0


if __name__ == "__main__" and len(sys.argv) == 3:
    role, value = sys.argv[1:]
    if role == "interrupt":
        sys.exit(console_interrupt(int(value)))
    if role in SERVICES:
        sys.exit(run(role, value))
