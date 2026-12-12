"""Registry and native ComfyUI graphs for the local visual workspace."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

WORKFLOWS = Path(__file__).with_name("workflows")
MODEL = "flux2-klein-4b"
QWEN = "qwen-edit-2511"
LONGCAT = "longcat-edit-turbo"
DIMENSIONS = (512, 768, 1024, 1280, 1536)


@dataclass(frozen=True)
class Profile:
    label: str
    steps: int
    cfg: float
    adapter: str | None = None


@dataclass(frozen=True)
class Model:
    label: str
    quantization: str
    capabilities: str
    workflows: tuple[str, ...]
    references: int
    files: dict[str, str]
    profiles: dict[str, Profile]


FLUX_WEIGHTS = {
    item["folder"]: Path(item["path"]).name
    for item in json.loads((WORKFLOWS / "comfy-install.json").read_bytes())["models"]
}
_MANIFEST = json.loads((WORKFLOWS / "visual-weights.json").read_bytes())
_WEIGHTS = {
    Path(item["path"]).name: item
    for entries in _MANIFEST.values()
    for item in entries
    if "path" in item
}


def _candidate_files(model):
    files = {}
    for item in _MANIFEST[model]:
        if "shared" in item:
            item = _WEIGHTS[item["shared"]]
        files[item["folder"]] = Path(item["path"]).name
    return files


QWEN_FILES = _candidate_files(QWEN)
LIGHTNING = QWEN_FILES.pop("loras")
MODELS = {
    MODEL: Model(
        "FLUX.2 [klein] 4B · FP8",
        "Transformer FP8 · codificador FP4",
        "Generación y edición rápida con hasta tres referencias.",
        ("generate", "edit"),
        3,
        FLUX_WEIGHTS,
        {"default": Profile("Destilado", 4, 1)},
    ),
    QWEN: Model(
        "Qwen-Image-Edit 2511 · FP8",
        "Transformer FP8 mixto · codificador FP8",
        "Edición de identidades, objetos y texto con hasta tres referencias.",
        ("edit",),
        3,
        QWEN_FILES,
        {"default": Profile("Completo", 40, 4), "lightning": Profile("Lightning", 4, 1, LIGHTNING)},
    ),
    LONGCAT: Model(
        "LongCat-Image-Edit Turbo · BF16",
        "Transformer BF16 · codificador FP8",
        "Edición de una imagen por instrucciones, incluido texto en diseños.",
        ("edit",),
        1,
        _candidate_files(LONGCAT),
        {"default": Profile("Turbo", 8, 1)},
    ),
}
MODEL_DIRECTORIES = tuple({kind: None for model in MODELS.values() for kind in model.files}) + (
    "loras",
)


def weights_for(model, profile="default"):
    entry = MODELS[model]
    adapter = entry.profiles[profile].adapter
    return entry.files | ({"loras": adapter} if adapter else {})


def reference_ids(settings):
    return [key for key in [settings.get("source_id"), *settings.get("reference_ids", [])] if key]


def reference_name(prefix, index):
    return prefix + (f"-{index + 1}" if index else "") + ".png"


def make_graph(record):
    settings = record["settings"]
    model = settings.get("model", MODEL)
    profile_name = settings.get("profile", "default")
    profile = MODELS[model].profiles[profile_name]
    workflow = settings["workflow"]
    raw = (WORKFLOWS / f"{model.removesuffix('-4b')}-{workflow}.json").read_bytes()
    graph = json.loads(raw)
    size = {axis: settings[axis] for axis in ("width", "height")}
    prefix = "lds-" + UUID(record["id"]).hex
    graph["6"]["inputs"].update(size)
    graph["13"]["inputs"]["filename_prefix"] = prefix
    refs = reference_ids(settings)

    if model == MODEL:
        graph["4"]["inputs"]["text"] = settings["prompt"]
        graph["7"]["inputs"].update(size)
        graph["10"]["inputs"]["noise_seed"] = settings["seed"]
        if workflow == "edit":
            graph["14"]["inputs"]["image"] = reference_name(prefix, 0)
            for index in range(1, len(refs)):
                load, encode, positive, negative = (
                    str(node) for node in range(18 + (index - 1) * 4, 22 + (index - 1) * 4)
                )
                graph[load] = _node("LoadImage", image=reference_name(prefix, index))
                graph[encode] = _node("VAEEncode", pixels=[load, 0], vae=["3", 0])
                for node, kind in ((positive, "positive"), (negative, "negative")):
                    inputs = graph["8"]["inputs"]
                    graph[node] = _node(
                        "ReferenceLatent", conditioning=inputs[kind], latent=[encode, 0]
                    )
                    inputs[kind] = [node, 0]
    else:
        graph["4"]["inputs"]["prompt"] = settings["prompt"]
        graph["11"]["inputs"].update(seed=settings["seed"], steps=profile.steps, cfg=profile.cfg)
        for index in range(len(refs)):
            node = str(14 + index)
            graph[node] = _node("LoadImage", image=reference_name(prefix, index))
            if model == QWEN:
                for conditioning in ("4", "5"):
                    graph[conditioning]["inputs"][f"image{index + 1}"] = [node, 0]
        if profile.adapter:
            graph["17"] = _node(
                "LoraLoaderModelOnly", model=["8", 0], lora_name=profile.adapter, strength_model=1
            )
            graph["11"]["inputs"]["model"] = ["17", 0]

    # Preserve the workflow checksum for historical FLUX jobs with up to one reference.
    provenance = (
        raw
        if model == MODEL and len(refs) <= 1
        else raw
        + json.dumps(
            {
                "profile": profile_name,
                "steps": profile.steps,
                "cfg": profile.cfg,
                "references": len(refs),
            }
        ).encode()
    )
    return graph, hashlib.sha256(provenance).hexdigest()


def _node(class_type, **inputs):
    return {"class_type": class_type, "inputs": inputs}
