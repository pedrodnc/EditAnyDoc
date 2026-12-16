"""Benchmark restoration on reproducible fictional scans. Writes only to a chosen directory."""

import argparse
import hashlib
import io
import json
import random
import subprocess
from pathlib import Path
from time import perf_counter

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from studio.ocr import OcrService
from studio.restoration import Settings
from studio.storage import DocumentStore

LINES = (
    "ATLAS DE LUZ",
    "Estación Linar · catálogo ficticio",
    "Lámina 07: señal, brújula y cañón",
    "Águila núm. 15 — lote B8",
    "¿Quién midió 3,25 cm? ¡Lucía!",
    "Código: Z0 O1 l5 S8 B6",
    "Ñandú, pingüino y acción. Valor: 17 %",
)
CASES = (
    ("jpeg", (820, 610), 23, 0, 0.1, 0),
    ("sombra_ruido", (1480, 1030), 43, 13, 0.45, 80),
    ("desenfoque_hd", (2180, 1620), 55, 7, 1.7, 36),
)


def fixture(size, quality, noise, blur, shadow):
    width, height = size
    image = Image.new("RGB", size, "#f5f2ea")
    draw = ImageDraw.Draw(image)
    draw.rectangle((30, 30, width - 30, height - 30), outline="#3d566c", width=2)
    draw.rectangle((49, 48, width - 50, 124), fill="#243f57")
    font_file = Path("C:/Windows/Fonts/segoeui.ttf")
    draw.text((64, 64), LINES[0], font=ImageFont.truetype(font_file, 35), fill="white")
    for n, line in enumerate(LINES[1:]):
        font_size = [26, 22, 18, 15, 13, 12][n]
        draw.text(
            (63, 165 + n * 37), line, font=ImageFont.truetype(font_file, font_size), fill="#292f3e"
        )
    origin = (width - 210, height - 170)
    draw.ellipse((*origin, origin[0] + 85, origin[1] + 85), outline="#ad5244", width=5)
    draw.polygon(
        [
            (origin[0] + 42, origin[1] + 7),
            (origin[0] + 70, origin[1] + 67),
            (origin[0] + 10, origin[1] + 56),
        ],
        fill="#3b6373",
    )
    fractions = [round(shadow * (x / width) ** 2) for x in range(width)]
    shade = Image.frombytes("L", (width, 1), bytes(fractions)).resize(size)
    degraded = ImageChops.subtract(image, Image.merge("RGB", (shade, shade, shade)))
    if noise:
        rng = random.Random(217)
        field = bytes(max(0, min(255, round(rng.gauss(128, noise)))) for _ in range(width * height))
        plane = Image.frombytes("L", size, field)
        degraded = ImageChops.add(degraded, Image.merge("RGB", (plane, plane, plane)), offset=-128)
    degraded = degraded.filter(ImageFilter.GaussianBlur(blur))
    buffer = io.BytesIO()
    degraded.save(buffer, "JPEG", quality=quality)
    return image, Image.open(io.BytesIO(buffer.getvalue())).convert("RGB")


def distance(source, target):
    row = list(range(len(target) + 1))
    for index, value in enumerate(source, 1):
        next_row = [index]
        for j, other in enumerate(target, 1):
            next_row.append(min(row[j] + 1, next_row[-1] + 1, row[j - 1] + (value != other)))
        row = next_row
    return row[-1]


def score(result):
    actual = " ".join(
        text for region in result["regions"] if (text := " ".join(region["text"].split()))
    )
    expected = " ".join(LINES)
    return {
        "cer": round(distance(expected, actual) / len(expected), 5),
        "wer": round(distance(expected.split(), actual.split()) / len(expected.split()), 5),
        "transcription": actual,
        "ocr_ms": result["inference_ms"],
        "ocr_peak_mib": result["peak_mib"],
    }


def recognition(path, ocr):
    with Image.open(path) as image:
        image.thumbnail((1600, 2200), Image.Resampling.LANCZOS)
        resized = io.BytesIO()
        image.save(resized, "PNG")
    process = subprocess.run(
        ocr.worker_command("es"),
        input=resized.getvalue(),
        capture_output=True,
        check=True,
        timeout=75,
    )
    return score(json.loads(process.stdout))


def process_image(directory, settings):
    python = Path.home() / "AI/tools/pytorch/Scripts/python.exe"
    model = Path.home() / "AI/models/local-document-studio-swinir"
    worker = Path(__file__).resolve().parents[1] / "studio/restoration_worker.py"
    started = perf_counter()
    process = subprocess.run(
        [str(python), "-I", str(worker), str(directory), str(model), settings.model_dump_json()],
        capture_output=True,
        timeout=300,
    )
    if process.returncode:
        return {"error": process.stdout.decode().strip()}
    return json.loads(process.stdout) | {"wall_ms": round((perf_counter() - started) * 1000)}


def measure_stability(output):
    rows = []
    for name in ("jpeg", "jpeg", "stress-12mp"):
        directory = output / name
        directory.mkdir(exist_ok=True)
        if name == "stress-12mp":
            with Image.open(output / "desenfoque_hd/source.png") as original:
                original.resize((4096, 3072)).save(directory / "source.png", compress_level=1)
        row = {"sample": name} | process_image(directory, Settings(engine="swinir"))
        if "error" not in row:
            result = directory / "result.png"
            with result.open("rb") as stream:
                row["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
            result.replace(directory / "swinir-repeat.png")
        rows.append(row)
        print(json.dumps(row), flush=True)
        (output / "stability.json").write_text(json.dumps(rows, indent=2), "utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--stability", action="store_true", help="Repeat JPEG and run a 12 MP stress input"
    )
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    ocr = OcrService(DocumentStore(output))
    rows = []
    for case, size, quality, noise, blur, shadow in CASES:
        case_dir = output / case
        case_dir.mkdir(exist_ok=True)
        reference, degraded = fixture(size, quality, noise, blur, shadow)
        reference.save(case_dir / "reference.png")
        degraded.save(case_dir / "source.png")
        original = recognition(case_dir / "source.png", ocr)
        rows.append({"sample": case, "engine": "original", "size": size} | original)
        print(json.dumps(rows[-1], ensure_ascii=True), flush=True)
        for engine in ("opencv", "swinir"):
            settings = Settings(engine=engine, denoise=bool(noise))
            row = {"sample": case, "engine": engine, "size": size} | process_image(
                case_dir, settings
            )
            if "error" not in row:
                result = case_dir / f"{engine}.png"
                (case_dir / "result.png").replace(result)
                row.update(recognition(result, ocr))
                row["ocr_unchanged"] = row["transcription"] == original["transcription"]
            rows.append(row)
            print(json.dumps(row, ensure_ascii=True), flush=True)
            (output / "results.json").write_text(json.dumps(rows, indent=2), "utf-8")
    if args.stability:
        measure_stability(output)


if __name__ == "__main__":
    main()
