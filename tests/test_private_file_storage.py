from io import BytesIO

import pytest
from fastapi import HTTPException, UploadFile
from PIL import Image

from app.services.private_file_storage import (
    store_evidence_upload,
    store_image_upload,
)


def make_test_image() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (10, 10), color="blue").save(buffer, format="PNG")
    return buffer.getvalue()


def make_test_pdf() -> bytes:
    return b"%PDF-1.4\nTest PDF content\n%%EOF"


@pytest.mark.asyncio
async def test_store_image_upload_accepts_valid_png(tmp_path, monkeypatch):
    import app.services.private_file_storage as storage

    monkeypatch.setattr(storage, "PRIVATE_UPLOAD_ROOT", tmp_path)

    upload = UploadFile(
        filename="original-name.png",
        file=BytesIO(make_test_image()),
        headers={"content-type": "image/png"},
    )

    saved_path = await store_image_upload(upload, "test-images")

    assert saved_path.endswith(".png")
    assert (tmp_path / saved_path).is_file()
    assert "original-name" not in saved_path


@pytest.mark.asyncio
async def test_store_image_upload_rejects_invalid_image(tmp_path, monkeypatch):
    import app.services.private_file_storage as storage

    monkeypatch.setattr(storage, "PRIVATE_UPLOAD_ROOT", tmp_path)

    upload = UploadFile(
        filename="fake.png",
        file=BytesIO(b"this is not an image"),
        headers={"content-type": "image/png"},
    )

    with pytest.raises(HTTPException) as exc_info:
        await store_image_upload(upload, "test-images")

    assert exc_info.value.status_code == 400
    assert list(tmp_path.rglob("*")) == []


@pytest.mark.asyncio
async def test_store_evidence_upload_accepts_valid_png(tmp_path, monkeypatch):
    import app.services.private_file_storage as storage

    monkeypatch.setattr(storage, "PRIVATE_UPLOAD_ROOT", tmp_path)

    upload = UploadFile(
        filename="repair-proof.png",
        file=BytesIO(make_test_image()),
        headers={"content-type": "image/png"},
    )

    result = await store_evidence_upload(upload, "test-evidence")

    assert result.evidence_type == "image"
    assert result.content_type == "image/png"
    assert result.original_filename == "repair-proof.png"
    assert result.file_size_bytes == len(make_test_image())
    assert result.storage_path.endswith(".png")
    assert (tmp_path / result.storage_path).is_file()


@pytest.mark.asyncio
async def test_store_evidence_upload_accepts_valid_pdf(tmp_path, monkeypatch):
    import app.services.private_file_storage as storage

    monkeypatch.setattr(storage, "PRIVATE_UPLOAD_ROOT", tmp_path)

    pdf_content = make_test_pdf()
    upload = UploadFile(
        filename="certificate.pdf",
        file=BytesIO(pdf_content),
        headers={"content-type": "application/pdf"},
    )

    result = await store_evidence_upload(upload, "test-evidence")

    assert result.evidence_type == "document"
    assert result.content_type == "application/pdf"
    assert result.original_filename == "certificate.pdf"
    assert result.file_size_bytes == len(pdf_content)
    assert result.storage_path.endswith(".pdf")
    assert (tmp_path / result.storage_path).is_file()


@pytest.mark.asyncio
async def test_store_evidence_upload_rejects_invalid_file(tmp_path, monkeypatch):
    import app.services.private_file_storage as storage

    monkeypatch.setattr(storage, "PRIVATE_UPLOAD_ROOT", tmp_path)

    upload = UploadFile(
        filename="fake.pdf",
        file=BytesIO(b"not a real PDF or image"),
        headers={"content-type": "application/pdf"},
    )

    with pytest.raises(HTTPException) as exc_info:
        await store_evidence_upload(upload, "test-evidence")

    assert exc_info.value.status_code == 400
    assert list(tmp_path.rglob("*")) == []


@pytest.mark.asyncio
async def test_store_evidence_upload_rejects_oversized_file(tmp_path, monkeypatch):
    import app.services.private_file_storage as storage

    monkeypatch.setattr(storage, "PRIVATE_UPLOAD_ROOT", tmp_path)

    oversized_content = b"%PDF-" + b"x" * storage.MAX_FILE_SIZE_BYTES
    upload = UploadFile(
        filename="too-large.pdf",
        file=BytesIO(oversized_content),
        headers={"content-type": "application/pdf"},
    )

    with pytest.raises(HTTPException) as exc_info:
        await store_evidence_upload(upload, "test-evidence")

    assert exc_info.value.status_code == 413
    assert list(tmp_path.rglob("*")) == []