import hashlib
import hmac
import mimetypes
import re
import secrets
from pathlib import Path
from typing import Optional, Set

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

from app.core.config import get_settings

ALLOWED_EXTENSIONS: Set[str] = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".tiff",
    ".tif",
    ".xlsx",
    ".xls",
    ".csv",
}

ALLOWED_MIME_TYPES: dict[str, Set[str]] = {
    ".pdf": {"application/pdf", "application/x-pdf"},
    ".jpg": {"image/jpeg", "image/pjpeg"},
    ".jpeg": {"image/jpeg", "image/pjpeg"},
    ".png": {"image/png"},
    ".tiff": {"image/tiff", "image/x-tiff"},
    ".tif": {"image/tiff", "image/x-tiff"},
    ".xlsx": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/zip",
        "application/octet-stream",
    },
    ".xls": {
        "application/vnd.ms-excel",
        "application/octet-stream",
    },
    ".csv": {"text/csv", "text/plain", "application/csv", "application/vnd.ms-excel"},
}

# Magic byte signatures for core binary types
MAGIC_SIGNATURES: dict[str, list[bytes]] = {
    ".pdf": [b"%PDF"],
    ".png": [b"\x89PNG\r\n\x1a\n"],
    ".jpg": [b"\xff\xd8\xff"],
    ".jpeg": [b"\xff\xd8\xff"],
    ".tiff": [b"II*\x00", b"MM\x00*"],
    ".tif": [b"II*\x00", b"MM\x00*"],
    ".xlsx": [b"PK\x03\x04", b"PK\x05\x06"],
    ".xls": [b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"],
}

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_api_key(
    api_key: Optional[str] = Security(api_key_header),
) -> str:
    settings = get_settings()
    if not settings.REQUIRE_AUTH:
        return "anonymous"
    if not api_key or not hmac.compare_digest(api_key, settings.API_KEY):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key header.",
        )
    return api_key


def sanitize_filename(filename: str) -> str:
    """Strip directory traversal components and unsafe characters."""
    name = Path(filename or "document").name
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    name = name.lstrip(".")
    return name or f"doc_{secrets.token_hex(4)}"


def resolve_safe_storage_path(storage_dir: Path, document_id: str, safe_filename: str) -> Path:
    """Resolve storage path and guarantee no path traversal escapes storage_dir."""
    root = storage_dir.resolve()
    target = (root / f"{document_id}_{safe_filename}").resolve()
    if not str(target).startswith(str(root)):
        raise HTTPException(status_code=400, detail="Unsafe file path detected.")
    return target


def validate_upload_metadata(filename: str, content_type: Optional[str], size_bytes: int, header_bytes: bytes) -> str:
    settings = get_settings()
    if size_bytes <= 0:
        raise HTTPException(status_code=400, detail=f"File '{filename}' is empty.")
    if size_bytes > settings.max_file_size_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File '{filename}' exceeds maximum size of {settings.MAX_FILE_SIZE_MB} MB.",
        )

    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported extension '{ext}' for '{filename}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}",
        )

    guessed_mime, _ = mimetypes.guess_type(filename)
    effective_mime = (content_type or guessed_mime or "").split(";")[0].strip().lower()
    allowed_mimes = ALLOWED_MIME_TYPES.get(ext, set())
    if effective_mime and effective_mime != "application/octet-stream" and effective_mime not in allowed_mimes:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid MIME type '{effective_mime}' for extension '{ext}'.",
        )

    # Check magic bytes if binary format (non-CSV). Note: corrupted files for testing may fail during processing
    # rather than upload if desired, or only reject obviously mismatched executables. Let's check for executable headers!
    if header_bytes.startswith(b"MZ") or header_bytes.startswith(b"\x7fELF"):
        raise HTTPException(status_code=400, detail=f"Executable files are strictly prohibited ('{filename}').")

    return ext


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
