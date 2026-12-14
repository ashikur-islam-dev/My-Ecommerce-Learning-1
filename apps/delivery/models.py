from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models

from apps.core.models import BaseModel
from apps.orders.models import Order
from .storage import PrivateDocumentStorage
from .validators import validate_profile_photo, validate_document


class DriverProfile(BaseModel):
    class ApplicationStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    class KYCStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Rejected"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="driver_profile",
    )

    profile_photo = models.FileField(
        upload_to="driver_documents/photos/",
        storage=PrivateDocumentStorage(),
        validators=[validate_profile_photo],
    )
    nid_front = models.FileField(
        upload_to="driver_documents/nid/",
        storage=PrivateDocumentStorage(),
        validators=[validate_document],
    )
    nid_back = models.FileField(
        upload_to="driver_documents/nid/",
        storage=PrivateDocumentStorage(),
        validators=[validate_document],
    )
    driving_license = models.FileField(
        upload_to="driver_documents/licenses/",
        storage=PrivateDocumentStorage(),
        validators=[validate_document],
    )
    vehicle_document = models.FileField(
        upload_to="driver_documents/vehicles/",
        storage=PrivateDocumentStorage(),
        validators=[validate_document],
    )

    vehicle_type = models.CharField(max_length=100)
    vehicle_registration_number = models.CharField(
        max_length=100,
        unique=True,
    )

    application_status = models.CharField(
        max_length=20,
        choices=ApplicationStatus.choices,
        default=ApplicationStatus.PENDING,
    )
    kyc_status = models.CharField(
        max_length=20,
        choices=KYCStatus.choices,
        default=KYCStatus.PENDING,
    )

    is_online = models.BooleanField(default=False)

    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(-90),
            MaxValueValidator(90),
        ],
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(-180),
            MaxValueValidator(180),
        ],
    )
    last_location_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    applied_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_driver_applications",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Driver: {self.user.email}"


class DeliveryAssignment(BaseModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Finding Driver"
        ACCEPTED = "accepted", "Accepted"
        PICKED_UP = "picked_up", "Picked Up"
        ON_THE_WAY = "on_the_way", "On The Way"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"

    order = models.OneToOneField(
        Order,
        on_delete=models.PROTECT,
        related_name="delivery_assignment",
    )
    driver = models.ForeignKey(
        DriverProfile,
        on_delete=models.PROTECT,
        related_name="delivery_assignments",
        null=True,
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    assigned_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    picked_up_at = models.DateTimeField(null=True, blank=True)
    on_the_way_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    # Store only a secure hash; never store the plaintext delivery OTP.
    delivery_otp_hash = models.CharField(
        max_length=128,
        blank=True,
        default="",
    )
    delivery_otp_expires_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    delivery_otp_attempts = models.PositiveSmallIntegerField(
        default=0,
    )
    delivery_otp_verified_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Delivery for order {self.order.order_number}"


class DriverOffer(BaseModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"
        EXPIRED = "expired", "Expired"
        CANCELLED = "cancelled", "Cancelled"

    assignment = models.ForeignKey(
        DeliveryAssignment,
        on_delete=models.CASCADE,
        related_name="driver_offers",
    )
    driver = models.ForeignKey(
        DriverProfile,
        on_delete=models.PROTECT,
        related_name="delivery_offers",
    )

    attempt_number = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    offered_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["attempt_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["assignment", "driver"],
                name="unique_driver_offer_per_assignment",
            ),
            models.UniqueConstraint(
                fields=["assignment", "attempt_number"],
                name="unique_driver_offer_attempt",
            ),
        ]

    def __str__(self):
        return (
            f"Offer #{self.attempt_number} "
            f"for delivery {self.assignment_id}"
        )
