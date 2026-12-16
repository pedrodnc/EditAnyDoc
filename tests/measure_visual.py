"""Run the Phase 4 visual benchmark against Studio and its dedicated ComfyUI."""

import argparse
import ctypes
import io
import json
import math
import re
import subprocess
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep
from urllib.request import Request, urlopen

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageStat

STUDIO = "http://127.0.0.1:8000"
COMFY = "http://127.0.0.1:8188"
RUNTIME = Path.home() / "AI" / "work" / "local-document-studio-comfyui"
OUT = Path.home() / "AI" / "work" / "local-document-studio-phase4-benchmark"
SEED = 41027
ACTIVE = {"queued", "running", "cancelling"}
TITLE = (
    "A clean graphic poster in two inks, warm cream paper and dark forest green. "
    "Exactly two large words with crisp block letters: 'ATLAS LUNAR'. "
    "Above the title draw a single crescent. Flat print design; no other text."
)
PHOTO = (
    "Photorealistic landscape photograph of a red cabin with one chimney beside a still lake "
    "with dark fir trees and a pale mountain, on a clear autumn morning. Fine natural details."
)
EDIT = (
    "Change only the large turquoise circle to crimson red. "
    "Keep the cream background, navy frame and the three small golden squares exactly as they are."
)
STYLE = (
    "Restyle the poster as a hand-printed linocut. Keep the circular motif and three distinct "
    "squares in their original positions and maintain the frame. Do not add any lettering."
)
RESTORE = (
    "Restore this landscape photograph: remove JPEG artifacts and slight blur, preserve the "
    "cabin, chimney, trees and mountain, keep the same framing and natural colors."
)


def graphic():
    image = Image.new("RGB", (1024, 1024), "#f6e8ce")
    draw = ImageDraw.Draw(image)
    draw.rectangle((100, 100, 923, 923), outline="#182c49", width=25)
    draw.ellipse((302, 196, 722, 616), fill="#1eab9d")
    for x in (296, 459, 622):
        draw.rectangle((x, 694, x + 106, 800), fill="#d99818")
    return image


def png(image):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def http(base, path, *, payload=None, data=None, media="application/json", method=None):
    if payload is not None:
        data = json.dumps(payload).encode()
    headers = {"Content-Type": media, "X-Document-Studio": "1"}
    with urlopen(
        Request(base + path, data=data, headers=headers, method=method), timeout=12
    ) as res:
        return res.read()


def get(path, **kwargs):
    return json.loads(http(STUDIO, "/api/visual" + path, **kwargs))


def upload(image):
    return get("/images", data=png(image), media="image/png")["id"]


class MemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        *[
            (name, ctypes.c_size_t)
            for name in (
                "PeakWorkingSetSize",
                "WorkingSetSize",
                "QuotaPeakPagedPoolUsage",
                "QuotaPagedPoolUsage",
                "QuotaPeakNonPagedPoolUsage",
                "QuotaNonPagedPoolUsage",
                "PagefileUsage",
                "PeakPagefileUsage",
            )
        ],
    ]


def windows_working_set(pid) -> Callable[[], float]:
    kernel = ctypes.WinDLL("Kernel32", use_last_error=True)
    open_process = kernel.OpenProcess
    open_process.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    open_process.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    counters = kernel.K32GetProcessMemoryInfo
    counters.argtypes = [wintypes.HANDLE, ctypes.POINTER(MemoryCounters), wintypes.DWORD]

    def read():
        handle = open_process(0x1000, False, pid)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            values = MemoryCounters(cb=ctypes.sizeof(MemoryCounters))
            if not counters(handle, ctypes.byref(values), values.cb):
                raise ctypes.WinError(ctypes.get_last_error())
            return round(values.WorkingSetSize / 1024**2, 1)
        finally:
            kernel.CloseHandle(handle)

    return read


def gpu_used():
    value = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
        timeout=5,
    )
    return int(value.splitlines()[0].strip())


def degrade(image):
    distorted = image.filter(ImageFilter.GaussianBlur(radius=1.65))
    jpeg = io.BytesIO()
    distorted.save(jpeg, "JPEG", quality=16)
    return Image.open(jpeg).convert("RGB")


def contact_sheet(out, rows):
    fonts = Path.home().anchor + "\\Windows\\Fonts\\segoeui.ttf"
    font = ImageFont.truetype(fonts, 17) if Path(fonts).is_file() else ImageFont.load_default(17)
    grid = Image.new("RGB", (1056, 380 * len(rows)), "#151c24")
    draw = ImageDraw.Draw(grid)
    for index, (name, *images) in enumerate(rows):
        offset = index * 380
        draw.text((10, offset + 8), name, fill="white", font=font)
        for column, (label, image) in enumerate(images):
            x = 10 + 352 * column
            draw.text((x, offset + 36), label, fill="#bfd0dc", font=font)
            tile = ImageOps.contain(image, (336, 310))
            grid.paste(tile, (x, offset + 64))
    grid.save(out / "comparativas.png")


def fidelity(out):
    scores = {}
    original = Image.open(out / "motivo-original.png").convert("RGB")
    mask = Image.new("L", original.size, 255)
    ImageDraw.Draw(mask).rectangle((278, 172, 746, 640), fill=0)
    for size in (512, 1536):
        path = out / f"color-{size}.png"
        if path.exists():
            result = Image.open(path).convert("RGB").resize(original.size, Image.Resampling.LANCZOS)
            outside = ImageStat.Stat(ImageChops.difference(original, result), mask=mask).mean
            scores[f"color-{size}"] = {
                "outside_target_mae_0_255": round(sum(outside) / 3, 3),
                "circle_center_rgb": result.getpixel((512, 400)),
            }
    restored = out / "restauracion-creativa-1024.png"
    if restored.exists():
        target = Image.open(out / "paisaje-1024.png").convert("RGB")
        versions = {"input": out / "paisaje-degradado.png", "output": restored}
        scores["restauracion-creativa-1024"] = {}
        for variant, path in versions.items():
            error = ImageChops.difference(target, Image.open(path).convert("RGB"))
            mse = sum(value**2 for value in ImageStat.Stat(error).rms) / 3
            scores["restauracion-creativa-1024"][variant + "_psnr_db"] = (
                round(10 * math.log10(255**2 / mse), 3) if mse else None
            )
    return scores


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--smoke", action="store_true", help="Solo 512 px, generación y edición.")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    runtime = json.loads((RUNTIME / "process.json").read_text("utf-8-sig"))
    stats = json.loads(http(COMFY, "/system_stats"))
    if not get("/status")["ready"]:
        raise SystemExit("Estudio IA no detectó el modelo.")
    working_set = windows_working_set(runtime["id"])
    report = {"system": stats["system"], "devices": stats["devices"], "cases": []}
    report["system"].pop("argv", None)
    log = RUNTIME / "stderr.log"
    rows = []

    def report_update():
        (args.out / "metrics.json").write_text(json.dumps(report, indent=2), "utf-8")

    def exercise(label, prompt, size, source=None, *, cancel=False):
        source_id = upload(source) if source else None
        config = {
            "workflow": "edit" if source_id else "generate",
            "source_id": source_id,
            "model": "flux2-klein-4b",
            "authorized": True,
            "prompt": prompt,
            "width": size,
            "height": size,
            "seed": SEED + (label == "recuperacion-512"),
        }
        baseline = (gpu_used(), working_set())
        samples = []
        sample_errors = []
        done = Event()

        def sample():
            while not done.is_set():
                try:
                    samples.append((gpu_used(), working_set()))
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    sample_errors.append(type(error).__name__)
                done.wait(0.17)

        worker = Thread(target=sample, daemon=True)
        worker.start()
        log_offset = log.stat().st_size
        t0 = monotonic()
        progress = []
        cancel_at = None
        try:
            accepted = get("/jobs", payload=config)
            addr = "/jobs/" + accepted["id"]
            while True:
                job = get(addr)
                if job["status"] not in ACTIVE:
                    break
                if not progress or progress[-1][1] != job["progress"]:
                    progress.append([round(monotonic() - t0, 3), job["progress"]])
                if cancel and cancel_at is None and job["status"] == "running":
                    cancel_at = monotonic()
                    get(addr, method="DELETE")
                if monotonic() - t0 > 1000:
                    raise RuntimeError(f"Tiempo agotado para {label}")
                sleep(0.20)
        finally:
            done.set()
            worker.join()
        elapsed = round(monotonic() - t0, 3)
        with log.open("rb") as stream:
            stream.seek(log_offset)
            lines = stream.read().decode("utf-8", "replace")
        inference = re.findall(r"Prompt executed in ([0-9.]+) seconds", lines)
        case = {
            "name": label,
            "job": job,
            "wall_s": elapsed,
            "comfy_execution_s": float(inference[-1]) if inference else None,
            "first_sampler_step_s": next((t for t, percent in progress if percent > 10), None),
            "baseline_vram_mib": baseline[0],
            "peak_vram_mib": max([baseline[0], *(s[0] for s in samples)]),
            "baseline_ram_mib": baseline[1],
            "peak_ram_mib": max([baseline[1], *(s[1] for s in samples)]),
            "samples": len(samples),
            "sample_errors": sample_errors,
            "progress": progress,
            "cancel_s": round(monotonic() - cancel_at, 3) if cancel_at else None,
        }
        (args.out / f"{label}.log").write_text(lines, "utf-8")
        report["cases"].append(case)
        report_update()
        print(
            label, job["status"], elapsed, case["peak_vram_mib"], case["peak_ram_mib"], flush=True
        )
        if job["status"] != "completed":
            return None
        data = http(STUDIO, "/api/visual" + addr + "/result")
        (args.out / f"{label}.png").write_bytes(data)
        return Image.open(io.BytesIO(data)).convert("RGB")

    source = graphic()
    source.save(args.out / "motivo-original.png")
    art = exercise("cartel-512-frio", TITLE, 512)
    if art:
        rows.append(("Cartel · 512 px", ("Resultado", art)))
    result = exercise("color-512", EDIT, 512, source)
    if result:
        rows.append(("Edición · 512 px", ("Original", source), ("Resultado", result)))
    if not args.smoke:
        art = exercise("cartel-1024", TITLE, 1024)
        if art:
            rows.append(("Cartel · 1024 px", ("Resultado", art)))
        art = exercise("cartel-1536", TITLE, 1536)
        if art:
            rows.append(("Cartel · 1536 px", ("Resultado", art)))
        result = exercise("estilo-1024", STYLE, 1024, source)
        if result:
            rows.append(("Estilo · 1024 px", ("Original", source), ("Resultado", result)))
        result = exercise("color-1536", EDIT, 1536, source)
        if result:
            rows.append(("Edición · 1536 px", ("Original", source), ("Resultado", result)))
        photo = exercise("paisaje-1024", PHOTO, 1024)
        if photo:
            distorted = degrade(photo)
            distorted.save(args.out / "paisaje-degradado.png")
            restored = exercise("restauracion-creativa-1024", RESTORE, 1024, distorted)
            if restored:
                rows.append(
                    (
                        "Restauración creativa · 1024 px",
                        ("Referencia", photo),
                        ("Entrada degradada", distorted),
                        ("Resultado", restored),
                    )
                )
        exercise("cancelacion", TITLE, 1536, cancel=True)
        exercise("recuperacion-512", TITLE, 512)
        report["before_free"] = {"vram_mib": gpu_used(), "ram_mib": working_set()}
        http(COMFY, "/free", payload={"unload_models": True, "free_memory": True})
        sleep(3)
        report["after_free"] = {"vram_mib": gpu_used(), "ram_mib": working_set()}
    if rows:
        contact_sheet(args.out, rows)
    report["fidelity"] = fidelity(args.out)
    report_update()
    if any(
        entry["job"]["status"] != ("cancelled" if entry["name"] == "cancelacion" else "completed")
        for entry in report["cases"]
    ):
        raise SystemExit("Hay casos sin el estado final esperado. Consulta metrics.json.")


if __name__ == "__main__":
    main()
