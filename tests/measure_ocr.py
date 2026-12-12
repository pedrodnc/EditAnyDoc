"""Measure isolated OCR with synthetic pages in both supported languages."""

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from studio.ocr import OcrService
from studio.storage import DocumentStore

from .synthetic import sample_pdf

if __name__ == "__main__":
    with TemporaryDirectory() as working:
        store = DocumentStore(Path(working))
        service = OcrService(store)
        pdf = sample_pdf("scanned", "scanned-en")
        path = store.root / "original.pdf"
        path.write_bytes(pdf)
        record = {"pages": 2, "sha256": hashlib.sha256(pdf).hexdigest()}
        for number, lang, expected in ((1, "es", "ÁGUILA"), (2, "en", "Inventory")):
            for index in range(3):
                service.cache_path(path, record["sha256"], number, lang).unlink(missing_ok=True)
                result = service.process(path, record, number, lang)
                assert any(expected in region["text"] for region in result["regions"]), result
                measures = {key: result[key] for key in ("total_ms", "inference_ms", "peak_mib")}
                print(lang, index + 1, measures, flush=True)
            started = perf_counter()
            assert service.process(path, record, number, lang)["cached"]
            print(lang, "cached_ms", round((perf_counter() - started) * 1000, 2))
