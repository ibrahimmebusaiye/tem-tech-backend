from io import BytesIO

import pytest
from fastapi import HTTPException
from PIL import Image

from app.services import private_file_storage as storage


def test_private_upload_subdirectory_rejects_traversal(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "PRIVATE_UPLOAD_ROOT", tmp_path.resolve())
    with pytest.raises(HTTPException):
        storage._safe_subdirectory("../public_uploads")
    with pytest.raises(HTTPException):
        storage._safe_subdirectory("/tmp/escape")


def test_private_image_normalization_outputs_webp_without_exif():
    source = Image.new("RGB", (32, 32), "white")
    stream = BytesIO()
    source.save(stream, format="JPEG", exif=b"Exif\x00\x00dummy metadata")
    normalized = storage._normalize_image(stream.getvalue())
    with Image.open(BytesIO(normalized)) as result:
        assert result.format == "WEBP"
        assert not result.getexif()
