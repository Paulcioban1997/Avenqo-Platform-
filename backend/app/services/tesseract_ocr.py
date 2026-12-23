"""Local, isolated Tesseract OCR adapter for image uploads.

- Zero external network calls and zero AI credits consumed.
- Validates and normalizes bytes via Pillow (prevents malformed payloads and decompression bombs).
- Uses ``shell=False`` with the resolved ``tesseract`` binary, explicit timeout, and strict caps.
- Returns ``""`` cleanly when invoked with PDF bytes from ``_extract_pdf_bundle`` so scanned/mixed
  PDFs continue using their existing per-page warning without failing ingestion.
"""

from __future__ import annotations

import io
import shutil
import subprocess
from typing import Callable

from PIL import Image, ImageSequence

from .document_extraction import UnsupportedDocumentError

DEFAULT_TESSERACT_TIMEOUT_SECONDS = 30
DEFAULT_TESSERACT_MAX_BYTES = 25 * 1024 * 1024
DEFAULT_TESSERACT_MAX_PAGES = 20


def _is_pdf_payload(filename: str, content: bytes) -> bool:
    base_name = filename.split("#", 1)[0].strip().lower()
    if base_name.endswith(".pdf"):
        return True
    return content.lstrip()[:5] == b"%PDF-"


def _run_tesseract(
    tesseract_bin: str,
    png_bytes: bytes,
    *,
    lang: str,
    timeout_seconds: int,
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [tesseract_bin, "stdin", "stdout", "-l", lang, "--psm", "3"],
        input=png_bytes,
        capture_output=True,
        timeout=timeout_seconds,
        check=False,
        shell=False,
    )


def extract_image_text_with_tesseract(
    filename: str,
    content: bytes,
    *,
    timeout_seconds: int = DEFAULT_TESSERACT_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_TESSERACT_MAX_BYTES,
    max_pages: int = DEFAULT_TESSERACT_MAX_PAGES,
) -> str:
    """Extract text from PNG/JPEG/TIFF/WebP bytes using the local ``tesseract`` CLI."""
    if _is_pdf_payload(filename, content):
        return ""
    if len(content) > max_bytes:
        raise UnsupportedDocumentError("Image trop volumineuse pour l'OCR local.")

    tesseract_bin = shutil.which("tesseract")
    if not tesseract_bin:
        raise UnsupportedDocumentError("Moteur OCR local indisponible.")

    try:
        img = Image.open(io.BytesIO(content))
    except (Image.DecompressionBombError, OSError, ValueError) as exc:
        raise UnsupportedDocumentError("Image invalide ou corrompue pour l'OCR.") from exc

    pages: list[str] = []
    with img:
        for page_index, frame in enumerate(ImageSequence.Iterator(img)):
            if page_index >= max_pages:
                break
            try:
                rgb = frame.convert("RGB")
                buf = io.BytesIO()
                rgb.save(buf, format="PNG")
                png_bytes = buf.getvalue()
            except (Image.DecompressionBombError, OSError, ValueError) as exc:
                raise UnsupportedDocumentError("Image invalide ou corrompue pour l'OCR.") from exc

            try:
                result = _run_tesseract(
                    tesseract_bin,
                    png_bytes,
                    lang="eng+fra",
                    timeout_seconds=timeout_seconds,
                )
                stderr_text = result.stderr.decode("utf-8", errors="replace")
                if result.returncode != 0 and (
                    "fra" in stderr_text or "Failed loading language" in stderr_text
                ):
                    result = _run_tesseract(
                        tesseract_bin,
                        png_bytes,
                        lang="eng",
                        timeout_seconds=timeout_seconds,
                    )
            except subprocess.TimeoutExpired as exc:
                raise UnsupportedDocumentError("Délai OCR dépassé.") from exc

            if result.returncode != 0:
                raise UnsupportedDocumentError("Échec du moteur OCR local sur cette image.")

            text = result.stdout.decode("utf-8", errors="replace").strip()
            if text:
                pages.append(text)

    return "\n\n".join(pages)


def build_default_image_ocr() -> Callable[[str, bytes], str] | None:
    """Return the local Tesseract OCR callable when the binary is installed, else ``None``."""
    return extract_image_text_with_tesseract if shutil.which("tesseract") else None


__all__ = ["build_default_image_ocr", "extract_image_text_with_tesseract"]
