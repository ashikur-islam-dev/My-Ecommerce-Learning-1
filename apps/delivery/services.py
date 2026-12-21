from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import DriverProfile
from .validators import validate_profile_photo, validate_document


User = get_user_model()


@transaction.atomic
def update_driver_location(*, driver, latitude, longitude):
    """
    Update GPS coordinates only for a driver with an active delivery.
    """
    from .models import DeliveryAssignment

    profile = DriverProfile.objects.select_for_update().get(user=driver)

    active_statuses = [
        DeliveryAssignment.Status.ACCEPTED,
        DeliveryAssignment.Status.PICKED_UP,
        DeliveryAssignment.Status.ON_THE_WAY,
    ]

    has_active_delivery = DeliveryAssignment.objects.filter(
        driver=profile,
        status__in=active_statuses,
    ).exists()

    if not has_active_delivery:
        raise ValidationError(
            "Location can only be updated during an active delivery."
        )

    profile.latitude = latitude
    profile.longitude = longitude
    profile.last_location_at = timezone.now()
    profile.save(
        update_fields=[
            "latitude",
            "longitude",
            "last_location_at",
            "updated_at",
        ]
    )
    return profile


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


# ============================================================
# DELIVERY ASSIGNMENT AND SEQUENTIAL DRIVER OFFER SERVICES
# ============================================================

from datetime import timedelta


OFFER_TIMEOUT_SECONDS = 60


def _driver_is_eligible(profile, *, require_online=True):
    """Check whether a driver can receive or accept a delivery."""
    from apps.delivery.models import DeliveryAssignment

    user = User.objects.select_for_update().filter(
        pk=profile.user_id
    ).first()

    if user is None or not user.is_active or user.role != User.Role.DRIVER:
        return False

    if (
        profile.application_status != DriverProfile.ApplicationStatus.APPROVED
        or profile.kyc_status != DriverProfile.KYCStatus.VERIFIED
    ):
        return False

    if require_online and not profile.is_online:
        return False

    busy = DeliveryAssignment.objects.filter(
        driver=profile,
        status__in=[
            DeliveryAssignment.Status.ACCEPTED,
            DeliveryAssignment.Status.PICKED_UP,
            DeliveryAssignment.Status.ON_THE_WAY,
        ],
    ).exists()

    return not busy


@transaction.atomic
def create_delivery_assignment_for_order(*, order):
    """Create an assignment for a ready custom request or shipped order."""
    from apps.orders.models import Order, OrderItem
    from apps.custom_design.models import CustomRequest
    from .models import DeliveryAssignment

    locked_order = Order.objects.select_for_update().get(pk=order.pk)

    if locked_order.delivery_method != Order.DeliveryMethod.DELIVERY:
        raise ValidationError("Pickup orders do not require driver assignment.")

    custom_request = CustomRequest.objects.filter(order=locked_order).first()

    if custom_request is not None:
        if (
            custom_request.status != CustomRequest.Status.READY_FOR_DELIVERY
            or custom_request.delivery_method
            != CustomRequest.DeliveryMethod.DELIVERY
        ):
            raise ValidationError(
                "Custom design must be ready for delivery before assignment."
            )
    else:
        items = OrderItem.objects.filter(order=locked_order)

        if not items.exists():
            raise ValidationError("An empty order cannot be assigned.")

        if items.exclude(status=OrderItem.Status.SHIPPED).exists():
            raise ValidationError(
                "All order items must be shipped before driver assignment."
            )

    assignment, _ = DeliveryAssignment.objects.get_or_create(
        order=locked_order,
        defaults={"status": DeliveryAssignment.Status.PENDING},
    )

    if assignment.status == DeliveryAssignment.Status.PENDING:
        offer_next_driver(assignment=assignment)

    return assignment

@transaction.atomic
def offer_next_driver(*, assignment, timeout_seconds=OFFER_TIMEOUT_SECONDS):
    """
    Offer a pending delivery to the next eligible driver.
    Only one pending offer may exist for an assignment.
    """
    from .models import DeliveryAssignment, DriverOffer

    if (
        not isinstance(timeout_seconds, int)
        or isinstance(timeout_seconds, bool)
        or timeout_seconds <= 0
    ):
        raise ValidationError("Offer timeout must be a positive integer.")

    locked_assignment = DeliveryAssignment.objects.select_for_update().get(
        pk=assignment.pk
    )

    if (
        locked_assignment.status != DeliveryAssignment.Status.PENDING
        or locked_assignment.driver_id is not None
    ):
        return None

    now = timezone.now()

    current_offer = (
        DriverOffer.objects.select_for_update()
        .filter(
            assignment=locked_assignment,
            status=DriverOffer.Status.PENDING,
        )
        .first()
    )

    if current_offer:
        if current_offer.expires_at > now:
            return current_offer

        current_offer.status = DriverOffer.Status.EXPIRED
        current_offer.responded_at = now
        current_offer.save(
            update_fields=["status", "responded_at", "updated_at"]
        )

    candidates = (
        DriverProfile.objects.select_for_update()
        .filter(
            is_online=True,
            application_status=DriverProfile.ApplicationStatus.APPROVED,
            kyc_status=DriverProfile.KYCStatus.VERIFIED,
            user__is_active=True,
            user__role=User.Role.DRIVER,
        )
        .exclude(delivery_offers__assignment=locked_assignment)
        .exclude(
            delivery_offers__status=DriverOffer.Status.PENDING,
            delivery_offers__expires_at__gt=now,
        )
        .order_by("created_at", "pk")
    )

    for profile in candidates:
        if not _driver_is_eligible(profile):
            continue

        attempt_number = (
            DriverOffer.objects.filter(
                assignment=locked_assignment
            ).count() + 1
        )

        return DriverOffer.objects.create(
            assignment=locked_assignment,
            driver=profile,
            attempt_number=attempt_number,
            expires_at=now + timedelta(seconds=timeout_seconds),
        )

    # No eligible driver is currently available.
    # Keep the assignment pending for later retry or admin intervention.
    return None


@transaction.atomic
def respond_to_driver_offer(*, offer, driver, accept):
    """
    Driver accepts or rejects their own pending offer.
    Rejection or expiry immediately attempts the next driver.
    """
    from .models import DeliveryAssignment, DriverOffer

    if not isinstance(accept, bool):
        raise ValidationError("Decision must be true or false.")

    assignment_id = offer.assignment_id

    locked_assignment = DeliveryAssignment.objects.select_for_update().get(
        pk=assignment_id
    )

    locked_offer = DriverOffer.objects.select_for_update().get(
        pk=offer.pk,
        assignment=locked_assignment,
    )

    if locked_offer.driver.user_id != driver.pk:
        raise ValidationError("This offer does not belong to this driver.")

    if locked_offer.status != DriverOffer.Status.PENDING:
        raise ValidationError("This offer is no longer pending.")

    now = timezone.now()

    if locked_offer.expires_at <= now:
        locked_offer.status = DriverOffer.Status.EXPIRED
        locked_offer.responded_at = now
        locked_offer.save(
            update_fields=["status", "responded_at", "updated_at"]
        )

        next_offer = offer_next_driver(assignment=locked_assignment)
        return {
            "accepted": False,
            "expired": True,
            "next_offer": next_offer,
        }

    if locked_assignment.status != DeliveryAssignment.Status.PENDING:
        raise ValidationError("This delivery is no longer available.")

    profile = DriverProfile.objects.select_for_update().get(
        pk=locked_offer.driver_id
    )

    if accept:
        if not _driver_is_eligible(profile):
            raise ValidationError(
                "Driver is no longer eligible to accept this delivery."
            )

        locked_assignment.driver = profile
        locked_assignment.status = DeliveryAssignment.Status.ACCEPTED
        locked_assignment.assigned_at = now
        locked_assignment.accepted_at = now
        locked_assignment.save(
            update_fields=[
                "driver",
                "status",
                "assigned_at",
                "accepted_at",
                "updated_at",
            ]
        )

        locked_offer.status = DriverOffer.Status.ACCEPTED
        locked_offer.responded_at = now
        locked_offer.save(
            update_fields=["status", "responded_at", "updated_at"]
        )

        profile.is_online = False
        profile.save(update_fields=["is_online", "updated_at"])

        return {
            "accepted": True,
            "expired": False,
            "next_offer": None,
        }

    locked_offer.status = DriverOffer.Status.REJECTED
    locked_offer.responded_at = now
    locked_offer.save(
        update_fields=["status", "responded_at", "updated_at"]
    )

    next_offer = offer_next_driver(assignment=locked_assignment)

    return {
        "accepted": False,
        "expired": False,
        "next_offer": next_offer,
    }


@transaction.atomic
def expire_driver_offer(*, offer_id):
    """
    Expire a timed-out offer and try the next driver.
    This function can later be called by a Celery task.
    """
    from .models import DeliveryAssignment, DriverOffer

    assignment_id = DriverOffer.objects.values_list(
        "assignment_id", flat=True
    ).get(pk=offer_id)

    locked_assignment = DeliveryAssignment.objects.select_for_update().get(
        pk=assignment_id
    )

    locked_offer = DriverOffer.objects.select_for_update().get(
        pk=offer_id,
        assignment=locked_assignment,
    )

    if locked_offer.status != DriverOffer.Status.PENDING:
        return None

    if locked_offer.expires_at > timezone.now():
        return locked_offer

    locked_offer.status = DriverOffer.Status.EXPIRED
    locked_offer.responded_at = timezone.now()
    locked_offer.save(
        update_fields=["status", "responded_at", "updated_at"]
    )

    return offer_next_driver(assignment=locked_assignment)


@transaction.atomic
def admin_assign_driver(*, assignment, driver_profile, reviewer):
    """
    Admin manually assigns an eligible driver as fallback.
    Manual assignment does not require the driver to be online.
    """
    from .models import DeliveryAssignment, DriverOffer

    reviewer = _require_admin(reviewer)

    locked_assignment = DeliveryAssignment.objects.select_for_update().get(
        pk=assignment.pk
    )

    if (
        locked_assignment.status != DeliveryAssignment.Status.PENDING
        or locked_assignment.driver_id is not None
    ):
        raise ValidationError("This delivery cannot be manually assigned.")

    profile = DriverProfile.objects.select_for_update().get(
        pk=driver_profile.pk
    )

    if not _driver_is_eligible(profile, require_online=False):
        raise ValidationError("Selected driver is not eligible or is busy.")

    now = timezone.now()

    if DriverOffer.objects.filter(
        driver=profile,
        status=DriverOffer.Status.PENDING,
        expires_at__gt=now,
    ).exclude(assignment=locked_assignment).exists():
        raise ValidationError(
            "Selected driver already has another active delivery offer."
        )

    DriverOffer.objects.filter(
        assignment=locked_assignment,
        status=DriverOffer.Status.PENDING,
    ).update(
        status=DriverOffer.Status.CANCELLED,
        responded_at=now,
        updated_at=now,
    )

    locked_assignment.driver = profile
    locked_assignment.status = DeliveryAssignment.Status.ACCEPTED
    locked_assignment.assigned_at = now
    locked_assignment.accepted_at = now
    locked_assignment.save(
        update_fields=[
            "driver",
            "status",
            "assigned_at",
            "accepted_at",
            "updated_at",
        ]
    )

    profile.is_online = False
    profile.save(update_fields=["is_online", "updated_at"])

    return locked_assignment


# ============================================================
# DRIVER DELIVERY PROGRESSION AND OTP VERIFICATION
# ============================================================

@transaction.atomic
def update_driver_assignment_status(*, assignment, driver, new_status):
    """
    Driver may progress only:
    ACCEPTED -> PICKED_UP -> ON_THE_WAY.
    DELIVERED is exclusively handled by OTP verification.
    """
    from .models import DeliveryAssignment
    from rest_framework.exceptions import ValidationError

    allowed_transitions = {
        DeliveryAssignment.Status.ACCEPTED: (
            DeliveryAssignment.Status.PICKED_UP
        ),
        DeliveryAssignment.Status.PICKED_UP: (
            DeliveryAssignment.Status.ON_THE_WAY
        ),
    }

    if new_status == DeliveryAssignment.Status.DELIVERED:
        raise ValidationError(
            "Delivery can only be completed through OTP verification."
        )

    locked = DeliveryAssignment.objects.select_for_update().get(
        pk=assignment.pk
    )

    if locked.driver_id is None or locked.driver.user_id != driver.pk:
        raise ValidationError("This assignment does not belong to this driver.")

    expected_status = allowed_transitions.get(locked.status)

    if expected_status is None or new_status != expected_status:
        raise ValidationError(
            f"Cannot change assignment status from {locked.status} "
            f"to {new_status}."
        )

    now = timezone.now()
    locked.status = new_status
    update_fields = ["status", "updated_at"]

    if new_status == DeliveryAssignment.Status.PICKED_UP:
        locked.picked_up_at = now
        update_fields.append("picked_up_at")
    elif new_status == DeliveryAssignment.Status.ON_THE_WAY:
        locked.on_the_way_at = now
        update_fields.append("on_the_way_at")

    locked.save(update_fields=update_fields)
    return locked


@transaction.atomic
def generate_customer_delivery_otp(*, assignment, customer):
    """
    Generate a delivery OTP for the order owner.
    The plaintext OTP is returned only to the authenticated customer.
    """
    import secrets
    from django.contrib.auth.hashers import make_password
    from datetime import timedelta
    from rest_framework.exceptions import ValidationError
    from .models import DeliveryAssignment

    # Lock the order first to keep lock ordering consistent with
    # order-item status operations.
    from apps.orders.models import Order
    locked_order = Order.objects.select_for_update().get(
        pk=assignment.order_id
    )
    locked = DeliveryAssignment.objects.select_for_update().get(
        pk=assignment.pk,
        order=locked_order,
    )

    if locked_order.user_id != customer.pk:
        raise ValidationError("You do not own this order.")

    if locked.status != DeliveryAssignment.Status.ON_THE_WAY:
        raise ValidationError(
            "OTP can only be generated when the driver is on the way."
        )

    now = timezone.now()

    if (
        locked.delivery_otp_hash
        and locked.delivery_otp_expires_at
        and locked.delivery_otp_expires_at > now
    ):
        raise ValidationError(
            "A valid delivery OTP has already been issued."
        )

    otp = f"{secrets.randbelow(1_000_000):06d}"

    locked.delivery_otp_hash = make_password(otp)
    locked.delivery_otp_expires_at = now + timedelta(minutes=10)
    locked.delivery_otp_attempts = 0
    locked.delivery_otp_verified_at = None

    locked.save(
        update_fields=[
            "delivery_otp_hash",
            "delivery_otp_expires_at",
            "delivery_otp_attempts",
            "delivery_otp_verified_at",
            "updated_at",
        ]
    )

    return otp


@transaction.atomic
def verify_delivery_otp(*, assignment, driver, otp):
    from django.contrib.auth.hashers import check_password
    from rest_framework.exceptions import ValidationError
    from apps.orders.models import Order, OrderItem
    from apps.custom_design.models import CustomRequest
    from .models import DeliveryAssignment

    if not isinstance(otp, str) or not otp.isdigit() or len(otp) != 6:
        raise ValidationError("Enter a valid 6-digit delivery OTP.")

    # Lock order first, then assignment, then custom request.
    locked_order = Order.objects.select_for_update().get(
        pk=assignment.order_id
    )

    locked = DeliveryAssignment.objects.select_for_update().get(
        pk=assignment.pk,
        order=locked_order,
    )

    if locked.driver_id is None or locked.driver.user_id != driver.pk:
        raise ValidationError("This assignment does not belong to this driver.")

    if locked.status != DeliveryAssignment.Status.ON_THE_WAY:
        raise ValidationError(
            "OTP verification is allowed only when the driver is on the way."
        )

    if locked.delivery_otp_verified_at is not None:
        raise ValidationError("This delivery OTP has already been used.")

    if not locked.delivery_otp_hash or not locked.delivery_otp_expires_at:
        raise ValidationError("The customer has not generated a delivery OTP.")

    if locked.delivery_otp_attempts >= 5:
        raise ValidationError(
            "Maximum OTP attempts exceeded. Request customer support."
        )

    now = timezone.now()

    if locked.delivery_otp_expires_at <= now:
        raise ValidationError("Delivery OTP has expired.")

    locked.delivery_otp_attempts += 1

    if not check_password(otp, locked.delivery_otp_hash):
        locked.save(update_fields=["delivery_otp_attempts", "updated_at"])
        return None

    custom_request = CustomRequest.objects.select_for_update().filter(
        order=locked_order
    ).first()

    if custom_request is not None:
        if (
            custom_request.status != CustomRequest.Status.READY_FOR_DELIVERY
            or custom_request.delivery_method
            != CustomRequest.DeliveryMethod.DELIVERY
        ):
            raise ValidationError(
                "Custom design request is not ready to complete delivery."
            )

        if locked_order.delivery_method != Order.DeliveryMethod.DELIVERY:
            raise ValidationError("This custom order is not a delivery order.")

        custom_request.status = CustomRequest.Status.COMPLETED
        custom_request.save(update_fields=["status", "updated_at"])

    else:
        items = list(
            OrderItem.objects.select_for_update().filter(order=locked_order)
        )

        if not items:
            raise ValidationError("This order has no items.")

        if any(item.status != OrderItem.Status.SHIPPED for item in items):
            raise ValidationError(
                "Every order item must be shipped before delivery completion."
            )

        for item in items:
            item.status = OrderItem.Status.DELIVERED
            item.delivered_at = now
            item.save(
                update_fields=["status", "delivered_at", "updated_at"]
            )

    locked.status = DeliveryAssignment.Status.DELIVERED
    locked.delivered_at = now
    locked.delivery_otp_verified_at = now
    locked.delivery_otp_hash = ""

    locked.save(
        update_fields=[
            "status",
            "delivered_at",
            "delivery_otp_verified_at",
            "delivery_otp_hash",
            "delivery_otp_attempts",
            "updated_at",
        ]
    )

    locked_order.status = Order.Status.DELIVERED
    locked_order.save(update_fields=["status", "updated_at"])

    return locked