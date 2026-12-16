"""Benchmark native visual graphs using a dedicated, isolated Studio ComfyUI service."""

import argparse
import hashlib
import io
import json
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import psutil
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps, ImageStat
from websockets.sync.client import connect

from studio.comfy import ComfyClient, execution_error
from studio.config import load_settings
from studio.resources import number, nvidia_rows
from studio.services import Services
from studio.visual_models import MODELS, make_graph, reference_name, weights_for
from tests.measure_visual import EDIT, PHOTO, graphic

MIB = 1024**2
SEED = 41027


def character():
    image = Image.new("RGB", (1024, 1024), "#d8d0b1")
    draw = ImageDraw.Draw(image)
    draw.ellipse((300, 240, 727, 760), fill="#008279", outline="#122335", width=16)
    draw.ellipse((421, 410, 459, 450), fill="#122335")
    draw.ellipse((561, 410, 599, 450), fill="#122335")
    draw.arc((447, 442, 576, 525), 20, 160, fill="#122335", width=8)
    draw.polygon(
        ((290, 300), (750, 300), (692, 242), (600, 242), (540, 80), (384, 242), (335, 242)),
        fill="#8a345d",
    )
    draw.rectangle((380, 605, 645, 683), fill="#f3a629")
    draw.rectangle((424, 665, 487, 820), fill="#f3a629")
    return image


def poster():
    image = graphic()
    ImageDraw.Draw(image).text(
        (512, 860), "ATLAS LUNAR", font=ImageFont.load_default(56), fill="#182c49", anchor="mm"
    )
    return image


def cases(out, photo):
    images = {"motivo": graphic(), "personaje": character(), "cartel": poster(), "foto": photo}
    for key, image in images.items():
        image.save(out / f"entrada-{key}.png")
    return (
        ("color-frio", 512, ("motivo",), EDIT),
        ("color-caliente", 512, ("motivo",), EDIT),
        (
            "objeto",
            1024,
            ("motivo",),
            "Replace only the large turquoise circle with a turquoise star. "
            "Keep the navy frame and the three small golden squares exactly unchanged.",
        ),
        (
            "estilo",
            1024,
            ("motivo",),
            "Restyle the poster as a hand-printed linocut. "
            "Keep the circle, three squares, positions and frame. No lettering.",
        ),
        (
            "luz",
            768,
            ("foto",),
            "Make this scene look like late afternoon, with warm sunlight falling from the right "
            "and a cool blue shadow. Preserve the cabin, chimney, trees and mountain.",
        ),
        (
            "fondo",
            1024,
            ("foto",),
            "Replace the background mountain with two snowy peaks. "
            "Preserve the cabin, lake, nearby trees and the framing.",
        ),
        (
            "personaje",
            1024,
            ("personaje",),
            "Show the same original green character seated on a beach, "
            "with the same face, purple angular hat and yellow scarf.",
        ),
        (
            "referencias",
            768,
            ("foto", "personaje"),
            "Put the original teal character in image 2 with the purple hat and gold scarf in "
            "the foreground of the lake photograph in image 1. Keep the cabin and its setting.",
        ),
        (
            "texto",
            1024,
            ("cartel",),
            "Replace the title ATLAS LUNAR with exactly two words, 'ORBITA AZUL'. "
            "Keep the three squares, turquoise circle and frame. Add no other text.",
        ),
        ("color-1536", 1536, ("motivo",), EDIT),
    ), images


def monitor(client, process):
    device = client.request("/system_stats")["devices"][0]
    gpu = nvidia_rows("--query-gpu=memory.used,utilization.gpu") or []
    apps = nvidia_rows("--query-compute-apps=pid,used_memory") or []
    vram_pid = next((number(row[1]) for row in apps if row[0] == str(process.pid)), None)
    return {
        "rss_mib": process.memory_info().rss / MIB,
        "ram_free_mib": psutil.virtual_memory().available / MIB,
        "vram_global_mib": number(gpu[0][0]) if gpu else None,
        "gpu_utilization_pct": number(gpu[0][1]) if gpu else None,
        "vram_pid_mib": vram_pid,
        "torch_reserved_mib": device["torch_vram_total"] / MIB,
    }


def run_case(client, runtime, process, model, profile, name, size, refs, images, prompt):
    uid = uuid4()
    prefix = "lds-" + uid.hex
    inputs = []
    settings = {
        "model": model,
        "profile": profile,
        "workflow": "edit" if refs else "generate",
        "prompt": prompt,
        "width": size,
        "height": size,
        "seed": SEED + (name == "color-caliente"),
        "source_id": refs[0] if refs else None,
        "reference_ids": refs[1:],
    }
    graph, digest = make_graph({"id": str(uid), "settings": settings})
    for i, key in enumerate(refs):
        path = runtime / "input" / reference_name(prefix, i)
        image = images[key].copy()
        image.thumbnail((size, size), Image.Resampling.LANCZOS)
        image.save(path)
        inputs.append(path)
    result = None
    params = MODELS[model].profiles[profile]
    entry = {
        "case": name,
        "phase": "cold" if name == "color-frio" else "warm",
        "settings": settings,
        "steps": params.steps,
        "cfg": params.cfg,
        "batch_size": 1,
        "sampler": "euler",
        "scheduler": "flux2" if model == "flux2-klein-4b" else "simple",
        "quantization": MODELS[model].quantization,
        "workflow_sha256": digest,
        "weights": weights_for(model, profile),
        "baseline": monitor(client, process),
    }
    samples = [entry["baseline"]]
    started = monotonic()
    sample_at = started
    try:
        with connect(f"{client.socket_url}?clientId={uid}", proxy=None, open_timeout=3) as socket:
            client.submit(str(uid), graph)
            deadline = started + 900
            while monotonic() < deadline:
                try:
                    event = json.loads(socket.recv(timeout=0.25))
                except (TimeoutError, ValueError):
                    event = {}
                data = event.get("data", {})
                if data.get("prompt_id") == str(uid):
                    kind = event.get("type")
                    elapsed = round(monotonic() - started, 3)
                    if kind == "executing" and data.get("node") == "11":
                        entry.setdefault("before_sampler_s", elapsed)
                    if kind == "progress" and data.get("node") == "11":
                        entry.setdefault("first_step_s", elapsed)
                    if kind == "execution_cached" and "11" in data.get("nodes", []):
                        entry["sampler_cached"] = True
                    if kind == "execution_error":
                        entry["exception_type"] = data.get("exception_type")
                if monotonic() >= sample_at:
                    samples.append(monitor(client, process))
                    sample_at = monotonic() + 0.50
                if history := client.history(str(uid)):
                    status = history["status"]
                    if not status.get("completed"):
                        raise execution_error(status["messages"])
                    timestamps = {
                        key: data["timestamp"]
                        for key, data in status["messages"]
                        if "timestamp" in data
                    }
                    entry["execution_s"] = (
                        timestamps["execution_success"] - timestamps["execution_start"]
                    ) / 1000
                    entry["sampler_decode_estimate_s"] = (
                        round(monotonic() - started - entry.get("before_sampler_s", 0), 3)
                        if "before_sampler_s" in entry
                        else None
                    )
                    result = client.result(history["outputs"]["13"]["images"][0], prefix)
                    with Image.open(io.BytesIO(result)) as saved:
                        if saved.size != (size, size):
                            raise ValueError(f"Dimensiones devueltas: {saved.size}")
                    entry["sha256"] = hashlib.sha256(result).hexdigest()
                    break
            else:
                client.cancel(str(uid))
                raise TimeoutError(name)
    except Exception as exc:
        entry["error"] = {
            "type": type(exc).__name__,
            "code": getattr(exc, "code", None),
            "message": str(exc),
        }
        result = None
    finally:
        for path in [*inputs, *(runtime / "output").glob(prefix + "_*.png")]:
            path.unlink(missing_ok=True)
    entry["wall_s"] = round(monotonic() - started, 3)
    entry["peak"] = {
        field: max((sample[field] for sample in samples if sample[field] is not None), default=None)
        for field in ("rss_mib", "vram_global_mib", "vram_pid_mib", "torch_reserved_mib")
    }
    entry["min_free_ram_mib"] = min(sample["ram_free_mib"] for sample in samples)
    entry["samples"] = len(samples)
    return entry, result


def comparisons(out, suite, images):
    folders = sorted(
        path for path in out.iterdir() if path.is_dir() and (path / "metrics.json").is_file()
    )
    cell = 245
    canvas = Image.new("RGB", (cell * (len(folders) + 1), cell * len(suite)), "#181e25")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(13)
    for row, (name, _, refs, _) in enumerate(suite):
        for col, folder in enumerate([None, *folders]):
            x, y = col * cell, row * cell
            draw.text(
                (x + 8, y + 6), name if folder is None else folder.name, font=font, fill="white"
            )
            path = folder / (name + ".png") if folder else None
            image = (
                images[refs[0]] if path is None else Image.open(path) if path.is_file() else None
            )
            if image is not None:
                canvas.paste(ImageOps.contain(image, (cell - 12, cell - 30)), (x + 6, y + 24))
                if path:
                    image.close()
    canvas.save(out / "comparativas.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--profile", default="default")
    parser.add_argument("--only", nargs="+")
    parser.add_argument(
        "--photo", type=Path, help="PNG fotográfico sintético previo, con su hash en el informe."
    )
    args = parser.parse_args()
    settings = load_settings()
    client = ComfyClient(settings.comfy_port, services=Services(settings))
    if not client.idle():
        raise SystemExit("La instancia dedicada está ocupada.")
    process = psutil.Process(client.managed_pid())
    inventory = client.inventory()
    files = weights_for(args.model, args.profile)
    if any(file not in inventory["inventory"].get(folder, []) for folder, file in files.items()):
        raise SystemExit("El perfil necesita pesos adicionales.")
    args.out.mkdir(parents=True, exist_ok=True)
    destination = args.out / (
        args.model + ("-" + args.profile if args.profile != "default" else "")
    )
    destination.mkdir(exist_ok=True)
    if args.photo:
        with Image.open(args.photo) as fixture:
            photo = fixture.convert("RGB")
    else:
        if args.model != "flux2-klein-4b":
            raise SystemExit("Pasa la fotografía sintética que generó el benchmark de FLUX.")
        info, data = run_case(
            client,
            settings.comfy_runtime,
            process,
            args.model,
            args.profile,
            "foto-fixture",
            1024,
            (),
            {},
            PHOTO,
        )
        if not data:
            raise SystemExit(info)
        photo = Image.open(io.BytesIO(data)).convert("RGB")
    client.release_if_idle()
    sleep(2)
    suite, images = cases(args.out, photo)
    report = {
        "comfyui_version": inventory["version"],
        "pid": process.pid,
        "files_bytes": {
            folder: (settings.comfy_models / folder / file).stat().st_size
            for folder, file in files.items()
        },
        "fixture_sha256": {
            key: hashlib.sha256((args.out / f"entrada-{key}.png").read_bytes()).hexdigest()
            for key in images
        },
        "cases": [],
    }
    for name, size, refs, prompt in suite:
        if args.only and name not in args.only:
            continue
        if len(refs) > MODELS[args.model].references:
            report["cases"].append({"case": name, "skipped": "references"})
            continue
        entry, result = run_case(
            client,
            settings.comfy_runtime,
            process,
            args.model,
            args.profile,
            name,
            size,
            refs,
            images,
            prompt,
        )
        if result:
            (destination / f"{name}.png").write_bytes(result)
            if name.startswith("color"):
                with Image.open(io.BytesIO(result)) as edited:
                    original = images["motivo"].resize(edited.size, Image.Resampling.LANCZOS)
                    mask = Image.new("L", (1024, 1024), 255)
                    ImageDraw.Draw(mask).rectangle((278, 172, 746, 640), fill=0)
                    delta = ImageChops.difference(original, edited.convert("RGB"))
                    entry["outside_target_mae"] = round(
                        sum(ImageStat.Stat(delta, mask.resize(edited.size)).mean) / 3, 3
                    )
        report["cases"].append(entry)
        (destination / "metrics.json").write_text(json.dumps(report, indent=2), "utf-8")
        print(args.model, name, entry.get("error", entry["wall_s"]), flush=True)
        if entry.get("error"):
            break
    report["before_free"] = monitor(client, process)
    client.release_if_idle()
    sleep(2)
    report["after_free"] = monitor(client, process)
    (destination / "metrics.json").write_text(json.dumps(report, indent=2), "utf-8")
    comparisons(args.out, suite, images)
    if any("error" in entry for entry in report["cases"]):
        raise SystemExit("La tanda registró un error de inferencia.")


if __name__ == "__main__":
    main()
