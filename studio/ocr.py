import json
import os
import subprocess
from pathlib import Path
from threading import Lock
from time import perf_counter

from .ocr_worker import DET, REC
from .pdf import render_page, text_in_regions
from .storage import DocumentStore

ENGINE = "paddleocr-3.3.2-paddlex-3.3.12-paddle-3.3.1-ppocrv5-1600-v1"
OCR_LOCK = Lock()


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

    def cache_path(self, source: Path, sha256: str, page: int, language: str):
        return self.store.sidecar(
            source, f"ocr-{ENGINE}-{source.stem}-{sha256[:16]}-{page}-{language}.json"
        )

    def cached(self, source: Path, sha256: str, page: int, language: str) -> dict | None:
        cache = self.cache_path(source, sha256, page, language)
        try:
            return json.loads(cache.read_text("utf-8")) | {"cached": True}
        except (FileNotFoundError, UnicodeError, json.JSONDecodeError):
            return None

    def process(self, source: Path, record: dict, page: int, language: str) -> dict:
        if not 1 <= page <= record["pages"]:
            raise IndexError(page)
        if not self.store.matches_original(source, record):
            raise OcrError("El archivo original cambió desde su importación.", 409)
        cached = self.cached(source, record["sha256"], page, language)
        if cached is not None:
            return cached
        if not OCR_LOCK.acquire(blocking=False):
            raise OcrError("El motor OCR está ocupado. Vuelve a intentarlo.", 429)
        try:
            cached = self.cached(source, record["sha256"], page, language)
            if cached is not None:
                return cached
            result = self.run(source, page, language)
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

    def run(self, source: Path, page: int, language: str) -> dict:
        command = self.worker_command(language)
        started = perf_counter()
        raster = render_page(source, page, 1600)
        try:
            process = subprocess.run(
                command,
                input=raster.png,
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
        regions = result["regions"]
        references = text_in_regions(source, page, [item["rect"] for item in regions])
        for item, reference in zip(regions, references, strict=True):
            item["pdf_text"] = reference or None
            item["matches_pdf"] = (
                compare_transcription(item["text"], reference) if reference else None
            )
        return result | {
            "page": page,
            "language": language,
            "engine": ENGINE,
            "total_ms": round((perf_counter() - started) * 1000),
        }
