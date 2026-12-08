from io import BytesIO

import pytest
from fastapi import UploadFile
from PIL import Image

from app.services import public_file_storage as storage


def make_png() -> bytes:
    image = Image.new("RGB", (32, 24), "red")
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


@pytest.mark.asyncio
async def test_product_image_upload_reencodes_and_uses_generated_name(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "PRODUCT_IMAGE_DIRECTORY", tmp_path)
    upload = UploadFile(filename="../../unsafe-name.png", file=BytesIO(make_png()))

    path = await storage.store_product_image_upload(upload)

    assert path.startswith("/media/products/")
    assert path.endswith(".webp")
    assert ".." not in path
    saved_file = tmp_path / path.rsplit("/", 1)[-1]
    assert saved_file.exists()
    with Image.open(saved_file) as result:
        assert result.format == "WEBP"
        assert result.size == (32, 24)


@pytest.mark.asyncio
async def test_product_image_upload_rejects_non_image(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "PRODUCT_IMAGE_DIRECTORY", tmp_path)
    upload = UploadFile(filename="not-image.txt", file=BytesIO(b"not an image"))

    with pytest.raises(storage.PublicFileValidationError):
        await storage.store_product_image_upload(upload)


@pytest.mark.asyncio
async def test_product_image_upload_rejects_oversized_file(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "PRODUCT_IMAGE_DIRECTORY", tmp_path)
    upload = UploadFile(
        filename="large.png",
        file=BytesIO(b"x" * (storage.MAX_PRODUCT_IMAGE_SIZE_BYTES + 1)),
    )

    with pytest.raises(storage.PublicFileValidationError, match="8 MB"):
        await storage.store_product_image_upload(upload)
