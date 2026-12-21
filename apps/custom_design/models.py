from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import BaseModel
from apps.delivery.storage import PrivateDocumentStorage
from apps.orders.models import Order
from apps.payments.models import Payment
from apps.vendors.models import VendorProfile

from .validators import validate_design_image


private_storage = PrivateDocumentStorage()


class Measurement(BaseModel):
    class Unit(models.TextChoices):
        CM = "cm", "Centimeter"
        INCH = "inch", "Inch"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="measurements",
    )
    name = models.CharField(max_length=100, default="My Measurement")
    unit = models.CharField(
        max_length=10,
        choices=Unit.choices,
        default=Unit.CM,
    )

    chest = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    waist = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    hip = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    shoulder = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    sleeve_length = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    shirt_length = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    inseam = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    neck = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} - {self.user_id}"


class CustomRequest(BaseModel):
    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        QUOTED = "quoted", "Quoted"
        QUOTE_ACCEPTED = "quote_accepted", "Quote Accepted"
        PAYMENT_PENDING = "payment_pending", "Payment Pending"
        PAID = "paid", "Paid"
        IN_PROGRESS = "in_progress", "In Progress"
        READY_FOR_DELIVERY = "ready_for_delivery", "Ready for Delivery"
        READY_FOR_PICKUP = "ready_for_pickup", "Ready for Pickup"
        COMPLETED = "completed", "Completed"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    class DeliveryMethod(models.TextChoices):
        DELIVERY = "delivery", "Delivery"
        PICKUP = "pickup", "Pickup"

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="custom_design_requests",
    )
    vendor = models.ForeignKey(
        VendorProfile,
        on_delete=models.PROTECT,
        related_name="custom_design_requests",
    )
    measurement = models.ForeignKey(
        Measurement,
        on_delete=models.PROTECT,
        related_name="custom_requests",
    )
    reference_image = models.ImageField(
        storage=private_storage,
        upload_to="custom-design/references/",
        validators=[validate_design_image],
    )
    description = models.TextField()

    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.SUBMITTED,
    )

    quote_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("10.00"))],
    )
    estimated_completion_days = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
    )
    vendor_note = models.TextField(blank=True)
    rejection_reason = models.TextField(blank=True)

    delivery_method = models.CharField(
        max_length=20,
        choices=DeliveryMethod.choices,
        blank=True,
    )
    delivery_address = models.TextField(blank=True)

    payment = models.OneToOneField(
        Payment,
        on_delete=models.PROTECT,
        related_name="custom_design_request",
        null=True,
        blank=True,
    )
    order = models.OneToOneField(
        Order,
        on_delete=models.PROTECT,
        related_name="custom_design_request",
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Custom Request #{self.pk} - {self.status}"
