import hashlib
import io
import json
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from studio.app import create_app
from studio.comfy import MODEL_FILES, ComfyClient, ComfyError, execution_error
from studio.visual_models import LONGCAT, QWEN, weights_for

MUTATION = {"X-Document-Studio": "1"}
BASE = "/api/visual"
GEN = {
    "workflow": "generate",
    "prompt": "Un cartel",
    "width": 512,
    "height": 512,
    "seed": 12,
    "authorized": True,
}


def sample_image(size=512):
    with io.BytesIO() as data:
        Image.new("RGB", (size, size), "green").save(data, format="PNG")
        return data.getvalue()


class FakeComfy(ComfyClient):
    def __init__(self):
        super().__init__(port=1)
        self.ready = True
        self.id = None
        self.graph = None
        self.result_ready = Event()
        self.oom = False
        self.cancelled = []
        self.files = {kind: [file] for kind, file in MODEL_FILES.items()}

    def inventory(self):
        if not self.ready:
            raise ComfyError("detenido", "unavailable")
        return {
            "available": True,
            "ready": True,
            "version": "0.48.0",
            "inventory": self.files,
        }

    def install(self, model, profile="default"):
        for kind, file in weights_for(model, profile).items():
            self.files.setdefault(kind, []).append(file)

    def submit(self, job_id, workflow):
        self.id = job_id
        self.graph = workflow

    def state(self, job_id):
        return "in_progress" if self.id == job_id else None

    def history(self, job_id):
        if self.id != job_id or not self.result_ready.is_set():
            return None
        if self.oom:
            return {
                "status": {
                    "completed": False,
                    "messages": [
                        ["execution_error", {"exception_type": "torch.OutOfMemoryError"}],
                    ],
                }
            }
        return {
            "status": {"completed": True},
            "outputs": {
                "13": {
                    "images": [
                        {
                            "filename": self.graph["13"]["inputs"]["filename_prefix"]
                            + "_00001_.png",
                            "subfolder": "",
                            "type": "output",
                        },
                    ]
                }
            },
        }

    def request(self, path, body=None, *, binary=False, missing=False):
        assert binary and path.startswith("/view?filename=lds-")
        return sample_image()

    def cancel(self, job_id):
        self.cancelled.append(job_id)
        self.id = None


@pytest.fixture
def visual(tmp_path):
    comfy = FakeComfy()
    root = tmp_path / "studio"
    runtime = tmp_path / "comfy"
    with TestClient(
        create_app(root, comfy_client=comfy, comfy_runtime=runtime), base_url="http://127.0.0.1"
    ) as client:
        yield client, comfy, root


def post_job(client, **options):
    return client.post(BASE + "/jobs", json=GEN | options, headers=MUTATION)


def upload(client, data, media_type="image/png"):
    return client.post(
        BASE + "/images", content=data, headers=MUTATION | {"Content-Type": media_type}
    )


def poll(client, job, statuses):
    deadline = monotonic() + 6
    while monotonic() < deadline:
        record = client.get(BASE + "/jobs/" + job).json()
        if record["status"] in statuses:
            return record
        sleep(0.05)
    pytest.fail(f"Estado final inesperado: {record}")


def test_discovery_and_optional_document_service(visual):
    client, comfy, _ = visual
    alive = client.get(BASE + "/status").json()
    assert alive["available"] and alive["ready"]
    assert alive["models"][0]["workflows"] == ["generate", "edit"]
    assert alive["inventory"]["diffusion_models"]
    comfy.ready = False
    assert client.get(BASE + "/status").json()["available"] is False
    assert post_job(client).status_code == 503
    assert client.get("/api/health").json() == {"status": "ok"}


@pytest.mark.parametrize(
    "changes",
    [
        {"workflow": "../../main"},
        {"workflow": "edit"},
        {"prompt": "   "},
        {"authorized": "inválido"},
        {"width": 777},
        {"model": "untrusted"},
        {"model": QWEN, "workflow": "generate"},
        {"profile": "lightning"},
        {"reference_ids": [str(uuid4())]},
        {"workflow_json": {"1": {"class_type": "Remote"}}},
        {"source_id": "../../fixtures"},
        {"seed": -1},
    ],
)
def test_validates_workflow_and_parameters(visual, changes):
    client, comfy, _ = visual
    assert post_job(client, **changes).status_code == 422
    assert comfy.graph is None


def test_import_job_history_and_original_provenance(visual):
    client, comfy, root = visual
    original = sample_image()
    source = upload(client, original).json()
    original_sha = hashlib.sha256(original).hexdigest()
    assert source["sha256"] == original_sha
    path = root / "visual/images" / source["id"].replace("-", "") / "original.image"
    assert path.read_bytes() == original
    response = post_job(client, workflow="edit", source_id=source["id"])
    assert response.status_code == 202
    job_id = response.json()["id"]
    running = poll(client, job_id, {"running"})
    assert 0 < running["progress"] < 100
    assert post_job(client).status_code == 409
    assert comfy.graph["16"]["inputs"]["latent"] == ["15", 0]
    assert comfy.graph["7"]["inputs"] == {"width": 512, "height": 512, "steps": 4}
    assert comfy.graph["10"]["inputs"]["noise_seed"] == 12
    assert comfy.graph["4"]["inputs"]["text"] == "Un cartel"
    assert comfy.graph["14"]["inputs"]["image"].startswith("lds-")
    assert client.get(BASE + "/jobs/" + job_id + "/result").status_code == 409
    comfy.result_ready.set()
    record = poll(client, job_id, {"completed"})
    assert record["total_ms"] > 0
    assert client.get(BASE + "/jobs").json()[0]["id"] == job_id
    assert path.read_bytes() == original
    exported = client.post(BASE + "/jobs/" + job_id + "/export", headers=MUTATION)
    assert exported.status_code == 200 and "attachment" in exported.headers["Content-Disposition"]
    result = client.get(BASE + "/jobs/" + job_id + "/result").content
    with (
        Image.open(io.BytesIO(exported.content)) as clean,
        Image.open(io.BytesIO(result)) as preview,
    ):
        assert clean.size == (512, 512)
        assert clean.tobytes() == preview.tobytes()
        metadata = json.loads(clean.info["LocalDocumentStudio.Provenance"])
    assert metadata["source_sha256"] == original_sha
    assert metadata["classification"] == "derivado-ia"
    assert "prompt" not in metadata["settings"]
    assert metadata["result_sha256"] == record["result_sha256"]
    path.write_bytes(b"changed")
    assert client.post(BASE + "/jobs/" + job_id + "/export", headers=MUTATION).status_code == 409
    assert post_job(client, workflow="edit", source_id=source["id"]).status_code == 409


def test_generated_result_survives_restart(visual):
    client, comfy, root = visual
    comfy.result_ready.set()
    job = post_job(client).json()["id"]
    record = poll(client, job, {"completed"})
    with TestClient(create_app(root, comfy_client=comfy), base_url="http://127.0.0.1") as restarted:
        assert restarted.get(BASE + "/jobs").json()[0] == record
        assert restarted.get(BASE + "/jobs/" + job + "/result").status_code == 200


def test_cancel_is_addressed_and_job_released(visual):
    client, comfy, _ = visual
    job = post_job(client).json()["id"]
    poll(client, job, {"running"})
    assert client.delete(BASE + "/jobs/" + job, headers=MUTATION).json()["status"] == "cancelling"
    poll(client, job, {"cancelled"})
    assert comfy.cancelled == [job]
    assert client.get(BASE + "/jobs/" + job + "/result").status_code == 409
    assert post_job(client).status_code == 202


def test_out_of_memory_is_visible_and_retryable(visual):
    client, comfy, _ = visual
    comfy.oom = True
    comfy.result_ready.set()
    job = post_job(client).json()["id"]
    assert poll(client, job, {"failed"})["code"] == "out_of_memory"
    comfy.oom = False
    assert post_job(client).status_code == 202
    assert execution_error([]).code == "execution_error"


def test_invalid_inputs_and_protected_paths(visual):
    client, _, root = visual
    assert upload(client, b"%PDF-").status_code == 422
    assert upload(client, b"%PDF-", "application/pdf").status_code == 415
    assert client.post(BASE + "/jobs", json=GEN).status_code == 403
    assert client.get(BASE + "/images/a%2fb/preview").status_code == 404
    assert client.get(BASE + f"/jobs/{uuid4()}").status_code == 404
    assert not (root / "visual/images").exists()


@pytest.mark.parametrize(
    "item",
    [
        {"filename": "../private.png", "subfolder": "", "type": "output"},
        {"filename": "other-job_00001_.png", "subfolder": "", "type": "output"},
        {"filename": "lds-job_00001_.png", "subfolder": "sub", "type": "output"},
        {"filename": "lds-job_00001_.png", "subfolder": "", "type": "input"},
    ],
)
def test_adapter_refuses_outside_results(item):
    with pytest.raises(ComfyError, match="ruta"):
        ComfyClient().result(item, "lds-job")


def test_reconciles_pending_cancellation_after_restart(tmp_path):
    comfy = FakeComfy()
    job = uuid4()
    comfy.id = str(job)
    folder = tmp_path / "visual/jobs" / job.hex
    folder.mkdir(parents=True)
    (folder / "record.json").write_text(
        json.dumps(
            {
                "id": str(job),
                "status": "cancelling",
                "created_at": "2026-12-12T10:00:00Z",
                "progress": 5,
                "source": None,
                "settings": GEN,
            }
        ),
        "utf-8",
    )
    app = create_app(tmp_path, comfy_client=comfy, comfy_runtime=tmp_path / "runtime")
    with TestClient(app, base_url="http://127.0.0.1") as restarted:
        poll(restarted, str(job), {"cancelled"})
        assert comfy.cancelled == [str(job)]


def test_candidate_inventory_validates_the_selected_profile(visual):
    client, comfy, _ = visual
    source = upload(client, sample_image()).json()["id"]
    options = {"model": QWEN, "workflow": "edit", "source_id": source}
    assert post_job(client, **options).status_code == 503
    comfy.install(QWEN)
    stats = client.get(BASE + "/status").json()
    _, qwen, longcat = stats["models"]
    assert qwen["installed"] and qwen["ready"] and not longcat["installed"]
    assert qwen["workflows"] == ["edit"] and qwen["references"] == 3
    assert qwen["profiles"][0]["available"]
    assert set(qwen["profiles"][1]["missing"]) == {"loras"}
    assert post_job(client, **options, profile="lightning").status_code == 503


def test_switch_models_after_cancel_and_verify_graph_and_history(visual):
    client, comfy, _ = visual
    comfy.install(QWEN, "lightning")
    comfy.install(LONGCAT)
    source, ref = [upload(client, sample_image()).json() for _ in range(2)]
    options = {"workflow": "edit", "source_id": source["id"]}
    qwen = options | {"model": QWEN, "profile": "lightning", "reference_ids": [ref["id"]]}
    first = post_job(client, **qwen).json()["id"]
    poll(client, first, {"running"})
    assert comfy.graph["4"]["inputs"]["image2"] == ["15", 0]
    assert comfy.graph["5"]["inputs"]["image2"] == ["15", 0]
    assert comfy.graph["11"]["inputs"]["model"] == ["17", 0]
    assert comfy.graph["11"]["inputs"]["steps"] == 4
    assert post_job(client, **options, model=LONGCAT).status_code == 409
    client.delete(BASE + "/jobs/" + first, headers=MUTATION)
    assert poll(client, first, {"cancelled"})["references"] == [ref]
    assert post_job(client, **options, model=LONGCAT, reference_ids=[ref["id"]]).status_code == 422
    comfy.result_ready.set()
    second = post_job(client, **options, model=LONGCAT).json()["id"]
    finished = poll(client, second, {"completed"})
    assert finished["settings"]["model"] == LONGCAT
    assert comfy.graph["2"]["inputs"]["type"] == "longcat_image"
    assert comfy.graph["11"]["inputs"]["steps"] == 8
    assert "loras" not in finished["weights"]
    assert comfy.graph["6"]["class_type"] == "ImageScale"
    assert comfy.graph["6"]["inputs"]["width"] == 512
    assert "vae" not in comfy.graph["4"]["inputs"]
    assert comfy.graph["11"]["inputs"]["latent_image"] == ["15", 0]
    assert comfy.graph["16"]["inputs"]["latent"] == ["15", 0]
    assert client.get("/api/health").status_code == 200


def test_multireference_result_keeps_each_original_hash(visual):
    client, comfy, root = visual
    refs = [upload(client, sample_image()).json() for _ in range(3)]
    assert (
        post_job(
            client, workflow="edit", source_id=refs[0]["id"], reference_ids=[refs[0]["id"]]
        ).status_code
        == 422
    )
    comfy.result_ready.set()
    key = post_job(
        client,
        workflow="edit",
        source_id=refs[0]["id"],
        reference_ids=[entry["id"] for entry in refs[1:]],
    ).json()["id"]
    record = poll(client, key, {"completed"})
    assert record["references"] == refs[1:]
    assert comfy.graph["8"]["inputs"]["positive"] == ["24", 0]
    exported = client.post(BASE + "/jobs/" + key + "/export", headers=MUTATION)
    with Image.open(io.BytesIO(exported.content)) as file:
        info = json.loads(file.info["LocalDocumentStudio.Provenance"])
    assert info["reference_sha256"] == [ref["sha256"] for ref in refs[1:]]
    (root / "visual/images" / refs[-1]["id"].replace("-", "") / "original.image").write_bytes(
        b"changed"
    )
    assert client.post(BASE + "/jobs/" + key + "/export", headers=MUTATION).status_code == 409


def test_managed_job_requests_memory_release_even_on_oom(visual, monkeypatch):
    client, comfy, _ = visual
    from studio.visual import VisualService

    original = VisualService.start
    released = []
    monkeypatch.setattr(comfy, "idle", lambda: True)
    monkeypatch.setattr(comfy, "release_if_idle", lambda: released.append(comfy.id))

    def run_managed(service, payload):
        service.managed_client = True
        monkeypatch.setattr(service.gpu, "require_headroom", lambda _: None)
        return original(service, payload)

    monkeypatch.setattr(VisualService, "start", run_managed)
    comfy.oom = True
    comfy.result_ready.set()
    job = post_job(client).json()["id"]
    assert poll(client, job, {"failed"})["code"] == "out_of_memory"
    assert released == [job]
    comfy.oom = False
    retry = post_job(client).json()["id"]
    assert poll(client, retry, {"completed"})["status"] == "completed"
    assert released == [job, retry]
