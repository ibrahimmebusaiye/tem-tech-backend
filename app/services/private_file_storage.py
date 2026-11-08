from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status
from PIL import Image, UnidentifiedImageError


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PRIVATE_UPLOAD_ROOT = PROJECT_ROOT / "private_uploads"

MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024

ALLOWED_IMAGE_FORMATS = {
    "JPEG": (".jpg", "image/jpeg"),
    "PNG": (".png", "image/png"),
    "WEBP": (".webp", "image/webp"),
}


@dataclass
class StoredEvidenceFile:
    storage_path: str
    original_filename: str
    content_type: str
    file_size_bytes: int
    evidence_type: str


def _safe_original_filename(filename: str | None) -> str:
    raw_name = (filename or "evidence").replace("\\", "/")
    safe_name = raw_name.split("/")[-1]

    safe_name = "".join(
        character
        for character in safe_name
        if character.isprintable() and character not in '<>:"|?*'
    ).strip()

    return (safe_name or "evidence")[:255]


def _store_bytes(content: bytes, subdirectory: str, extension: str) -> str:
    target_directory = PRIVATE_UPLOAD_ROOT / subdirectory
    target_directory.mkdir(parents=True, exist_ok=True)

    filename = f"{uuid4().hex}{extension}"
    destination = target_directory / filename

    try:
        destination.write_bytes(content)
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not store uploaded file.",
        ) from exc

    return str(destination.relative_to(PRIVATE_UPLOAD_ROOT))


async def store_image_upload(
    upload: UploadFile,
    subdirectory: str,
) -> str:
    if not upload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An image file is required.",
        )

    content = await upload.read(MAX_FILE_SIZE_BYTES + 1)
    await upload.close()

    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The uploaded image is empty.",
        )

    if len(content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Image must not exceed 5 MB.",
        )

    try:
        with Image.open(BytesIO(content)) as image:
            image_format = image.format
            image.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The uploaded file is not a valid image.",
        ) from exc

    image_details = ALLOWED_IMAGE_FORMATS.get(image_format)

    if image_details is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only JPEG, PNG, and WebP images are allowed.",
        )

    extension, _content_type = image_details
    return _store_bytes(content, subdirectory, extension)


async def store_evidence_upload(
    upload: UploadFile,
    subdirectory: str,
) -> StoredEvidenceFile:
    if not upload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An evidence file is required.",
        )

    original_filename = _safe_original_filename(upload.filename)
    content = await upload.read(MAX_FILE_SIZE_BYTES + 1)
    await upload.close()

    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The uploaded evidence file is empty.",
        )

    if len(content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Each evidence file must not exceed 5 MB.",
        )

    # Detect images from their actual contents, not the filename or MIME header.
    try:
        with Image.open(BytesIO(content)) as image:
            image_format = image.format
            image.verify()

        image_details = ALLOWED_IMAGE_FORMATS.get(image_format)

        if image_details is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Evidence images must be JPEG, PNG, or WebP.",
            )

        extension, content_type = image_details
        evidence_type = "image"

    except (UnidentifiedImageError, OSError, ValueError):
        # If it is not a valid supported image, check whether it is a PDF.
        if not content.startswith(b"%PDF-") or b"%%EOF" not in content[-1024:]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Evidence must be a valid JPEG, PNG, WebP, or PDF file.",
            )

        extension = ".pdf"
        content_type = "application/pdf"
        evidence_type = "document"

    storage_path = _store_bytes(content, subdirectory, extension)

    return StoredEvidenceFile(
        storage_path=storage_path,
        original_filename=original_filename,
        content_type=content_type,
        file_size_bytes=len(content),
        evidence_type=evidence_type,
    )