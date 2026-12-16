"""Verify the document pipeline and record timings against an isolated loopback Studio."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter
from urllib.request import Request, urlopen

from .fixtures_phase8 import BODY, EDIT_RECT, ENGLISH, SPANISH, evaluation_pdf, scan
from .measure_restoration import distance

LOCAL = {"X-Document-Studio": "1"}


def measure(base_url):
    def request(path, data=None, headers=None, method=None):
        started = perf_counter()
        with urlopen(
            Request(base_url + path, data=data, headers=headers or {}, method=method), timeout=95
        ) as response:
            raw = response.read()
            body = (
                json.loads(raw)
                if response.headers.get_content_type() == "application/json"
                else raw
            )
            return body, round(1000 * (perf_counter() - started), 1)

    fixture = evaluation_pdf()
    pdf, import_time = request(
        "/api/documents",
        fixture,
        LOCAL
        | {
            "Content-Type": "application/pdf",
            "X-Document-Name": "cartografia-muestra.pdf",
        },
    )
    base = "/api/documents/" + pdf["id"]
    ocr = {}
    image, _ = request(
        "/api/artifacts/image",
        scan(144, english=True),
        LOCAL
        | {
            "Content-Type": "image/png",
            "X-Document-Name": "cartografia-en.png",
        },
    )
    for label, path, lang, expected, dpi in [
        ("scanned-es", base + "/pages/2", "es", SPANISH, 96),
        ("ocr-layer-es", base + "/pages/3", "es", SPANISH, 240),
        ("scanned-en", base + "/pages/5", "en", ENGLISH, 144),
        ("image-en", "/api/artifacts/image/" + image["id"], "en", ENGLISH, 144),
    ]:
        uri = path + "/ocr?language=" + lang
        result, first_ms = request(uri, b"", LOCAL)
        cached, cache_ms = request(uri)
        reference = "\n".join(expected)
        received = "\n".join(line["text"] for line in result["regions"])
        ocr[label] = {
            "dpi": dpi,
            "language": lang,
            "literal": received == reference,
            "cer": round(distance(reference, received) / len(reference), 5),
            "wer": round(distance(reference.split(), received.split()) / len(reference.split()), 5),
            "confidence": [round(line["confidence"], 4) for line in result["regions"]],
            "words": sum(len(line["words"]) for line in result["regions"]),
            "blocks": len(result["blocks"]),
            "wall_ms": first_ms,
            "cache_ms": cache_ms,
            "cache_hit": cached["cached"],
            "inference_ms": result["inference_ms"],
            "ocr_worker_peak_mib": result["peak_mib"],
            "pdf_layer_matches": [line["matches_pdf"] for line in result["regions"]],
        }

    options = json.dumps(
        {
            "blocks": [
                {
                    "page": 1,
                    "rect": EDIT_RECT,
                    "text": BODY,
                    "family": "sans",
                    "size": 12,
                    "align": "justify",
                    "bold": True,
                    "italic": True,
                    "paragraph_break": "blank_line",
                }
            ]
        }
    ).encode()
    headers = LOCAL | {"Content-Type": "application/json"}
    timing = {"live_page_ms": [], "full_comparison_ms": [], "export_ms": []}
    for _ in range(7):
        live, duration = request(base + "/pages/1/working-preview?scope=page", options, headers)
        timing["live_page_ms"].append(duration)
        full, duration = request(base + "/pages/1/working-preview", options, headers)
        timing["full_comparison_ms"].append(duration)
        assert live == full
    for _ in range(3):
        _, duration = request(base + "/exports", options, headers)
        timing["export_ms"].append(duration)
    original, _ = request(base + "/original")
    assert sha256(original).hexdigest() == pdf["sha256"]
    return {
        "pages": pdf["page_types"],
        "import_ms": import_time,
        "source_bytes": len(fixture),
        "median_ms": {key: median(values) for key, values in timing.items()},
        "samples": timing,
        "exact_original": True,
        "preview_equivalent": True,
        "ocr": ocr,
        "fonts": request("/api/document-fonts")[0],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    report = json.dumps(measure(arguments.url), ensure_ascii=False, indent=2)
    arguments.out.write_text(report + "\n", encoding="utf-8")
    print(report)
