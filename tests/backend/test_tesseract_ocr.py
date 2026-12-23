from __future__ import annotations

import io
import subprocess
from types import SimpleNamespace

import pytest
from PIL import Image

from backend.app.routers import documents
from backend.app.services import tesseract_ocr
from backend.app.services.document_extraction import UnsupportedDocumentError


def _image_bytes(fmt: str) -> bytes:
    img = Image.new("RGB", (64, 32), (255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _multipage_tiff_bytes() -> bytes:
    p1 = Image.new("RGB", (64, 32), (255, 255, 255))
    p2 = Image.new("RGB", (64, 32), (240, 240, 240))
    buf = io.BytesIO()
    p1.save(buf, format="TIFF", save_all=True, append_images=[p2])
    return buf.getvalue()


def test_tesseract_png_and_jpeg_use_safe_subprocess(monkeypatch):
    calls: list[tuple[list[str], dict]] = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return SimpleNamespace(returncode=0, stdout=b"FACTURE 1149.75 CAD\n", stderr=b"")

    monkeypatch.setattr(tesseract_ocr.shutil, "which", lambda name: "/usr/bin/tesseract")
    monkeypatch.setattr(tesseract_ocr.subprocess, "run", fake_run)

    for fname, fmt in (("invoice.png", "PNG"), ("invoice.jpg", "JPEG")):
        text = tesseract_ocr.extract_image_text_with_tesseract(fname, _image_bytes(fmt), timeout_seconds=15)
        assert text == "FACTURE 1149.75 CAD"

    assert len(calls) == 2
    for cmd, kwargs in calls:
        assert cmd == ["/usr/bin/tesseract", "stdin", "stdout", "-l", "eng+fra", "--psm", "3"]
        assert kwargs["shell"] is False
        assert kwargs["timeout"] == 15
        assert kwargs["check"] is False
        assert kwargs["input"].startswith(b"\x89PNG\r\n\x1a\n")


def test_tesseract_multipage_tiff_joins_frames(monkeypatch):
    outputs = [b"Page one total", b"Page two tax"]

    def fake_run(cmd, **kwargs):
        return SimpleNamespace(returncode=0, stdout=outputs.pop(0), stderr=b"")

    monkeypatch.setattr(tesseract_ocr.shutil, "which", lambda name: "/usr/bin/tesseract")
    monkeypatch.setattr(tesseract_ocr.subprocess, "run", fake_run)

    text = tesseract_ocr.extract_image_text_with_tesseract("scan.tiff", _multipage_tiff_bytes())
    assert text == "Page one total\n\nPage two tax"


def test_tesseract_falls_back_from_eng_fra_to_eng(monkeypatch):
    langs: list[str] = []

    def fake_run(cmd, **kwargs):
        lang = cmd[cmd.index("-l") + 1]
        langs.append(lang)
        if lang == "eng+fra":
            return SimpleNamespace(
                returncode=1,
                stdout=b"",
                stderr=b"Error opening data file /usr/share/tessdata/fra.traineddata",
            )
        return SimpleNamespace(returncode=0, stdout=b"Fallback OK", stderr=b"")

    monkeypatch.setattr(tesseract_ocr.shutil, "which", lambda name: "/usr/bin/tesseract")
    monkeypatch.setattr(tesseract_ocr.subprocess, "run", fake_run)

    text = tesseract_ocr.extract_image_text_with_tesseract("invoice.png", _image_bytes("PNG"))
    assert text == "Fallback OK"
    assert langs == ["eng+fra", "eng"]


def test_tesseract_returns_empty_for_pdf_bytes_without_raising(monkeypatch):
    called = False

    def fake_run(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("subprocess must not run on PDF bytes")

    monkeypatch.setattr(tesseract_ocr.shutil, "which", lambda name: "/usr/bin/tesseract")
    monkeypatch.setattr(tesseract_ocr.subprocess, "run", fake_run)

    assert tesseract_ocr.extract_image_text_with_tesseract("scan.pdf#page=1", b"%PDF-1.4 dummy") == ""
    assert tesseract_ocr.extract_image_text_with_tesseract("blob.bin", b"  %PDF-1.7 dummy") == ""
    assert called is False


def test_tesseract_rejects_corrupt_bytes_and_timeout(monkeypatch):
    monkeypatch.setattr(tesseract_ocr.shutil, "which", lambda name: "/usr/bin/tesseract")

    with pytest.raises(UnsupportedDocumentError):
        tesseract_ocr.extract_image_text_with_tesseract("broken.png", b"not-an-image")

    def fake_timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="tesseract", timeout=5)

    monkeypatch.setattr(tesseract_ocr.subprocess, "run", fake_timeout)
    with pytest.raises(UnsupportedDocumentError, match="Délai"):
        tesseract_ocr.extract_image_text_with_tesseract("slow.png", _image_bytes("PNG"), timeout_seconds=5)


def test_build_default_image_ocr_and_router_wiring(monkeypatch, session):
    monkeypatch.setattr(tesseract_ocr.shutil, "which", lambda name: None)
    assert tesseract_ocr.build_default_image_ocr() is None
    assert documents._service(session)._image_ocr is None

    monkeypatch.setattr(tesseract_ocr.shutil, "which", lambda name: "/usr/bin/tesseract")
    assert tesseract_ocr.build_default_image_ocr() is tesseract_ocr.extract_image_text_with_tesseract
    assert documents._service(session)._image_ocr is tesseract_ocr.extract_image_text_with_tesseract
