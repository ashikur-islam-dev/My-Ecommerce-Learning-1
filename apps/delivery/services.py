from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import DriverProfile
from .validators import validate_profile_photo, validate_document


User = get_user_model()


def _require_admin(reviewer):
    if not reviewer or not reviewer.is_authenticated:
        raise ValidationError("Authentication is required.")

    admin = User.objects.filter(
        pk=reviewer.pk,
        is_active=True,
        is_staff=True,
        role=User.Role.ADMIN,
    ).first()

    if admin is None:
        raise ValidationError("Only active admin staff can perform this action.")

    return admin


@transaction.atomic
def submit_driver_application(*, user, **application_data):
    """
    Submit a driver application.
    The user's role is not changed until admin approval.
    """
    locked_user = User.objects.select_for_update().get(pk=user.pk)

    if not locked_user.is_active:
        raise ValidationError("Inactive accounts cannot apply.")

    if locked_user.is_staff or locked_user.role != User.Role.CUSTOMER:
        raise ValidationError(
            "This account is not eligible to submit a driver application."
        )

    if DriverProfile.objects.filter(user=locked_user).exists():
        raise ValidationError(
            "A driver application already exists for this account."
        )

    required_fields = {
        "profile_photo",
        "nid_front",
        "nid_back",
        "driving_license",
        "vehicle_document",
        "vehicle_type",
        "vehicle_registration_number",
    }

    missing_fields = [
        field for field in required_fields
        if not application_data.get(field)
    ]

    if missing_fields:
        raise ValidationError({
            field: "This field is required."
            for field in missing_fields
        })

    unexpected_fields = set(application_data) - required_fields

    if unexpected_fields:
        raise ValidationError({
            field: "This field is not allowed."
            for field in unexpected_fields
        })

    file_validators = {
        "profile_photo": validate_profile_photo,
        "nid_front": validate_document,
        "nid_back": validate_document,
        "driving_license": validate_document,
        "vehicle_document": validate_document,
    }

    for field, validator in file_validators.items():
        try:
            validator(application_data[field])
        except DjangoValidationError as exc:
            raise ValidationError({field: exc.messages})

    return DriverProfile.objects.create(
        user=locked_user,
        **application_data,
    )


@transaction.atomic
def review_driver_application(*, profile, reviewer, approve):
    """
    Admin approves or rejects a pending driver application.
    User role becomes DRIVER only after approval.
    """
    reviewer = _require_admin(reviewer)

    if not isinstance(approve, bool):
        raise ValidationError("Approval decision must be true or false.")

    locked_profile = DriverProfile.objects.select_for_update().get(
        pk=profile.pk
    )
    locked_user = User.objects.select_for_update().get(
        pk=locked_profile.user_id
    )

    if locked_profile.application_status != DriverProfile.ApplicationStatus.PENDING:
        raise ValidationError(
            "Only pending driver applications can be reviewed."
        )

    if not locked_user.is_active:
        raise ValidationError("Inactive users cannot become drivers.")

    if approve:
        if locked_user.is_staff or locked_user.role != User.Role.CUSTOMER:
            raise ValidationError(
                "Only eligible customer accounts can be approved as drivers."
            )

        locked_profile.application_status = (
            DriverProfile.ApplicationStatus.APPROVED
        )
        locked_user.role = User.Role.DRIVER
        locked_user.save(update_fields=["role"])
    else:
        locked_profile.application_status = (
            DriverProfile.ApplicationStatus.REJECTED
        )
        locked_profile.is_online = False

    locked_profile.reviewed_by = reviewer
    locked_profile.reviewed_at = timezone.now()

    locked_profile.save(
        update_fields=[
            "application_status",
            "is_online",
            "reviewed_by",
            "reviewed_at",
            "updated_at",
        ]
    )

    return locked_profile


@transaction.atomic
def review_driver_kyc(*, profile, reviewer, verify):
    """
    Admin verifies or rejects KYC documents.
    KYC verification is separate from application approval.
    """
    reviewer = _require_admin(reviewer)

    if not isinstance(verify, bool):
        raise ValidationError("KYC decision must be true or false.")

    locked_profile = DriverProfile.objects.select_for_update().get(
        pk=profile.pk
    )
    locked_user = User.objects.select_for_update().get(
        pk=locked_profile.user_id
    )

    if locked_profile.application_status != DriverProfile.ApplicationStatus.APPROVED:
        raise ValidationError(
            "Only approved driver applications can undergo KYC verification."
        )

    if locked_user.role != User.Role.DRIVER or not locked_user.is_active:
        raise ValidationError("The driver account is not active or eligible.")

    if verify:
        locked_profile.kyc_status = DriverProfile.KYCStatus.VERIFIED
    else:
        locked_profile.kyc_status = DriverProfile.KYCStatus.REJECTED
        locked_profile.is_online = False

    locked_profile.save(
        update_fields=[
            "kyc_status",
            "is_online",
            "updated_at",
        ]
    )

    return locked_profile


@transaction.atomic
def set_driver_availability(*, profile, is_online):
    """
    Enable or disable driver availability.
    Only active, approved, KYC-verified drivers can go online.
    """
    if not isinstance(is_online, bool):
        raise ValidationError("is_online must be true or false.")

    locked_profile = DriverProfile.objects.select_for_update().get(
        pk=profile.pk
    )
    locked_user = User.objects.select_for_update().get(
        pk=locked_profile.user_id
    )

    if locked_profile.application_status != DriverProfile.ApplicationStatus.APPROVED:
        raise ValidationError("Driver application is not approved.")

    if locked_profile.kyc_status != DriverProfile.KYCStatus.VERIFIED:
        raise ValidationError("Driver KYC verification is required.")

    if not locked_user.is_active or locked_user.role != User.Role.DRIVER:
        raise ValidationError("This account is not an active driver.")

    locked_profile.is_online = is_online

    locked_profile.save(
        update_fields=["is_online", "updated_at"]
    )

    return locked_profile
