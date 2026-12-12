import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path
from time import monotonic, sleep
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from studio import restoration_worker as worker
from studio.app import create_app
from studio.pdf import PdfError
from studio.restoration import (
    Cancelled,
    Job,
    RestorationService,
    Settings,
    StartRequest,
    ocr_comparison,
    open_image,
    pixel_budget,
)

MUTATION = {"X-Document-Studio": "1"}
BASE = "/api/restoration"


def test_ocr_preserves_character_differences():
    def compare(before, after):
        return ocr_comparison({"regions": [{"text": before}]}, {"regions": [{"text": after}]})

    assert compare("Águila   B8", "Águila B8")["state"] == "match"
    assert compare("", "")["state"] == "unverified"
    change = compare("Ñandú 3,25 B8", "Ñandu 3.25 88")
    assert change["state"] == "changed"
    assert change["differences"] == [{"before": ["Ñandú 3,25 B8"], "after": ["Ñandu 3.25 88"]}]
    assert compare("Línea", "")["state"] == "changed"


def test_pixel_budget_and_normalization(tmp_path):
    path = tmp_path / "source.png"
    Image.new("RGBA", (90, 60), (60, 120, 0, 0)).save(path)
    assert open_image(path).getpixel((13, 19)) == (255, 255, 255)
    with pytest.raises(PdfError, match="24 MP"):
        pixel_budget(SimpleNamespace(width=4000, height=2000), 2)
    Image.new("RGB", (8193, 10)).save(path)
    with pytest.raises(PdfError, match="8192 px"):
        open_image(path)


def test_gpu_memory_retries_then_reports_failure(monkeypatch):
    class OutOfMemoryError(RuntimeError):
        pass

    cleared, attempted = [], []
    cuda = SimpleNamespace(
        is_available=lambda: True,
        reset_peak_memory_stats=lambda: None,
        set_per_process_memory_fraction=lambda *_: None,
        empty_cache=lambda: cleared.append(True),
        synchronize=lambda: None,
        max_memory_allocated=lambda: 1024**2,
        max_memory_reserved=lambda: 2 * 1024**2,
        get_device_name=lambda: "GPU ficticia",
    )
    torch = SimpleNamespace(cuda=cuda, OutOfMemoryError=OutOfMemoryError, __version__="test")
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setattr(worker, "load_swinir", lambda _: object())

    def recover(image, _model, size, _progress):
        attempted.append(size)
        if size == worker.TILES[0]:
            raise OutOfMemoryError
        return image

    monkeypatch.setattr(worker, "tiled", recover)
    image = object()
    output, resources = worker.neural(image, None, None)
    assert output is image
    assert attempted == list(worker.TILES[:2])
    assert len(cleared) == 1
    assert resources["tile"] == worker.TILES[1]

    def exhausted(*_):
        raise OutOfMemoryError

    cleared.clear()
    monkeypatch.setattr(worker, "tiled", exhausted)
    with pytest.raises(OutOfMemoryError):
        worker.neural(image, None, None)
    assert len(cleared) == len(worker.TILES)
    monkeypatch.setattr(cuda, "is_available", lambda: False)
    with pytest.raises(RuntimeError, match="CUDA unavailable"):
        worker.neural(image, None, None)


def test_worker_cancel_terminates_process(tmp_path):
    payload = StartRequest(source="image", source_id=uuid4())
    job = Job(uuid4(), payload, tmp_path / "source", {}, tmp_path)
    service = RestorationService(None, None)
    marker = tmp_path / "after"
    command = [
        sys.executable,
        "-c",
        ("import time, pathlib, sys; time.sleep(2); pathlib.Path(sys.argv[1]).touch()"),
        str(marker),
    ]

    from threading import Timer

    timer = Timer(0.35, job.cancel.set)
    timer.start()
    try:
        with pytest.raises(Cancelled):
            service.run_process(job, command, timeout=4, stage="Restaurando imagen")
    finally:
        timer.join()
    sleep(2)
    assert not marker.exists()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        RestorationService,
        "engines",
        lambda _: [
            {"id": "opencv", "available": True},
            {"id": "swinir", "available": False},
        ],
    )

    def process(_service, job, _command, **kwargs):
        with Image.open(job.directory / "source.png") as original:
            original.convert("RGB").save(job.directory / "result.png")
        return {"runtime": "test"}

    monkeypatch.setattr(RestorationService, "run_process", process)
    monkeypatch.setattr(
        RestorationService,
        "verify_ocr",
        lambda *_: {
            "state": "match",
            "differences": [],
            "engine": "test",
        },
    )
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as session:
        yield session


def upload_image(client):
    png = io.BytesIO()
    Image.new("RGB", (320, 220), "#ababab").save(png, "PNG")
    data = png.getvalue()
    response = client.post(
        BASE + "/images",
        content=data,
        headers={
            **MUTATION,
            "Content-Type": "image/png",
        },
    )
    assert response.status_code == 201
    return response.json()["id"], data


def wait_job(client, job):
    deadline = monotonic() + 4
    while monotonic() < deadline:
        reply = client.get(job)
        assert reply.status_code == 200
        status = reply.json()
        if status["state"] != "running":
            return status
        sleep(0.03)
    pytest.fail("job did not terminate")


def test_engine_catalog_invalid_source_and_guards(client):
    assert [item["available"] for item in client.get(BASE + "/engines").json()] == [True, False]
    response = client.post(
        BASE + "/images",
        content=b"fake",
        headers={
            **MUTATION,
            "Content-Type": "image/png",
        },
    )
    assert response.status_code == 422
    image_id, _ = upload_image(client)
    payload = {"source_id": image_id, "source": "image"}
    assert client.post(BASE + "/jobs", json=payload).status_code == 403
    assert (
        client.post(
            BASE + "/jobs", json=payload | {"engine": "swinir"}, headers=MUTATION
        ).status_code
        == 503
    )
    assert (
        client.post(BASE + "/jobs", json=payload | {"page": 2}, headers=MUTATION).status_code == 404
    )


def test_derivative_mark_provenance_and_source_integrity(client, tmp_path):
    image_id, data = upload_image(client)
    payload = {"source_id": image_id, "source": "image"}
    created = client.post(BASE + "/jobs", json=payload, headers=MUTATION)
    assert created.status_code == 202
    job = BASE + "/jobs/" + created.json()["id"]
    assert wait_job(client, job)["state"] == "completed"
    original = tmp_path / ("image-" + image_id.replace("-", "")) / "original.image"
    assert original.read_bytes() == data
    assert client.get(job + "/preview/source").status_code == 200
    assert client.get(job + "/preview/result").status_code == 200
    assert (
        client.post(
            job + "/export", json={"reviewed": False, "authorized": False}, headers=MUTATION
        ).status_code
        == 403
    )
    review = {"reviewed": True}
    exported = client.post(job + "/export", json=review, headers=MUTATION)
    assert exported.status_code == 200
    assert "copia-restaurada" in exported.headers["Content-Disposition"]
    rendered = client.get(job + "/preview/result").content
    with (
        Image.open(io.BytesIO(exported.content)) as derivative,
        Image.open(io.BytesIO(rendered)) as preview,
    ):
        assert derivative.size == (320, 220)
        assert derivative.tobytes() == preview.tobytes()
        assert derivative.getpixel((13, 19)) == (171, 171, 171)
        provenance = json.loads(derivative.info["Provenance"])
    assert provenance["source_sha256"] == hashlib.sha256(data).hexdigest()
    assert original.read_bytes() == data
    original.write_bytes(b"changed by test")
    assert client.post(job + "/export", json=review, headers=MUTATION).status_code == 409


@pytest.mark.parametrize("state", ["changed", "unverified"])
def test_export_requires_matching_ocr(client, monkeypatch, state):
    monkeypatch.setattr(
        RestorationService,
        "verify_ocr",
        lambda *_: {
            "state": state,
            "differences": [],
        },
    )
    image_id, _ = upload_image(client)
    response = client.post(
        BASE + "/jobs", json={"source_id": image_id, "source": "image"}, headers=MUTATION
    )
    job = BASE + "/jobs/" + response.json()["id"]
    assert wait_job(client, job)["comparison"]["state"] == state
    assert (
        client.post(
            job + "/export", json={"reviewed": True, "authorized": True}, headers=MUTATION
        ).status_code
        == 409
    )


def test_opencv_real_output_geometry(tmp_path):
    python = Path.home() / "AI/tools/pytorch/Scripts/python.exe"
    if not (python.parent.parent / "Lib/site-packages/cv2").is_dir():
        pytest.skip("OpenCV is optional")
    Image.new("RGB", (64, 30), (115, 77, 42)).save(tmp_path / "source.png")
    result = subprocess.run(
        [
            str(python),
            "-I",
            worker.__file__,
            str(tmp_path),
            str(tmp_path),
            Settings(scale=2).model_dump_json(),
        ],
        capture_output=True,
        timeout=20,
        check=True,
    )
    assert json.loads(result.stdout)["vram_reserved_mib"] == 0
    with Image.open(tmp_path / "result.png") as restored:
        assert restored.size == (128, 60)
        assert restored.getpixel((30, 30)) != (115, 77, 42)
