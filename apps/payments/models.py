import uuid
from urllib.parse import urlparse
from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.orders.models import Order, ReturnRequest


class Payment(BaseModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"
        REVIEW_REQUIRED = "review_required", "Review Required"

    class Gateway(models.TextChoices):
        SSLCOMMERZ = "sslcommerz", "SSLCommerz"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    order = models.OneToOneField(
        Order,
        on_delete=models.PROTECT,
        related_name="payment",
        null=True,
        blank=True,
    )
    gateway = models.CharField(
        max_length=20,
        choices=Gateway.choices,
        default=Gateway.SSLCOMMERZ,
    )
    idempotency_key = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
    )
    transaction_id = models.CharField(
        max_length=100,
        unique=True,
    )
    gateway_transaction_id = models.CharField(
        max_length=100,
        unique=True,
        null=True,
        blank=True,
    )

    gateway_validation_id = models.CharField(
        max_length=100,
        unique=True,
        null=True,
        blank=True,
    )
    
    gateway_session_key = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )

    gateway_page_url = models.URLField(
        max_length=500,
        blank=True,
        default="",
    )

    session_created_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )
    currency = models.CharField(
        max_length=3,
        default="BDT",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    
    validated_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    risk_level = models.CharField(
    max_length=10,
    blank=True,
    default="",
    )

    risk_reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    
    review_reason = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )
    
    checkout_data = models.JSONField(default=dict)

    expires_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    def __str__(self):
        return f"{self.transaction_id} - {self.status}"


class Refund(BaseModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    payment = models.ForeignKey(
        Payment,
        on_delete=models.PROTECT,
        related_name="refunds",
    )
    return_request = models.ForeignKey(
        ReturnRequest,
        on_delete=models.PROTECT,
        related_name="refunds",
        null=True,
        blank=True,
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )
    reason = models.TextField()
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reviewed_refunds",
        null=True,
        blank=True,
    )
    reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    gateway_refund_id = models.CharField(
        max_length=100,
        blank=True,
    )

    def __str__(self):
        return f"Refund #{self.pk} - {self.status}"


class StockReservation(BaseModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        RELEASED = "released", "Released"
        CONSUMED = "consumed", "Consumed"

    payment = models.OneToOneField(
        Payment,
        on_delete=models.PROTECT,
        related_name="stock_reservation",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    expires_at = models.DateTimeField()

    def __str__(self):
        return f"Reservation #{self.pk} - {self.status}"

class Status(models.TextChoices):
    PENDING = "pending", "Pending"
    SUCCESS = "success", "Success"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"
    REVIEW_REQUIRED = "review_required", "Review Required"

class StockReservationItem(BaseModel):
    reservation = models.ForeignKey(
        StockReservation,
        on_delete=models.CASCADE,
        related_name="items",
    )
    variant = models.ForeignKey(
        "catalog.Variant",
        on_delete=models.PROTECT,
        related_name="stock_reservations",
    )
    quantity = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["reservation", "variant"],
                name="unique_reservation_variant",
            ),
        ]

    def __str__(self):
        return f"{self.variant} x {self.quantity}"



def create_sslcommerz_session(*, payment, payload):
    """
    Create an SSLCommerz session exactly once per Payment.

    Definite gateway rejection:
        - Mark payment as FAILED.
        - Release stock reservation.

    Ambiguous gateway response:
        - Keep payment PENDING.
        - Preserve stock reservation for reconciliation.

    Successful response:
        - Save gateway session details.
        - Reuse the existing session on repeated calls.
    """

    with transaction.atomic():
        locked_payment = (
            Payment.objects
            .select_for_update()
            .get(pk=payment.pk)
        )

        if locked_payment.status != Payment.Status.PENDING:
            raise ValidationError("Payment is not pending.")

        # Reuse an existing session instead of creating another one.
        if locked_payment.gateway_page_url:
            return {
                "status": "SUCCESS",
                "GatewayPageURL": locked_payment.gateway_page_url,
                "sessionkey": locked_payment.gateway_session_key,
                "reused": True,
            }

        # Reservation must still be valid.
        if (
            not locked_payment.expires_at
            or locked_payment.expires_at <= timezone.now()
        ):
            raise ValidationError(
                "Payment reservation has expired."
            )

        if locked_payment.gateway != Payment.Gateway.SSLCOMMERZ:
            raise ValidationError(
                "Unsupported payment gateway."
            )

        # Select sandbox or production gateway.
        if settings.SSLCOMMERZ_IS_SANDBOX:
            gateway_url = (
                "https://sandbox.sslcommerz.com/"
                "gwprocess/v4/api.php"
            )
        else:
            gateway_url = (
                "https://securepay.sslcommerz.com/"
                "gwprocess/v4/api.php"
            )

        # Create the gateway session.
        try:
            response = requests.post(
                gateway_url,
                data=payload,
                timeout=settings.SSLCOMMERZ_TIMEOUT,
            )
            response.raise_for_status()
            gateway_data = response.json()

        except (requests.RequestException, ValueError):
            return {
                "status": "UNKNOWN",
                "detail": (
                    "Gateway response could not be confirmed. "
                    "Manual reconciliation is required."
                ),
            }

        if not isinstance(gateway_data, dict):
            return {
                "status": "UNKNOWN",
                "detail": (
                    "Invalid gateway response. "
                    "Manual reconciliation is required."
                ),
            }

        gateway_status = str(
            gateway_data.get("status", "")
        ).upper()

        # Handle definite gateway rejection.
        if gateway_status in {"FAILED", "FAIL", "CANCELLED"}:
            locked_payment.status = Payment.Status.FAILED

            locked_payment.save(
                update_fields=[
                    "status",
                    "updated_at",
                ]
            )

            release_stock_reservation(
                payment=locked_payment
            )

            return {
                "status": "FAILED",
                "detail": (
                    "SSLCommerz rejected the payment session."
                ),
            }

        # Any unexpected status requires reconciliation.
        if gateway_status != "SUCCESS":
            return {
                "status": "UNKNOWN",
                "detail": (
                    "Gateway session status is uncertain. "
                    "Manual reconciliation is required."
                ),
            }

        gateway_page_url = gateway_data.get(
            "GatewayPageURL"
        )
        session_key = gateway_data.get(
            "sessionkey",
            "",
        )

        if not gateway_page_url:
            return {
                "status": "UNKNOWN",
                "detail": (
                    "Gateway session URL is missing. "
                    "Manual reconciliation is required."
                ),
            }

        # Validate the gateway redirect URL.
        parsed_url = urlparse(gateway_page_url)

        allowed_hosts = {
            "sandbox.sslcommerz.com",
            "securepay.sslcommerz.com",
        }

        if (
            parsed_url.scheme != "https"
            or parsed_url.hostname not in allowed_hosts
            or parsed_url.username is not None
            or parsed_url.password is not None
            or parsed_url.port not in (None, 443)
            or len(gateway_page_url) > 500
            or not isinstance(session_key, str)
            or len(session_key) > 100
        ):
            return {
                "status": "UNKNOWN",
                "detail": (
                    "Gateway returned an invalid session response. "
                    "Manual reconciliation is required."
                ),
            }

        # Persist the successfully created gateway session.
        locked_payment.gateway_page_url = gateway_page_url
        locked_payment.gateway_session_key = session_key
        locked_payment.session_created_at = timezone.now()

        locked_payment.save(
            update_fields=[
                "gateway_page_url",
                "gateway_session_key",
                "session_created_at",
                "updated_at",
            ]
        )

        return {
            "status": "SUCCESS",
            "GatewayPageURL": gateway_page_url,
            "sessionkey": session_key,
            "reused": False,
        }
