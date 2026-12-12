"""Read local resource telemetry and coordinate Studio's own CUDA work."""

import csv
import json
import subprocess
from collections import defaultdict
from pathlib import Path
from threading import Lock
from time import monotonic

import psutil
from fastapi import HTTPException

WINDOWS_EPOCH_TICKS = 621355968000000000
MIB = 1024**2
# Admission floors prevent attempts under obvious pressure. They do not predict model peaks.
FLOORS = {"swinir": 3072, "comfyui": 4096}


def managed_listener(runtime: Path, port: int):
    try:
        state = json.loads((runtime / "process.json").read_text("utf-8-sig"))
        pid = int(state["id"])
        process = psutil.Process(pid)
        ticks = process.create_time() * 10_000_000 + WINDOWS_EPOCH_TICKS
        if abs(ticks - int(state["started"])) > 20_000:
            return None
        python = Path.home() / "AI" / "tools" / "ComfyUI" / "python_embeded" / "python.exe"
        if Path(process.exe()).resolve() != python.resolve():
            return None
        if any(
            conn.status == psutil.CONN_LISTEN and conn.laddr == ("127.0.0.1", port)
            for conn in process.net_connections(kind="tcp4")
        ):
            return pid
    except (OSError, ValueError, KeyError, TypeError, psutil.Error):
        pass
    return None


def nvidia_rows(query):
    try:
        result = subprocess.run(
            ["nvidia-smi", query, "--format=csv,noheader,nounits"],
            check=True,
            capture_output=True,
            text=True,
            timeout=2,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return list(csv.reader(result.stdout.splitlines(), skipinitialspace=True))
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None


def number(value):
    try:
        return int(value)
    except ValueError:
        return None


class GpuCoordinator:
    def __init__(self):
        self.lock = Lock()
        self.owner = None
        self.workers = set()
        self.last = (-float("inf"), None)

    def reserve(self, engine):
        with self.lock:
            if self.owner:
                raise HTTPException(
                    409, f"GPU reservada por {self.owner}. Espera o cancela ese trabajo."
                )
            self.owner = engine

    def release(self, engine):
        with self.lock:
            if self.owner == engine:
                self.owner = None

    def worker(self, pid, active):
        with self.lock:
            (self.workers.add if active else self.workers.discard)(pid)

    def devices(self):
        with self.lock:
            sampled, devices = self.last
        if monotonic() - sampled < 3:
            return devices
        rows = nvidia_rows("--query-gpu=index,uuid,memory.total,memory.used,memory.free")
        devices = [
            {
                "index": number(index),
                "uuid": uuid,
                "total_mib": number(total),
                "used_mib": number(used),
                "free_mib": number(free),
            }
            for index, uuid, total, used, free in (row for row in rows or [] if len(row) == 5)
            if index.isdecimal()
        ]
        with self.lock:
            self.last = (monotonic(), devices)
        return devices

    def require_headroom(self, engine):
        devices = self.devices()
        free = devices[0]["free_mib"] if len(devices) == 1 else None
        if free is not None and free < FLOORS[engine]:
            raise HTTPException(
                503,
                f"GPU con {free} MiB libres globales. Se requieren {FLOORS[engine]} MiB "
                "para intentar este trabajo. El editor sigue disponible.",
            )

    def snapshot(self, comfy_pid, *, studio_pids=None):
        devices = self.devices()
        compute = nvidia_rows("--query-compute-apps=gpu_uuid,pid,used_memory")
        with self.lock:
            owner, workers = self.owner, set(self.workers)
        managed = dict(studio_pids or {})
        if comfy_pid is not None:
            managed[comfy_pid] = "comfyui"
        for pid in workers:
            try:
                managed.update(
                    {child.pid: "swinir" for child in psutil.Process(pid).children(True)}
                )
            except psutil.Error:
                pass
            managed[pid] = "swinir"
        processes = defaultdict(dict)
        for row in compute or []:
            if len(row) == 3 and row[1].isdecimal():
                uuid, pid, used = row
                processes[int(pid)][uuid] = number(used)
        work = []
        for pid in sorted(processes.keys() | managed.keys()):
            try:
                rss = round(psutil.Process(pid).memory_info().rss / MIB, 1)
            except psutil.Error:
                rss = None
            work.append(
                {
                    "pid": pid,
                    "studio_engine": managed.get(pid),
                    "vram_mib": processes.get(pid, {}),
                    "ram_working_set_mib": rss,
                }
            )
        ram = psutil.virtual_memory()
        return {
            "gpu_owner": owner,
            "gpus": devices,
            "compute_inventory_available": compute is not None,
            "external_compute_detected": any(pid not in managed for pid in processes),
            "processes": work,
            "ram": {"total_mib": ram.total // MIB, "available_mib": ram.available // MIB},
            "admission_floor_mib": FLOORS,
        }
