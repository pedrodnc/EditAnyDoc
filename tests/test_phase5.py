import io
from hashlib import sha256
from pathlib import Path
from threading import Event
from uuid import UUID
from zipfile import ZipFile

import pymupdf
import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.shared import Pt
from fastapi.testclient import TestClient
from PIL import Image, features

from studio import resources
from studio.app import create_app
from studio.docx_engine import MAIN, MEDIA_TYPE
from studio.restoration import RestorationService
from tests.synthetic import sample_pdf
from tests.test_restoration import wait_job
from tests.test_visual import FakeComfy, poll, post_job

BASE = "/api/artifacts"
WRITE = {"X-Document-Studio": "1"}


def image_bytes(fmt="PNG", orientation=None):
    buffer = io.BytesIO()
    image = Image.new("RGB" if fmt == "JPEG" else "RGBA", (60, 40), "red")
    options = {}
    if orientation:
        exif = Image.Exif()
        exif[274] = orientation
        options["exif"] = exif
    image.save(buffer, fmt, **options)
    return buffer.getvalue()


def sample_docx(*, field=False):
    doc = Document()
    paragraph = doc.add_heading("Atlas sintético", level=1)
    run = paragraph.runs[0]
    run.font.name = "Arial"
    run.font.size = Pt(19)
    run.bold = True
    paragraph.add_run(" · edición local").italic = True
    if field:
        paragraph.add_run().element.append(OxmlElement("w:fldChar"))
    doc.add_table(rows=1, cols=2).rows[0].cells[0].text = "Celda sintética"
    doc.sections[0].header.paragraphs[0].text = "Cabecera sintética"
    doc.sections[0].footer.paragraphs[0].text = "Pie sintético"
    doc.add_picture(io.BytesIO(image_bytes()))
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue()


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as session:
        yield session


def upload(client, url, name, mime, content):
    return client.post(
        url, content=content, headers={**WRITE, "X-Document-Name": name, "Content-Type": mime}
    )


def image_upload(client, data, name="atlas.png", mime="image/png"):
    reply = upload(client, BASE + "/image", name, mime, data)
    assert reply.status_code == 201, reply.text
    return reply.json()


def export(client, endpoint, payload, expected=201):
    reply = client.post(endpoint, headers=WRITE, json=payload)
    assert reply.status_code == expected, reply.text
    return reply.json()


def test_docx_preserves_unchanged_parts_and_runs(client, tmp_path):
    original = sample_docx()
    reply = upload(client, BASE + "/docx", "atlas.docx", MEDIA_TYPE, original)
    assert reply.status_code == 201, reply.text
    doc = reply.json()
    assert doc["sha256"] == sha256(original).hexdigest()
    assert doc["blocks"][1]["rows"][0][0] == "Celda sintética"
    assert doc["images"] == 1
    assert doc["blocks"][0]["runs"][0]["font"] == "Arial"
    assert doc["blocks"][0]["runs"][0]["size_pt"] == 19
    assert doc["blocks"][0]["runs"][0]["bold"] is True
    url = BASE + "/docx/" + doc["id"]
    assert client.get(url).json() == doc
    payload = {"changes": {"0-0": "Título revisado"}}
    exported = export(client, url + "/exports", payload)
    second = export(client, url + "/exports", payload | {"authorized": True})
    assert exported["id"] != second["id"]
    result = client.get(exported["download"]).content
    copy = Document(io.BytesIO(result))
    assert exported["sources"] == [doc["sha256"]]
    assert len(copy.paragraphs) == len(Document(io.BytesIO(original)).paragraphs)
    assert copy.paragraphs[0].runs[0].text == "Título revisado"
    assert copy.paragraphs[0].runs[0].bold
    assert copy.paragraphs[0].runs[1].italic
    with ZipFile(io.BytesIO(original)) as before, ZipFile(io.BytesIO(result)) as after:
        assert set(before.namelist()) == set(after.namelist())
        assert all(
            before.read(name) == after.read(name) for name in before.namelist() if name != MAIN
        )
    path = tmp_path / "artifacts/docx" / UUID(doc["id"]).hex / "original.bin"
    assert path.read_bytes() == original
    path.write_bytes(b"edited")
    export(client, url + "/exports", payload | {"authorized": True}, 409)


@pytest.mark.parametrize("data", [b"", b"not a zip", b"PK\x03\x04truncated", sample_pdf("native")])
def test_invalid_docx_rejected(client, data):
    assert upload(client, BASE + "/docx", "atlas.docx", MEDIA_TYPE, data).status_code == 422


def test_docx_unsupported_field_is_inspectable_but_blocked_for_edit(client):
    doc = upload(client, BASE + "/docx", "atlas.docx", MEDIA_TYPE, sample_docx(field=True)).json()
    assert "Campos de Word" in doc["limitations"]
    assert doc["blocks"][0]["runs"][0]["id"] is None
    export(
        client,
        BASE + f"/docx/{doc['id']}/exports",
        {"authorized": True, "changes": {"0-0": "Actualizado"}},
        422,
    )


@pytest.mark.parametrize(
    ("fmt", "extension", "mime"),
    [
        ("PNG", "png", "image/png"),
        ("JPEG", "jpg", "image/jpeg"),
        ("WEBP", "webp", "image/webp"),
        ("TIFF", "tiff", "image/tiff"),
    ],
)
def test_image_formats_transforms_and_provenance(client, tmp_path, fmt, extension, mime):
    if fmt == "WEBP" and not features.check("webp"):
        pytest.skip("El Pillow instalado no ofrece WebP.")
    original = image_bytes(fmt)
    record = image_upload(client, original, "atlas." + extension, mime)
    url = BASE + f"/image/{record['id']}"
    settings = {
        "format": fmt,
        "size": [40, 30],
        "rotation": 90,
        "crop": [0, 0, 0.8, 0.8],
        "redact": [[0, 0, 1, 1]],
        "contrast": 1.2,
        "brightness": 1.1,
    }
    output = export(client, url + "/exports", settings)
    assert output["sources"] == [sha256(original).hexdigest()]
    download = client.get(output["download"])
    assert download.headers["Content-Type"] == mime
    assert sha256(download.content).hexdigest() == output["sha256"]
    with Image.open(io.BytesIO(download.content)) as parsed:
        assert parsed.format == fmt
        assert parsed.size == (40, 30)
        assert max(parsed.getpixel((14, 14))[:3]) <= 4
        if fmt == "JPEG":
            assert parsed.mode == "RGB"
        assert "exif" not in parsed.info
    assert client.get(BASE + "/exports").json()[0]["id"] == output["id"]
    original_path = tmp_path / "artifacts/image" / UUID(record["id"]).hex / "original.bin"
    assert original_path.read_bytes() == original


@pytest.mark.parametrize("fmt", ["PNG", "WEBP", "TIFF", "JPEG"])
def test_alpha_is_preserved_in_compatible_exports(client, fmt):
    original = io.BytesIO()
    Image.new("RGBA", (30, 30), (200, 30, 10, 0)).save(original, "PNG")
    record = image_upload(client, original.getvalue())
    copy = export(
        client,
        BASE + f"/image/{record['id']}/exports",
        {
            "format": fmt,
            "authorized": True,
        },
    )
    with Image.open(io.BytesIO(client.get(copy["download"]).content)) as result:
        pixel = result.getpixel((13, 14))
        if fmt == "JPEG":
            assert min(pixel) > 245
        else:
            assert pixel[3] == 0


def test_exif_orientation_invalid_mime_and_invalid_region(client):
    data = image_bytes("JPEG", orientation=6)
    record = image_upload(client, data, "atlas.jpg", "image/jpeg")
    assert (record["width"], record["height"]) == (40, 60)
    url = BASE + f"/image/{record['id']}/preview"
    response = client.post(url, headers=WRITE, json={})
    with Image.open(io.BytesIO(response.content)) as preview:
        assert preview.size == (40, 60)
        assert preview.getexif().get(274) is None
    assert client.post(url, headers=WRITE, json={"crop": [0, 0, 2, 1]}).status_code == 422
    assert upload(client, BASE + "/image", "atlas.png", "image/png", data).status_code == 422


def test_assemble_reorders_extracts_and_marks_pages(client):
    pdf = sample_pdf("native", "scanned", "rotated")
    original = upload(client, "/api/documents", "atlas.pdf", "application/pdf", pdf).json()
    picture = image_upload(client, image_bytes())
    pdf_ref = {"kind": "pdf", "id": original["id"]}
    pages = [pdf_ref | {"page": 3}, {"kind": "image", "id": picture["id"]}, pdf_ref | {"page": 1}]
    endpoint = BASE + "/assemble"
    copy = export(client, endpoint, {"pages": pages})
    with pymupdf.open(stream=client.get(copy["download"]).content) as out:
        assert out.page_count == 3
        assert out[0].rotation == 90
        assert out[1].get_images()
        assert all("COPIA MODIFICADA" not in page.get_text() for page in out)
        assert picture["sha256"] in out.metadata["keywords"]
        assert original["sha256"] in out.metadata["keywords"]
    assert client.get(f"/api/documents/{original['id']}/original").content == pdf


def test_edited_image_can_be_added_without_substituting_the_original(client):
    original = image_upload(client, image_bytes())
    changed = export(
        client,
        BASE + f"/image/{original['id']}/exports",
        {
            "authorized": True,
            "redact": [[0, 0, 1, 1]],
        },
    )
    pages = [{"kind": "image", "id": original["id"], "export_id": changed["id"]}]
    result = export(client, BASE + "/assemble", {"authorized": True, "pages": pages})
    assert result["sources"] == [changed["sha256"]]
    with pymupdf.open(stream=client.get(result["download"]).content) as out:
        source = out[0].get_images()[0]
        pixmap = pymupdf.Pixmap(out, source[0])
        assert pixmap.pixel(8, 8)[:3] == (0, 0, 0)


def test_restored_pages_require_review_and_preserve_provenance(client, monkeypatch):
    def run_process(_, job, *args, **kwargs):
        (job.directory / "result.png").write_bytes((job.directory / "source.png").read_bytes())
        return {"runtime": "test"}

    monkeypatch.setattr(
        RestorationService, "engines", lambda _: [{"id": "opencv", "available": True}]
    )
    monkeypatch.setattr(RestorationService, "run_process", run_process)
    monkeypatch.setattr(
        RestorationService, "verify_ocr", lambda *_: {"state": "match", "engine": "test"}
    )
    picture = image_upload(client, image_bytes())
    preview = client.get(f"/api/visual/images/{picture['id']}/preview")
    assert preview.status_code == 200 and preview.headers["content-type"] == "image/png"
    job = export(
        client, "/api/restoration/jobs", {"source": "image", "source_id": picture["id"]}, 202
    )
    assert wait_job(client, "/api/restoration/jobs/" + job["id"])["state"] == "completed"
    payload = {"pages": [{"kind": "restored", "id": job["id"]}], "authorized": True}
    export(client, BASE + "/assemble", payload, 403)
    result = export(client, BASE + "/assemble", payload | {"reviewed_restoration": True})
    with pymupdf.open(stream=client.get(result["download"]).content) as out:
        assert f"restored:{picture['sha256']}:1" in out.metadata["keywords"]
        assert out[0].get_images()


def test_external_vram_is_reported_as_unknown_per_process(monkeypatch):
    def inventory(query):
        if query.startswith("--query-gpu"):
            return [["0", "gpu", "16311", "14000", "2000"]]
        return [["gpu", "42", "[N/A]"], ["gpu", "43", "1024"]]

    monkeypatch.setattr(resources, "nvidia_rows", inventory)
    snapshot = resources.GpuCoordinator().snapshot(43)
    assert snapshot["gpus"][0]["used_mib"] == 14000
    assert snapshot["external_compute_detected"]
    assert snapshot["processes"][0]["vram_mib"] == {"gpu": None}
    assert snapshot["processes"][1]["studio_engine"] == "comfyui"


def test_gpu_coordination_keeps_document_editor_and_external_processes_independent(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(resources.GpuCoordinator, "require_headroom", lambda *_: None)
    monkeypatch.setattr(
        RestorationService,
        "engines",
        lambda _: [{"id": "swinir", "available": True}, {"id": "opencv", "available": True}],
    )
    ran = Event()

    def worker(_, job, *args, **kwargs):
        ran.set()
        if job.cancel.wait(4):
            from studio.restoration import Cancelled

            raise Cancelled
        raise RuntimeError("Interrupted synthetic worker")

    monkeypatch.setattr(RestorationService, "run_process", worker)
    with TestClient(
        create_app(tmp_path, comfy_client=FakeComfy()), base_url="http://127.0.0.1"
    ) as client:
        picture = image_upload(client, image_bytes())
        route = "/api/restoration/jobs"
        payload = {"source": "image", "source_id": picture["id"], "engine": "swinir"}
        launched = post_job(client).json()["id"]
        export(client, route, payload, 409)
        assert (
            upload(
                client, "/api/documents", "atlas.pdf", "application/pdf", sample_pdf("native")
            ).status_code
            == 201
        )
        assert client.delete("/api/visual/jobs/" + launched, headers=WRITE).status_code == 200
        poll(client, launched, {"cancelled"})
        job = export(client, route, payload, 202)
        assert ran.wait(2)
        assert post_job(client).status_code == 409
        job_url = route + "/" + job["id"]
        assert client.delete(job_url, headers=WRITE).status_code == 202
        assert wait_job(client, job_url)["state"] == "cancelled"
        assert post_job(client).status_code == 202


def test_pressure_blocks_gpu_job_without_blocking_editor(tmp_path, monkeypatch):
    monkeypatch.setattr(
        resources, "nvidia_rows", lambda _: [["0", "gpu", "16311", "14500", "1500"]]
    )
    monkeypatch.setattr(
        RestorationService,
        "engines",
        lambda _: [
            {"id": "swinir", "available": True},
        ],
    )

    def unexpected(*args, **kwargs):
        pytest.fail("No debe lanzarse un worker CUDA bajo el umbral.")

    monkeypatch.setattr(RestorationService, "run_process", unexpected)
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        image = image_upload(client, image_bytes())
        job = export(
            client,
            "/api/restoration/jobs",
            {
                "source": "image",
                "source_id": image["id"],
                "engine": "swinir",
            },
            202,
        )
        state = wait_job(client, "/api/restoration/jobs/" + job["id"])
        assert state["state"] == "failed"
        assert "1500 MiB" in state["error"]
        assert client.get("/api/resources").json()["gpu_owner"] is None
        assert client.get("/api/health").status_code == 200


def test_comfy_unload_requires_idle_dedicated_server(monkeypatch, tmp_path):
    from studio import comfy

    monkeypatch.setattr(comfy, "managed_listener", lambda *_: 23)
    client = comfy.ComfyClient(runtime=tmp_path)
    queue = {"queue_running": [[1, "other"]], "queue_pending": []}
    posts = []

    def request(path, body=None):
        if path == "/queue":
            return queue
        posts.append((path, body))

    monkeypatch.setattr(client, "request", request)
    client.release_if_idle()
    assert posts == []
    queue["queue_running"] = []
    client.release_if_idle()
    assert posts == [("/free", {"unload_models": True, "free_memory": True})]


def test_unmanaged_comfy_receives_no_requests(monkeypatch, tmp_path):
    from studio import comfy

    monkeypatch.setattr(comfy, "managed_listener", lambda *_: None)

    def unexpected(*args, **kwargs):
        pytest.fail("No debe conectarse a una instancia ajena.")

    monkeypatch.setattr(comfy, "HTTPConnection", unexpected)
    client = comfy.ComfyClient(runtime=Path(tmp_path))
    for action in (client.inventory, lambda: client.cancel("test")):
        with pytest.raises(comfy.ComfyError, match="de Studio"):
            action()
    client.release_if_idle()
