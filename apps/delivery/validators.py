from io import BytesIO

from PIL import Image, UnidentifiedImageError
from django.core.exceptions import ValidationError


MAX_PROFILE_PHOTO_SIZE = 5 * 1024 * 1024
MAX_DOCUMENT_SIZE = 10 * 1024 * 1024

ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG"}


def _validate_size(file, max_size):
    if file.size > max_size:
        raise ValidationError(
            f"File size cannot exceed {max_size // (1024 * 1024)} MB."
        )


def _validate_image(file):
    try:
        file.seek(0)
        image = Image.open(file)
        image.verify()

        if image.format not in ALLOWED_IMAGE_FORMATS:
            raise ValidationError("Only JPEG and PNG images are allowed.")

        file.seek(0)
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise ValidationError("The uploaded file is not a valid JPEG or PNG image.")
    finally:
        file.seek(0)


def validate_profile_photo(file):
    _validate_size(file, MAX_PROFILE_PHOTO_SIZE)
    _validate_image(file)


def validate_document(file):
    _validate_size(file, MAX_DOCUMENT_SIZE)

    file.seek(0)
    header = file.read(5)

    if header == b"%PDF-":
        file.seek(0, 2)
        file_size = file.tell()
        file.seek(max(0, file_size - 1024))
        tail = file.read()
        file.seek(0)

        if b"%%EOF" not in tail:
            raise ValidationError("The uploaded PDF file is invalid.")
        return

    _validate_image(file)
