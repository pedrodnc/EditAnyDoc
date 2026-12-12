"""Persistent per-user Windows settings with compatibility for the existing .env."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

ROOT = Path(__file__).resolve().parents[1]
AI = Path.home() / "AI"
LOCAL = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Local Document Studio"
DEFAULT_WORK = AI / "work/local-document-studio"
ENV_KEYS = {
    "LDS_WORK_DIR": "work_dir",
    "LDS_OCR_PYTHON": "ocr_python",
    "LDS_OCR_MODELS": "ocr_models",
    "LDS_RESTORATION_PYTHON": "restoration_python",
    "LDS_SWINIR_MODELS": "swinir_models",
}

Port = Annotated[int, Field(ge=1024, le=65535)]


class ConfigError(ValueError):
    pass


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    api_port: Port = 8000
    vite_port: Port = 5173
    comfy_port: Port = 8188
    work_dir: Path = DEFAULT_WORK
    export_dir: Path | None = None
    state_dir: Path = ROOT / ".lds-runtime/managed"
    log_dir: Path = LOCAL / "logs"
    comfy_install: Path = AI / "tools/ComfyUI"
    comfy_runtime: Path = AI / "work/local-document-studio-comfyui"
    comfy_models: Path = AI / "models"
    ocr_python: Path = AI / "tools/local-document-studio-ocr/Scripts/python.exe"
    ocr_models: Path = AI / "models/local-document-studio-ocr"
    restoration_python: Path = AI / "tools/pytorch/Scripts/python.exe"
    swinir_models: Path = AI / "models/local-document-studio-swinir"
    open_browser: bool = True
    start_on_launcher_open: bool = False
    comfy_on_demand: bool = True
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    startup_seconds: Annotated[int, Field(ge=1, le=120)] = 25
    comfy_startup_seconds: Annotated[int, Field(ge=1, le=900)] = 180
    shutdown_seconds: Annotated[int, Field(ge=2, le=180)] = 20

    @model_validator(mode="after")
    def check_paths_and_ports(self):
        if len({self.api_port, self.vite_port, self.comfy_port}) != 3:
            raise ValueError("Los puertos API, Vite y ComfyUI deben ser distintos.")
        for key in type(self).model_fields:
            path = getattr(self, key)
            if not isinstance(path, Path):
                continue
            if not path.is_absolute() or path.drive.startswith("\\\\"):
                raise ValueError(f"{key} debe ser una ruta local absoluta.")
            resolved = path.resolve()
            if resolved.is_relative_to(ROOT) and not (
                key == "state_dir" and resolved.is_relative_to(ROOT / ".lds-runtime")
            ):
                raise ValueError(f"{key} debe quedar fuera del repositorio.")
            if path.exists() and (path.is_dir() == key.endswith("_python")):
                raise ValueError(f"{key} no corresponde al tipo de archivo o carpeta esperado.")
        return self

    @property
    def catalog_dir(self):
        return self.export_dir or self.work_dir / "artifacts/exports"

    @property
    def comfy_python(self):
        return self.comfy_install / "python_embeded/python.exe"


def settings_path():
    return Path(os.environ.get("LDS_SETTINGS_FILE", LOCAL / "settings.json"))


def read_legacy():
    env_file = ROOT / ".env"
    legacy = {}
    if env_file.is_file():
        for line in env_file.read_text("utf-8-sig").splitlines():
            key, _, value = line.strip().partition("=")
            if key in ENV_KEYS:
                legacy[ENV_KEYS[key]] = value.strip().strip("'\"")
    return legacy


def load_settings():
    try:
        if snapshot := os.environ.get("LDS_SETTINGS_SNAPSHOT"):
            return Settings.model_validate_json(snapshot)
        path = settings_path()
        values = read_legacy()
        if path.is_file():
            saved = json.loads(path.read_text("utf-8-sig"))
            if not isinstance(saved, dict):
                raise ConfigError("La configuración debe ser un objeto JSON.")
            values.update(saved)
        values.update(
            {field: os.environ[key] for key, field in ENV_KEYS.items() if key in os.environ}
        )
        return Settings.model_validate(values)
    except ValidationError as exc:
        fields = ", ".join(
            ".".join(map(str, issue["loc"])) for issue in exc.errors() if issue["loc"]
        )
        raise ConfigError(
            "Configuración inválida. " + (fields or "Comprueba rutas y puertos.")
        ) from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigError("No se pudo leer la configuración JSON.") from exc


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write((json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
