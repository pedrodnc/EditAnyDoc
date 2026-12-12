"""Restoration process. Runs in the optional Windows image-processing environment."""

import hashlib
import json
import sys
from pathlib import Path
from time import perf_counter

CODE_SHA = "9e143898679ebeebc5d2fc94ad1b89c38aa4a4d43da4e0fcba0f93e476994913"
WEIGHTS_SHA = "3b906265f869a90793e91f4532f7b3aa4de8146195acd156464bbe9b473a482d"
TILES = (378, 189, 98)
HALO = 35


def load_swinir(root):
    import torch

    code = (root / "network_swinir.py").read_bytes()
    weights = root / "swinir-color-jpeg30.pth"
    with weights.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if hashlib.sha256(code).hexdigest() != CODE_SHA or digest != WEIGHTS_SHA:
        raise ValueError("unexpected model artifact")

    # The published implementation only uses timm for these training/util functions.
    # Stochastic depth is disabled for this inference configuration.
    definition = code.decode("utf-8").replace(
        "from timm.models.layers import DropPath, to_2tuple, trunc_normal_",
        "from torch.nn import Identity as DropPath\n"
        "from torch.nn.init import trunc_normal_\n"
        "def to_2tuple(value): return value if isinstance(value, tuple) else (value, value)",
    )
    namespace = {"__name__": "pinned_swinir"}
    exec(compile(definition, "network_swinir.py", "exec"), namespace)
    model = namespace["SwinIR"](
        upscale=1,
        in_chans=3,
        img_size=126,
        window_size=7,
        img_range=255.0,
        depths=[6] * 6,
        embed_dim=180,
        num_heads=[6] * 6,
        mlp_ratio=2,
        upsampler="",
        resi_connection="1conv",
        drop_path_rate=0,
    )
    state = torch.load(weights, map_location="cpu", weights_only=True)
    model.load_state_dict(state["params"], strict=True)
    return model.eval().to("cuda")


def tiled(image, model, size, progress):
    import cv2
    import numpy as np
    import torch

    height, width = image.shape[:2]
    output = np.empty_like(image)
    count = ((height + size - 1) // size) * ((width + size - 1) // size)
    done = 0
    with torch.inference_mode():
        for y in range(0, height, size):
            for x in range(0, width, size):
                end_y, end_x = min(y + size, height), min(x + size, width)
                y0, x0 = max(0, y - HALO), max(0, x - HALO)
                region = image[y0 : end_y + HALO, x0 : end_x + HALO]
                h, w = region.shape[:2]
                padded = cv2.copyMakeBorder(region, 0, -h % 7, 0, -w % 7, cv2.BORDER_REFLECT)
                rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)
                tensor = torch.from_numpy(rgb).to("cuda").permute(2, 0, 1)[None].float() / 255
                result = model(tensor)[0, :, y - y0 : end_y - y0, x - x0 : end_x - x0]
                if not torch.isfinite(result).all().item():
                    raise ValueError("nonfinite model output")
                pixels = (result.clamp(0, 1) * 255).round().byte().permute(1, 2, 0).cpu().numpy()
                output[y:end_y, x:end_x] = pixels[:, :, ::-1]
                done += 1
                progress(15 + int(43 * done / count))
    return output


def neural(image, root, progress):
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable")
    torch.cuda.set_per_process_memory_fraction(0.35)
    torch.cuda.reset_peak_memory_stats()
    model = load_swinir(root)
    for size in TILES:
        try:
            restored = tiled(image, model, size, progress)
        except torch.OutOfMemoryError:
            pass
        else:
            torch.cuda.synchronize()
            mib = 1024**2
            return restored, {
                "tile": size,
                "vram_allocated_mib": round(torch.cuda.max_memory_allocated() / mib, 2),
                "vram_reserved_mib": round(torch.cuda.max_memory_reserved() / mib, 2),
                "runtime": torch.__version__,
                "device": torch.cuda.get_device_name(),
            }
        torch.cuda.empty_cache()
    raise torch.OutOfMemoryError("tile budget exhausted")


def conventional(image, settings):
    import cv2

    if settings["denoise"]:
        image = cv2.medianBlur(image, 3)
    if settings["illumination"] or settings["contrast"]:
        lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
        luminance = lab[:, :, 0].copy()
        if settings["illumination"]:
            height, width = luminance.shape
            factor = min(1, 384 / max(height, width))
            small = cv2.resize(
                luminance,
                (max(1, round(width * factor)), max(1, round(height * factor))),
                interpolation=cv2.INTER_AREA,
            )
            background = cv2.GaussianBlur(small, (0, 0), 9)
            background = cv2.resize(background, (width, height), interpolation=cv2.INTER_LINEAR)
            # Correct broad shadows with a bounded additive offset.
            offset = cv2.subtract(230, background)
            luminance = cv2.add(luminance, cv2.min(offset, 42))
        if settings["contrast"]:
            enhanced = cv2.createCLAHE(clipLimit=1.6, tileGridSize=(8, 8)).apply(luminance)
            luminance = cv2.addWeighted(luminance, 0.65, enhanced, 0.35, 0)
        lab[:, :, 0] = luminance
        image = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    return image


def run(directory, model_root, settings):
    import cv2
    import numpy as np
    import psutil

    started = perf_counter()
    cv2.setNumThreads(4)

    def progress(value):
        (directory / "progress").write_text(str(value), encoding="ascii")

    source = cv2.imdecode(
        np.frombuffer((directory / "source.png").read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR
    )
    if source is None:
        raise ValueError("image decode failed")
    metrics = {"vram_allocated_mib": 0, "vram_reserved_mib": 0, "runtime": cv2.__version__}
    if settings["engine"] == "swinir":
        result, metrics = neural(source, model_root, progress)
        strength = settings["strength"] / 100
        result = cv2.addWeighted(source, 1 - strength, result, strength, 0)
    else:
        result = conventional(source, settings)
    progress(59)
    if settings["scale"] == 2:
        result = cv2.resize(result, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    ok, encoded = cv2.imencode(".png", result, [cv2.IMWRITE_PNG_COMPRESSION, 2])
    if not ok:
        raise ValueError("image encode failed")
    (directory / "result.png").write_bytes(encoded.tobytes())
    return metrics | {
        "elapsed_ms": round((perf_counter() - started) * 1000),
        "peak_ram_mib": round(psutil.Process().memory_info().peak_wset / 1024**2, 2),
        "width": result.shape[1],
        "height": result.shape[0],
    }


if __name__ == "__main__":
    try:
        metrics = run(Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3]))
        print(json.dumps(metrics))
    except Exception as error:
        # Fixed error codes only. No path, text, or diagnostic from model inputs.
        print("oom" if type(error).__name__ == "OutOfMemoryError" else "engine_error")
        sys.exit(1)
