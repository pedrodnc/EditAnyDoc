import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from uuid import uuid4

import psutil
import pytest
from fastapi.testclient import TestClient

from studio import config, services
from studio.app import create_app
from studio.config import ConfigError, Settings, load_settings, write_json
from studio.resources import GpuCoordinator
from studio.services import ServiceError, Services, get_json, port_free, process_record
from tests.synthetic import sample_pdf

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Servicios nativos de Windows")


@pytest.fixture
def local(tmp_path):
    with socket.socket() as a, socket.socket() as b, socket.socket() as c:
        for sock in (a, b, c):
            sock.bind(("127.0.0.1", 0))
        api, vite, comfy = [sock.getsockname()[1] for sock in (a, b, c)]
    return Services(
        Settings(
            api_port=api,
            vite_port=vite,
            comfy_port=comfy,
            work_dir=tmp_path / "work",
            state_dir=tmp_path / "state",
            log_dir=tmp_path / "logs",
            comfy_install=tmp_path / "comfy",
            comfy_models=tmp_path / "models",
            comfy_runtime=tmp_path / "comfy-state",
            startup_seconds=12,
            shutdown_seconds=3,
        )
    )


def test_settings_are_persistent_and_validate(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setenv("LDS_SETTINGS_FILE", str(path))
    monkeypatch.delenv("LDS_SETTINGS_SNAPSHOT", raising=False)
    monkeypatch.delenv("LDS_WORK_DIR", raising=False)
    monkeypatch.setattr(config, "read_legacy", lambda: {"work_dir": tmp_path / "legacy"})
    saved = {"open_browser": False, "api_port": 9007, "export_dir": str(tmp_path / "copies")}
    write_json(path, saved)
    result = load_settings()
    assert result.work_dir == tmp_path / "legacy"
    assert result.catalog_dir == tmp_path / "copies"
    assert result.api_port == 9007
    assert not result.open_browser
    write_json(path, saved | {"comfy_port": 9007})
    with pytest.raises(ConfigError):
        load_settings()
    write_json(path, saved | {"comfy_port": 9008, "work_dir": "relative"})
    with pytest.raises(ConfigError):
        load_settings()
    path.write_text("{", "utf-8")
    with pytest.raises(ConfigError, match="JSON"):
        load_settings()


def test_start_stop_and_duplicate_live_api(local):
    port = local.ports["api"]
    try:
        started = local.start("api", "development")
        pid = local.status("api")["pid"]
        assert started["port"] == port
        assert get_json(port, "/api/health") == {"status": "ok"}
        assert local.status("comfyui")["state"] == "stopped"
        assert local.start("api", "development")["already_ready"]
        assert local.status("api")["pid"] == pid
        with pytest.raises(ServiceError, match="registrado"):
            local.start("api", "production")
    finally:
        result = local.stop("api")
    assert result["forced"] is False
    assert port_free(port)
    assert local.status("api")["state"] == "stopped"


def test_recover_stale_record_after_crash(local):
    try:
        local.start("api", "development")
        item = local.record("api")
        owner = local.process("api", item)
        # Reproduce a sudden worker exit. The uv/venv redirectors exit with its code.
        workers = [p for p in local.family("api", item) if local._is_worker(p, "api", item)]
        assert workers and owner
        workers[-1].kill()
        workers[-1].wait(timeout=5)
        owner.wait(timeout=5)
        assert local.record("api") == item
        assert local.status("api")["state"] == "stopped"
        local.start("api", "development")
        assert local.record("api")["token"] != item["token"]
        assert local.status("api")["state"] == "ready"
    finally:
        local.stop("api")


def test_cancel_start_and_retry(local, monkeypatch):
    with ThreadPoolExecutor() as pool, monkeypatch.context() as patch:
        patch.setattr(local, "healthy", lambda *_: False)
        start = pool.submit(local.start, "api", "development")
        deadline = monotonic() + 10
        while not (local.root / "api.starting").is_file() and monotonic() < deadline:
            sleep(0.05)
        assert (local.root / "api.starting").is_file()
        with pytest.raises(ServiceError, match="operación"):
            local.start("api", "development")
        local.cancel_start("api")
        with pytest.raises(ServiceError, match="cancelado"):
            start.result(timeout=15)
    assert port_free(local.ports["api"])
    try:
        local.start("api", "development")
        assert local.status("api")["state"] == "ready"
    finally:
        local.stop("api")


def test_external_port_remains_listening(local):
    with socket.socket() as foreign:
        foreign.bind(("127.0.0.1", local.ports["api"]))
        foreign.listen()
        assert local.status("api")["state"] == "occupied"
        with pytest.raises(ServiceError, match="ocupado"):
            local.start("api", "development")
        local.stop("api")
        assert local.status("api")["state"] == "occupied"
        assert foreign.getsockname()[1] == local.ports["api"]


def test_record_for_unrelated_process_is_not_adopted(local):
    with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"]) as foreign:
        try:
            token = uuid4().hex
            item = process_record(psutil.Process(foreign.pid)) | {
                "token": token,
                "port": local.ports["api"],
                "mode": "production",
            }
            write_json(local.record_path("api"), item)
            assert local.process("api", item) is None
            assert not local.stop_path("api", item).exists()
            local.stop("api")
            assert foreign.poll() is None
        finally:
            foreign.terminate()
            foreign.wait(timeout=5)


def test_dependency_failures_leave_no_service(local, tmp_path, monkeypatch):
    monkeypatch.setattr(services, "ROOT", tmp_path)
    for service, match in (("api", "compilación"), ("vite", "Vite"), ("comfyui", "Portable")):
        with pytest.raises(ServiceError, match=match):
            local.start(service)
        assert local.record(service) is None
    local.settings.comfy_python.parent.mkdir(parents=True)
    local.settings.comfy_python.touch()
    main = local.settings.comfy_install / "ComfyUI/main.py"
    main.parent.mkdir()
    main.touch()
    with pytest.raises(ServiceError, match="dependencias"):
        local.start("comfyui")
    packages = local.settings.comfy_python.parent / "Lib/site-packages"
    for name in ("torch", "aiohttp", "yaml"):
        (packages / name).mkdir(parents=True)
    with pytest.raises(ServiceError, match="pesos"):
        local.start("comfyui")


def test_pressure_and_external_gpu_are_read_only(monkeypatch, local):
    from studio import resources
    from studio.visual_models import QWEN, weights_for

    def inventory(query):
        if query.startswith("--query-gpu"):
            return [["0", "gpu", "16311", "15500", "550"]]
        return [["gpu", str(psutil.Process().pid), "[N/A]"]]

    monkeypatch.setattr(resources, "nvidia_rows", inventory)
    model_root = local.settings.work_dir / "models"
    local.settings.comfy_python.parent.mkdir(parents=True)
    local.settings.comfy_python.touch()
    main = local.settings.comfy_install / "ComfyUI/main.py"
    main.parent.mkdir()
    main.touch()
    packages = local.settings.comfy_python.parent / "Lib/site-packages"
    for name in ("torch", "aiohttp", "yaml"):
        (packages / name).mkdir(parents=True)
    # A complete Qwen profile should allow startup without FLUX or the optional LoRA.
    for kind, file in weights_for(QWEN).items():
        (model_root / kind).mkdir(parents=True)
        (model_root / kind / file).touch()
    local = Services(local.settings.model_copy(update={"comfy_models": model_root}))
    with pytest.raises(ServiceError, match="550 MiB"):
        local.start("comfyui")
    snap = GpuCoordinator().snapshot(None)
    assert snap["external_compute_detected"]
    assert snap["processes"][0]["vram_mib"] == {"gpu": None}
    assert port_free(local.ports["comfyui"])


def test_built_frontend_and_modes_without_comfy(local, tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "pdfjs" / "wasm").mkdir(parents=True)
    (dist / "index.html").write_text("<html>Studio</html>", "utf-8")
    (dist / "assets" / "worker.mjs").write_text("export {}", "utf-8")
    (dist / "pdfjs" / "wasm" / "fixture.wasm").write_bytes(b"fixture")
    settings = local.settings
    for production in (False, True):
        app = create_app(settings=settings, frontend_dist=dist if production else None)
        with TestClient(app, base_url="http://127.0.0.1") as client:
            assert client.get("/api/health").json() == {"status": "ok"}
            assert client.get("/api/visual/status").json()["ready"] is False
            assert client.get("/api/runtime").json()["comfy_on_demand"] is False
            assert client.post("/api/runtime/comfyui").status_code == 404
            assert client.get("/").status_code == (200 if production else 404)
            if production:
                js = client.get("/assets/worker.mjs")
                assert js.status_code == 200 and "javascript" in js.headers["content-type"]
                assert client.get("/pdfjs/wasm/fixture.wasm").content == b"fixture"
                assert client.get("/api/unknown").status_code == 404


def test_explicit_comfy_start_is_protected_and_reports_missing(local):
    app = create_app(settings=local.settings, managed=True)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/api/runtime").json()["comfy_on_demand"] is True
        assert client.post("/api/runtime/comfyui").status_code == 403
        response = client.post("/api/runtime/comfyui", headers={"x-document-studio": "1"})
        assert response.status_code == 503
        assert "Portable" in response.json()["detail"]
        assert client.get("/api/runtime").json()["gpu_owner"] is None
        assert client.get("/api/health").status_code == 200


def test_external_export_directory_keeps_legacy_downloads(local, tmp_path):
    pdf = sample_pdf("native")
    headers = {
        "x-document-studio": "1",
        "x-document-name": "prueba.pdf",
        "content-type": "application/pdf",
    }
    settings = local.settings
    with TestClient(create_app(settings=settings), base_url="http://127.0.0.1") as client:
        document = client.post("/api/documents", content=pdf, headers=headers).json()["id"]
        legacy = client.post(
            f"/api/documents/{document}/exports", json={}, headers={"x-document-studio": "1"}
        ).json()
    exports = tmp_path / "exports"
    settings = settings.model_copy(update={"export_dir": exports})
    with TestClient(create_app(settings=settings), base_url="http://127.0.0.1") as client:
        assert client.get(legacy["download"]).status_code == 200
        new = client.post(
            f"/api/documents/{document}/exports", json={}, headers={"x-document-studio": "1"}
        ).json()
        assert client.get(new["download"]).status_code == 200
        listing = client.get("/api/artifacts/exports").json()
        assert {row["id"] for row in listing} == {legacy["id"], new["id"]}
        assert len(list(exports.glob("pdf/*/*.pdf"))) == 1
        assert client.get(f"/api/documents/{document}/original").content == pdf
