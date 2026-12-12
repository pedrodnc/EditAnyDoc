"""Read-only local diagnostics. The process inventory contains IDs and resource counters."""

import importlib.metadata
import shutil
import sys

import psutil

from .resources import MIB, GpuCoordinator, number, nvidia_rows
from .services import SERVICES, ServiceError, get_json


def disk_free(path):
    directory = next((p for p in (path, *path.parents) if p.is_dir()), None)
    if directory is None:
        return None
    try:
        return shutil.disk_usage(directory).free // MIB
    except OSError:
        return None


def report(services):
    settings = services.settings
    status = {name: services.status(name) for name in SERVICES}
    coordinator = GpuCoordinator()
    groups = {}
    for name in SERVICES:
        for process in services.family(name, services.record(name)):
            groups[process.pid] = (name, process)
    for _, process in groups.values():
        try:
            process.cpu_percent()
        except psutil.Error:
            pass
    cpu = psutil.cpu_percent(interval=0.15)
    processes = []
    for pid, (name, process) in groups.items():
        try:
            processes.append(
                {
                    "pid": pid,
                    "service": name,
                    "cpu_pct": process.cpu_percent(),
                    "ram_mib": round(process.memory_info().rss / MIB, 1),
                }
            )
        except psutil.Error:
            continue
    monitoring = coordinator.snapshot(
        None, studio_pids={pid: name for pid, (name, _) in groups.items()}
    )
    util = nvidia_rows("--query-gpu=index,utilization.gpu,driver_model.current")
    utilization = {number(row[0]): (number(row[1]), row[2]) for row in util or [] if len(row) == 3}
    for gpu in monitoring["gpus"]:
        gpu["utilization_pct"], gpu["driver_model"] = utilization.get(gpu["index"], (None, None))
    api = status["api"]
    jobs = get_json(api["port"], "/api/runtime") if api["state"] == "ready" else None
    return monitoring | {
        "services": status,
        "cpu_pct": cpu,
        "studio_processes": processes,
        "jobs": jobs,
        "work_free_mib": disk_free(settings.work_dir),
        "export_free_mib": disk_free(settings.catalog_dir),
        "models_free_mib": disk_free(settings.comfy_models),
        "work_dir": str(settings.work_dir),
        "export_dir": str(settings.catalog_dir),
        "log_dir": str(settings.log_dir),
        "start_on_launcher_open": settings.start_on_launcher_open,
    }


def diagnostics(services):
    from .ocr import OcrService
    from .restoration import RestorationService
    from .storage import DocumentStore

    settings = services.settings
    result = report(services)
    result["checks"] = [
        f"Python del proyecto: {sys.version.split()[0]}",
        "uv: " + ("en PATH" if shutil.which("uv.exe") else "no localizado en PATH"),
    ]
    for package in ("fastapi", "uvicorn", "pymupdf", "psutil"):
        try:
            version = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            version = "no instalado"
        result["checks"].append(f"{package}: {version}")
    for name in SERVICES:
        try:
            services.dependencies(name, "production")
        except ServiceError as exc:
            result["checks"].append(f"{name}: {exc}")
        else:
            result["checks"].append(f"{name}: archivos requeridos encontrados")
        item = result["services"][name]
        result["checks"].append(f"{name} · puerto {item['port']}: {item['state']}")
    store = DocumentStore(settings.work_dir)
    ocr = OcrService(store, settings=settings)
    restoration = RestorationService(store, ocr, settings=settings)
    packages = settings.ocr_python.parent.parent / "Lib/site-packages"
    ocr_ready = ocr.available() and all(
        (packages / name).is_dir() for name in ("paddle", "paddleocr")
    )
    result["checks"].append(
        "OCR: " + ("entorno y pesos encontrados" if ocr_ready else "faltan dependencias o pesos")
    )
    for engine in restoration.engines():
        availability = (
            "archivos encontrados" if engine["available"] else "faltan dependencias o pesos"
        )
        result["checks"].append(f"{engine['name']}: {availability}")
    result["checks"].append(
        "GPU NVIDIA: "
        + ("telemetría disponible" if result["gpus"] else "sin lectura de nvidia-smi")
    )
    result["checks"].append(
        f"Espacio libre en MiB · trabajo {result['work_free_mib']} · "
        f"exportaciones {result['export_free_mib']} · modelos {result['models_free_mib']}"
    )
    return result
