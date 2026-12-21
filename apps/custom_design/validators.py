from apps.delivery.validators import (
    MAX_PROFILE_PHOTO_SIZE,
    _validate_image,
    _validate_size,
)


def validate_design_image(file):
    _validate_size(file, MAX_PROFILE_PHOTO_SIZE)
    _validate_image(file)
