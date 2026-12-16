import io
import json
import os
import subprocess
from difflib import SequenceMatcher
from pathlib import Path
from threading import Lock
from time import perf_counter

from .imaging import flatten, open_image
from .ocr_layout import document_layout, rotated_point, rotated_rect
from .ocr_worker import DET, REC
from .pdf import ocr_page, text_in_regions
from .storage import DocumentStore

ENGINE = "paddleocr-3.3.2-paddlex-3.3.12-paddle-3.3.1-ppocrv5-1600-v1"
OCR_LOCK = Lock()


def reading_blocks(regions):
    """Group consecutive Paddle lines with similar horizontal coverage and a small gap."""
    blocks = []
    previous = None
    for index, region in enumerate(regions):
        x0, y0, x1, y1 = region["rect"]
        if previous is not None:
            left, top, right, bottom = previous
            width = min(right - left, x1 - x0)
            height = max(y1 - y0, bottom - top)
            same_block = (
                width > 0
                and min(right, x1) - max(left, x0) >= width * 0.5
                and top < y0
                and -height * 0.3 <= y0 - bottom <= height * 0.9
            )
        else:
            same_block = False
        if not same_block:
            blocks.append([])
        blocks[-1].append(index)
        previous = region["rect"]
    return blocks


class OcrError(ValueError):
    def __init__(self, message: str, status: int = 503):
        super().__init__(message)
        self.status = status


def compare_transcription(recognized: str, reference: str) -> bool:
    # Ignore layout whitespace, preserving case, accents, and punctuation.
    return " ".join(recognized.split()) == " ".join(reference.split())


class OcrService:
    def __init__(self, store: DocumentStore, *, settings=None):
        self.store = store
        ai_root = Path.home() / "AI"
        self.python = Path(
            os.environ.get(
                "LDS_OCR_PYTHON", ai_root / "tools/local-document-studio-ocr/Scripts/python.exe"
            )
        )
        self.models = Path(
            os.environ.get("LDS_OCR_MODELS", ai_root / "models/local-document-studio-ocr")
        )
        if settings is not None:
            self.python, self.models = settings.ocr_python, settings.ocr_models

    def cache_path(self, source: Path, sha256: str, page: int, language: str, *, legacy=False):
        version = ENGINE if legacy else ENGINE + "-words-v2"
        return self.store.sidecar(
            source, f"ocr-{version}-{source.stem}-{sha256[:16]}-{page}-{language}.json"
        )

    def cached(
        self, source: Path, sha256: str, page: int, language: str, *, allow_legacy=True
    ) -> dict | None:
        for legacy in (False, True) if allow_legacy else (False,):
            cache = self.cache_path(source, sha256, page, language, legacy=legacy)
            try:
                result = json.loads(cache.read_text("utf-8"))
            except (FileNotFoundError, UnicodeError, json.JSONDecodeError):
                continue
            if "layout" not in result and result.get("engine") == ENGINE:
                _, rotation, protected = (
                    ocr_page(source, page, render=False)
                    if source.suffix == ".pdf"
                    else (None, 0, [])
                )
                if rotation and not allow_legacy:
                    continue
                if not rotation:
                    result["layout"] = document_layout(result["regions"], protected=protected)
            return result | {"cached": True}
        return None

    def process(self, source: Path, record: dict, page: int, language: str, *, image=False) -> dict:
        if not 1 <= page <= record["pages"]:
            raise IndexError(page)
        if not self.store.matches_original(source, record):
            raise OcrError("El archivo original cambió desde su importación.", 409)
        cached = self.cached(source, record["sha256"], page, language, allow_legacy=False)
        if cached is not None:
            return cached
        if not OCR_LOCK.acquire(blocking=False):
            raise OcrError("El motor OCR está ocupado. Vuelve a intentarlo.", 429)
        try:
            cached = self.cached(source, record["sha256"], page, language, allow_legacy=False)
            if cached is not None:
                return cached
            result = self.run_image(source, language) if image else self.run(source, page, language)
            if not self.store.matches_original(source, record):
                raise OcrError("El archivo original cambió desde su importación.", 409)
            self.store.write_json(self.cache_path(source, record["sha256"], page, language), result)
            return result | {"cached": False}
        finally:
            OCR_LOCK.release()

    def available(self):
        try:
            self.worker_command("es")
            self.worker_command("en")
        except OcrError:
            return False
        return True

    def worker_command(self, language: str) -> list[str]:
        required = (self.models / f"{model}_infer" for model in (DET, REC[language]))
        if not self.python.is_file() or any(
            not all(
                (directory / f"inference.{ext}").is_file() for ext in ("json", "yml", "pdiparams")
            )
            for directory in required
        ):
            raise OcrError("El motor OCR local o sus pesos no están instalados.")
        return [
            str(self.python.resolve()),
            "-I",
            str(Path(__file__).with_name("ocr_worker.py")),
            str(self.models.resolve()),
            language,
        ]

    def recognize_raster(self, png: bytes, language: str, page: int, started: float) -> dict:
        command = self.worker_command(language)
        try:
            process = subprocess.run(
                command,
                input=png,
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=75,
                check=True,
            )
            result = json.loads(process.stdout)
        except subprocess.TimeoutExpired as exc:
            raise OcrError("El motor OCR agotó el tiempo de espera de 75 s.", 504) from exc
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            raise OcrError("El motor OCR local no pudo reconocer esta página.") from exc
        return result | {
            "blocks": reading_blocks(result["regions"]),
            "page": page,
            "language": language,
            "engine": ENGINE,
            "total_ms": round((perf_counter() - started) * 1000),
        }

    def run_image(self, source: Path, language: str) -> dict:
        started = perf_counter()
        image = open_image(source, alpha=True)
        image.thumbnail((1600, 2200))
        png = io.BytesIO()
        flatten(image).save(png, "PNG")
        result = self.recognize_raster(png.getvalue(), language, 1, started)
        for item in result["regions"]:
            item.update(pdf_text=None, matches_pdf=None)
        result.pop("tables", None)
        return result

    def run(self, source: Path, page: int, language: str) -> dict:
        started = perf_counter()
        raster, rotation, protected = ocr_page(source, page)
        result = self.recognize_raster(raster.png, language, page, started)
        regions = result["regions"]
        result["layout"] = document_layout(regions, rotation, result.pop("tables", []), protected)
        if rotation:
            result["engine"] = ENGINE + "-upright-v1"
            for item in regions:
                item["rect"] = rotated_rect(item["rect"], rotation)
                item["polygon"] = [rotated_point(x, y, rotation) for x, y in item["polygon"]]
                for word in item["words"]:
                    word["rect"] = rotated_rect(word["rect"], rotation)
        references = text_in_regions(source, page, [item["rect"] for item in regions])
        for item, reference in zip(regions, references, strict=True):
            item["pdf_text"] = reference or None
            item["matches_pdf"] = (
                compare_transcription(item["text"], reference) if reference else None
            )
            if item["matches_pdf"] is False:
                item["differences"] = [
                    [start, end]
                    for operation, start, end, _, _ in SequenceMatcher(
                        None, item["text"], reference, autojunk=False
                    ).get_opcodes()
                    if operation in {"delete", "replace"} and start < end
                ]
        result["total_ms"] = round((perf_counter() - started) * 1000)
        return result
