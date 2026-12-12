import hashlib
import json
import re
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from uuid import UUID, uuid4

MAX_PDF_BYTES = 50 * 1024 * 1024
WINDOWS_DEVICES = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])$", re.I)


def pdf_name(value: str) -> str:
    name = unicodedata.normalize("NFC", value)
    if (
        len(name) <= 4
        or len(name) > 160
        or not name.lower().endswith(".pdf")
        or name.startswith(".")
        or name != name.strip()
        or any(c in '<>:"/\\|?*' or unicodedata.category(c).startswith("C") for c in name)
        or WINDOWS_DEVICES.fullmatch(name.split(".", 1)[0].rstrip())
    ):
        raise ValueError("El nombre debe corresponder a un archivo PDF local.")
    return name


class DocumentStore:
    def __init__(self, root: Path, export_root: Path | None = None):
        self.root = root.resolve()
        self.export_store = DocumentStore(export_root) if export_root else None

    def create_root(self):
        self.root.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def staging(self):
        with TemporaryDirectory(prefix="upload-", dir=self.root) as tmp:
            directory = Path(tmp)
            stage = directory / "document"
            stage.mkdir()
            yield stage

    def publish(self, stage: Path, name: str, kind: str, pages: int, size: int, sha256: str):
        doc_id = uuid4()
        record = {
            "id": str(doc_id),
            "name": name,
            "kind": kind,
            "pages": pages,
            "size": size,
            "sha256": sha256,
        }
        (stage / "document.json").write_text(json.dumps(record, ensure_ascii=False), "utf-8")
        (stage / "exports").mkdir()
        stage.rename(self.root / doc_id.hex)
        return record

    @staticmethod
    def _checked(path: Path) -> Path:
        if path.resolve() != path or path.is_symlink() or path.is_junction():
            raise FileNotFoundError(path.name)
        return path

    def document(self, doc_id: UUID) -> tuple[Path, dict]:
        directory = self._checked(self.root / doc_id.hex)
        original = self._checked(directory / "original.pdf")
        metadata = self._checked(directory / "document.json")
        if not original.is_file() or not metadata.is_file():
            raise FileNotFoundError(str(doc_id))
        return original, json.loads(metadata.read_text("utf-8"))

    def sidecar(self, original: Path, name: str) -> Path:
        return self._checked(original.parent / name)

    @staticmethod
    def write_json(path: Path, value: dict):
        with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as file:
            temporary = Path(file.name)
        try:
            temporary.write_text(json.dumps(value, ensure_ascii=False), "utf-8")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    def export_path(self, original: Path, export_id: UUID, *, new=False) -> Path:
        filename = f"{export_id.hex}.pdf"
        if target := self.export_store:
            external = target._checked(target.root / "pdf" / original.parent.name / filename)
            if new:
                external.parent.mkdir(parents=True, exist_ok=True)
            if new or external.is_file():
                return external
        return self._checked(original.parent / "exports" / filename)

    def pdf_exports(self):
        for output in self.root.glob("*/exports/*.pdf"):
            yield self, output, output.parent.parent.name
        if target := self.export_store:
            for output in (target.root / "pdf").glob("*/*.pdf"):
                yield target, output, output.parent.name

    @staticmethod
    def hash_pdf(path: Path) -> str:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    def matches_original(self, path: Path, record: dict) -> bool:
        return self.hash_pdf(path) == record["sha256"]
