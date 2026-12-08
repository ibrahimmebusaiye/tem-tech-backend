from __future__ import annotations

import os
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PUBLIC_UPLOAD_ROOT = Path(os.getenv("PUBLIC_UPLOAD_ROOT", str(PROJECT_ROOT / "public_uploads"))).resolve()
PRODUCT_IMAGE_DIRECTORY = PUBLIC_UPLOAD_ROOT / "products"
MAX_PRODUCT_IMAGE_SIZE_BYTES = 8 * 1024 * 1024
MAX_PRODUCT_IMAGE_DIMENSION = 8000
MAX_PRODUCT_IMAGE_PIXELS = 24_000_000
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


class PublicFileValidationError(ValueError):
    pass


async def store_product_image_upload(upload: UploadFile) -> str:
    raw = await upload.read(MAX_PRODUCT_IMAGE_SIZE_BYTES + 1)
    await upload.close()

    if not raw:
        raise PublicFileValidationError("The uploaded image is empty.")

    if len(raw) > MAX_PRODUCT_IMAGE_SIZE_BYTES:
        raise PublicFileValidationError("Product images must not exceed 8 MB.")

    try:
        with Image.open(BytesIO(raw)) as probe:
            image_format = (probe.format or "").upper()
            width, height = probe.size
            probe.verify()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise PublicFileValidationError("Upload a valid JPEG, PNG or WebP image.") from exc

    if image_format not in ALLOWED_IMAGE_FORMATS:
        raise PublicFileValidationError("Only JPEG, PNG and WebP images are allowed.")

    if (
        width <= 0
        or height <= 0
        or width > MAX_PRODUCT_IMAGE_DIMENSION
        or height > MAX_PRODUCT_IMAGE_DIMENSION
        or width * height > MAX_PRODUCT_IMAGE_PIXELS
    ):
        raise PublicFileValidationError("The image dimensions are too large.")

    try:
        with Image.open(BytesIO(raw)) as source:
            image = source.convert("RGBA" if "A" in source.getbands() else "RGB")
            output = BytesIO()
            image.save(
                output,
                format="WEBP",
                quality=86,
                method=5,
                exif=b"",
            )
            optimized = output.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise PublicFileValidationError("The image could not be processed.") from exc

    PRODUCT_IMAGE_DIRECTORY.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid4().hex}.webp"
    destination = PRODUCT_IMAGE_DIRECTORY / filename
    temporary = PRODUCT_IMAGE_DIRECTORY / f".{filename}.tmp"

    try:
        temporary.write_bytes(optimized)
        temporary.replace(destination)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise

    return f"/media/products/{filename}"


def delete_product_image(image_url: str | None) -> None:
    if not image_url or not image_url.startswith("/media/products/"):
        return

    filename = image_url.rsplit("/", 1)[-1]
    if not filename or Path(filename).name != filename:
        return

    root = PRODUCT_IMAGE_DIRECTORY.resolve()
    target = (root / filename).resolve()

    if target.is_relative_to(root) and target.is_file():
        target.unlink()
