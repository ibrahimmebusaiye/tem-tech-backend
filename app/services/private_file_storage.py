
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePosixPath
from uuid import uuid4

from fastapi import HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError

from app.core.config import settings

PROJECT_ROOT = Path(__file__).resolve().parents[2]

PRIVATE_UPLOAD_ROOT = Path(
    settings.PRIVATE_UPLOAD_ROOT or (PROJECT_ROOT / "private_uploads")
).resolve()

_PUBLIC_UPLOAD_ROOT = (PROJECT_ROOT / "public_uploads").resolve()

if (
    PRIVATE_UPLOAD_ROOT == _PUBLIC_UPLOAD_ROOT
    or PRIVATE_UPLOAD_ROOT.is_relative_to(_PUBLIC_UPLOAD_ROOT)
):
    raise RuntimeError(
        "PRIVATE_UPLOAD_ROOT must be outside the public media directory."
    )


MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_DIMENSION = 8000
MAX_IMAGE_PIXELS = 24_000_000

ALLOWED_IMAGE_FORMATS = {
    "JPEG": {
        "extension": ".jpg",
        "content_type": "image/jpeg",
    },
    "PNG": {
        "extension": ".png",
        "content_type": "image/png",
    },
    "WEBP": {
        "extension": ".webp",
        "content_type": "image/webp",
    },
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


def _safe_subdirectory(subdirectory: str) -> Path:
    pure = PurePosixPath(subdirectory.replace("\\", "/"))

    if (
        pure.is_absolute()
        or not pure.parts
        or any(part in {"", ".", ".."} for part in pure.parts)
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid upload destination.",
        )

    if any(
        not part.replace("-", "").replace("_", "").isalnum()
        for part in pure.parts
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid upload destination.",
        )

    target = (PRIVATE_UPLOAD_ROOT / Path(*pure.parts)).resolve()

    if not target.is_relative_to(PRIVATE_UPLOAD_ROOT):
        raise HTTPException(
            status_code=400,
            detail="Invalid upload destination.",
        )

    return target


def _store_bytes(
    content: bytes,
    subdirectory: str,
    extension: str,
) -> str:
    target_directory = _safe_subdirectory(subdirectory)
    target_directory.mkdir(parents=True, exist_ok=True)

    filename = f"{uuid4().hex}{extension}"
    destination = target_directory / filename
    temporary = target_directory / f".{filename}.tmp"

    try:
        temporary.write_bytes(content)
        temporary.replace(destination)

    except OSError as exc:
        temporary.unlink(missing_ok=True)

        raise HTTPException(
            status_code=500,
            detail="Could not store uploaded file.",
        ) from exc

    return destination.relative_to(PRIVATE_UPLOAD_ROOT).as_posix()


def _validate_image(content: bytes) -> str:
    """
    Validate an image and return its actual detected format.

    The original uploaded bytes are retained. Images are not converted
    to another format.
    """
    try:
        with Image.open(BytesIO(content)) as source:
            image_format = (source.format or "").upper()

            if image_format not in ALLOWED_IMAGE_FORMATS:
                raise ValueError("Unsupported image format.")

            width, height = source.size

            if (
                width <= 0
                or height <= 0
                or width > MAX_IMAGE_DIMENSION
                or height > MAX_IMAGE_DIMENSION
                or width * height > MAX_IMAGE_PIXELS
            ):
                raise ValueError("Image dimensions exceed the allowed limit.")

            source.verify()

        return image_format

    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ) as exc:
        raise HTTPException(
            status_code=400,
            detail=(
                "Upload a valid JPEG, PNG or WebP image "
                "within the allowed dimensions."
            ),
        ) from exc


def _normalize_image(content: bytes) -> bytes:
    """
    Create an optimized WebP copy without EXIF metadata.

    This helper is retained for compatibility and optional image
    normalization. The upload storage functions do not use it,
    because uploaded images must preserve their original formats.
    """
    _validate_image(content)

    try:
        with Image.open(BytesIO(content)) as source:
            image = source.convert(
                "RGBA" if "A" in source.getbands() else "RGB"
            )

            output = BytesIO()

            image.save(
                output,
                format="WEBP",
                quality=84,
                method=5,
                exif=b"",
            )

            return output.getvalue()

    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ) as exc:
        raise HTTPException(
            status_code=400,
            detail="Could not normalize the uploaded image.",
        ) from exc



async def store_image_upload(
    upload: UploadFile,
    subdirectory: str,
) -> str:
    if not upload:
        raise HTTPException(
            status_code=400,
            detail="An image file is required.",
        )

    content = await upload.read(MAX_FILE_SIZE_BYTES + 1)
    await upload.close()

    if not content:
        raise HTTPException(
            status_code=400,
            detail="The uploaded image is empty.",
        )

    if len(content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Image must not exceed 5 MB.",
        )

    image_format = _validate_image(content)
    extension = ALLOWED_IMAGE_FORMATS[image_format]["extension"]

    return _store_bytes(
        content=content,
        subdirectory=subdirectory,
        extension=extension,
    )


async def store_evidence_upload(
    upload: UploadFile,
    subdirectory: str,
) -> StoredEvidenceFile:
    if not upload:
        raise HTTPException(
            status_code=400,
            detail="An evidence file is required.",
        )

    original_filename = _safe_original_filename(upload.filename)

    content = await upload.read(MAX_FILE_SIZE_BYTES + 1)
    await upload.close()

    if not content:
        raise HTTPException(
            status_code=400,
            detail="The uploaded evidence file is empty.",
        )

    if len(content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Each evidence file must not exceed 5 MB.",
        )

    try:
        image_format = _validate_image(content)

        file_details = ALLOWED_IMAGE_FORMATS[image_format]

        extension = file_details["extension"]
        content_type = file_details["content_type"]
        evidence_type = "image"

    except HTTPException:
        # PDFs are accepted only after a basic file signature and EOF check.
        # They are served as attachments, never rendered from the private path.
        if (
            not content.startswith(b"%PDF-")
            or b"%%EOF" not in content[-1024:]
        ):
            raise HTTPException(
                status_code=400,
                detail=(
                    "Evidence must be a valid JPEG, PNG, WebP, "
                    "or PDF file."
                ),
            )

        extension = ".pdf"
        content_type = "application/pdf"
        evidence_type = "document"

    storage_path = _store_bytes(
        content=content,
        subdirectory=subdirectory,
        extension=extension,
    )

    return StoredEvidenceFile(
        storage_path=storage_path,
        original_filename=original_filename,
        content_type=content_type,
        file_size_bytes=len(content),
        evidence_type=evidence_type,
    )
