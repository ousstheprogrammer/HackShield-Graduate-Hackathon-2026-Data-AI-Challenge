"""Secure file validation: extension, size, magic bytes vs MIME, corruption, paths."""
from __future__ import annotations

import hashlib
import io
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from ..schemas.common import ErrorState

ALLOWED = {
    ".pdf": ("document", {"application/pdf"}),
    ".jpg": ("image", {"image/jpeg"}),
    ".jpeg": ("image", {"image/jpeg"}),
    ".png": ("image", {"image/png"}),
    ".svg": ("image", {"image/svg+xml"}),
    ".txt": ("document", {"text/plain"}),
}
_MAGIC = {".pdf": b"%PDF-", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".png": b"\x89PNG\r\n\x1a\n"}


class ValidationFailure(Exception):
    def __init__(self, code: str, reason: str, state: ErrorState = ErrorState.INVALID_INPUT):
        self.code, self.reason, self.state = code, reason, state
        super().__init__(f"{code}: {reason}")


@dataclass(frozen=True)
class ValidatedFile:
    path: Path
    kind: str  # image | document
    ext: str
    mime: str
    sha256: str
    size: int


def safe_filename(name: str) -> str:
    """Basename only, restricted charset, bounded length (no traversal, no hidden files)."""
    base = re.split(r"[\\/]", name or "")[-1]
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base).lstrip(".") or "file"
    stem, dot, ext = base.rpartition(".")
    return (stem[:80] + dot + ext[:10]) if dot else base[:90]


def resolve_within(root: Path, relative: str | Path) -> Path:
    """Resolve `relative` below `root`; raise if the result escapes the root."""
    root = Path(root).resolve()
    target = (root / relative).resolve()
    if root != target and root not in target.parents:
        raise ValidationFailure("path_traversal", f"path escapes allowed root: {relative}")
    return target


def ensure_within(root: Path, path: Path) -> Path:
    """Return the resolved absolute `path`; raise if it is not inside `root`."""
    root, target = Path(root).resolve(), Path(path).resolve()
    if root != target and root not in target.parents:
        raise ValidationFailure("path_traversal", f"path escapes allowed root: {Path(path).name}")
    return target


def validate_file(path: Path, max_mb: int = 10, claimed_mime: str | None = None) -> ValidatedFile:
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in ALLOWED:
        raise ValidationFailure("unsupported_extension", f"extension {ext or '(none)'} not allowed")
    if not path.is_file():
        raise ValidationFailure("file_missing", f"file not found: {path.name}")
    size = path.stat().st_size
    if size == 0:
        raise ValidationFailure("empty_file", "file is empty")
    if size > max_mb * 1024 * 1024:
        raise ValidationFailure("file_too_large", f"{size} bytes exceeds {max_mb} MB")
    kind, mimes = ALLOWED[ext]
    # a generic/absent MIME is not a claim; content is verified by magic bytes below. A *conflicting* MIME is rejected.
    claimed = (claimed_mime or "").split(";")[0].strip().lower()
    if claimed and claimed != "application/octet-stream" and claimed not in mimes:
        raise ValidationFailure("mime_mismatch", f"claimed MIME {claimed_mime} does not match {ext}")
    data = path.read_bytes()
    if ext in _MAGIC and not data.startswith(_MAGIC[ext]):
        raise ValidationFailure("bad_magic_bytes", f"content is not a valid {ext[1:].upper()}")
    _check_not_corrupt(ext, data)
    return ValidatedFile(path, kind, ext, sorted(mimes)[0], hashlib.sha256(data).hexdigest(), size)


def _check_not_corrupt(ext: str, data: bytes) -> None:
    try:
        if ext in (".png", ".jpg", ".jpeg"):
            from PIL import Image

            with Image.open(io.BytesIO(data)) as im:
                im.verify()
        elif ext == ".pdf":
            from ..pdflib import pdf_lib

            fitz = pdf_lib()

            with fitz.open(stream=data, filetype="pdf") as doc:
                if doc.page_count < 1:
                    raise ValueError("no pages")
        elif ext == ".svg":
            head = data[:4096].lower()
            if b"<!doctype" in head or b"<!entity" in head:
                raise ValueError("DTD/entities not allowed")
            root = ET.fromstring(data)
            if not root.tag.lower().endswith("svg"):
                raise ValueError("root element is not <svg>")
        elif ext == ".txt":
            if b"\x00" in data:
                raise ValueError("binary content")
            data.decode("utf-8")
    except ValidationFailure:
        raise
    except Exception as exc:  # noqa: BLE001 - any parser failure means corrupt input
        raise ValidationFailure("corrupted_file", f"{type(exc).__name__}: {exc}", ErrorState.INVALID_INPUT) from exc
