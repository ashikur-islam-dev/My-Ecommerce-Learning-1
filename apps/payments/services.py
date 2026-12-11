import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import F
from django.utils import timezone
import requests

from django.conf import settings

from rest_framework.exceptions import ValidationError
from apps.orders.models import Order
from apps.cart.models import Cart, CartItem, Coupon
from apps.catalog.models import Variant
from apps.orders.models import Order, OrderItem


from .models import (
    Payment,
    StockReservation,
    StockReservationItem,
)


RESERVATION_DURATION = timedelta(minutes=30)


@transaction.atomic
def reserve_stock(*, payment):
    """
    Reserve cart stock for a pending payment.

    Variant.stock is reduced immediately.
    """
    payment = (
        Payment.objects
        .select_for_update()
        .get(pk=payment.pk)
    )

    if payment.status != Payment.Status.PENDING:
        raise ValidationError("Only pending payments can reserve stock.")

    if hasattr(payment, "stock_reservation"):
        raise ValidationError("Stock reservation already exists.")

    try:
        cart = Cart.objects.get(user=payment.user)
    except Cart.DoesNotExist:
        raise ValidationError("Your cart is empty.")

    cart_items = list(
        CartItem.objects.filter(cart=cart).select_related(
            "product",
            "variant",
        )
    )

    if not cart_items:
        raise ValidationError("Your cart is empty.")

    variant_ids = sorted({
        item.variant_id for item in cart_items
    })

    locked_variants = {
        variant.pk: variant
        for variant in Variant.objects.select_for_update()
        .filter(pk__in=variant_ids)
        .order_by("pk")
    }

    for item in cart_items:
        variant = locked_variants.get(item.variant_id)

        if variant is None:
            raise ValidationError(
                "A selected product variant no longer exists."
            )

        if variant.product_id != item.product_id:
            raise ValidationError(
                "Invalid product variant in cart."
            )

        if not item.product.is_active:
            raise ValidationError(
                f"{item.product.name} is no longer available."
            )

        if variant.stock < item.quantity:
            raise ValidationError(
                f"Insufficient stock for {item.product.name}."
            )

    expires_at = timezone.now() + RESERVATION_DURATION

    reservation = StockReservation.objects.create(
        payment=payment,
        expires_at=expires_at,
    )

    for item in cart_items:
        updated = Variant.objects.filter(
            pk=item.variant_id,
            stock__gte=item.quantity,
        ).update(
            stock=F("stock") - item.quantity
        )

        if updated != 1:
            raise ValidationError(
                f"Insufficient stock for {item.product.name}."
            )

        StockReservationItem.objects.create(
            reservation=reservation,
            variant_id=item.variant_id,
            quantity=item.quantity,
        )

    payment.expires_at = expires_at
    payment.save(update_fields=["expires_at", "updated_at"])

    return reservation


@transaction.atomic
def release_stock_reservation(*, payment):
    """
    Release reserved stock and restore inventory.
    """
    reservation = (
        StockReservation.objects
        .select_for_update()
        .filter(payment=payment)
        .first()
    )

    if reservation is None:
        return False

    if reservation.status != StockReservation.Status.ACTIVE:
        return False

    items = list(
        reservation.items.select_for_update()
        .order_by("variant_id")
    )

    for item in items:
        Variant.objects.filter(
            pk=item.variant_id
        ).update(
            stock=F("stock") + item.quantity
        )

    reservation.status = StockReservation.Status.RELEASED
    reservation.save(update_fields=["status", "updated_at"])

    return True


@transaction.atomic
def consume_stock_reservation(*, payment):
    """
    Mark a reservation as consumed after successful payment.
    Stock is NOT deducted again.
    """
    reservation = (
        StockReservation.objects
        .select_for_update()
        .filter(payment=payment)
        .first()
    )

    if reservation is None:
        raise ValidationError("Stock reservation does not exist.")

    if reservation.status != StockReservation.Status.ACTIVE:
        raise ValidationError("Stock reservation is not active.")

    if reservation.expires_at <= timezone.now():
        raise ValidationError("Stock reservation has expired.")

    reservation.status = StockReservation.Status.CONSUMED
    reservation.save(update_fields=["status", "updated_at"])

    return reservation


@transaction.atomic
def release_expired_reservations():
    """
    Release all active reservations that have expired.
    """
    now = timezone.now()

    expired_ids = list(
        StockReservation.objects
        .filter(
            status=StockReservation.Status.ACTIVE,
            expires_at__lte=now,
        )
        .values_list("payment_id", flat=True)
    )

    released_count = 0

    for payment_id in expired_ids:
        payment = Payment.objects.get(pk=payment_id)

        if release_stock_reservation(payment=payment):
            released_count += 1

    return released_count




@transaction.atomic
def create_checkout_payment(
    *,
    user,
    delivery_method,
    delivery_address="",
    delivery_fee="0.00",
    tip_amount="0.00",
    coupon_code="",
):
    """
    Create a payment using a server-generated checkout snapshot.
    Reserve stock in the same database transaction.
    """

    # Validate delivery method.
    if delivery_method not in Order.DeliveryMethod.values:
        raise ValidationError("Invalid delivery method.")

    if (
        delivery_method == Order.DeliveryMethod.DELIVERY
        and not delivery_address.strip()
    ):
        raise ValidationError(
            "Delivery address is required for home delivery."
        )

    # Validate monetary inputs.
    try:
        delivery_fee = Decimal(str(delivery_fee))
        tip_amount = Decimal(str(tip_amount))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError("Invalid delivery fee or tip amount.")

    if (
        not delivery_fee.is_finite()
        or not tip_amount.is_finite()
        or delivery_fee < 0
        or tip_amount < 0
    ):
        raise ValidationError("Amounts cannot be negative or invalid.")

    # Lock the customer's cart.
    try:
        cart = Cart.objects.select_for_update().get(user=user)
    except Cart.DoesNotExist:
        raise ValidationError("Your cart is empty.")

    # Lock cart items.
    cart_items = list(
        CartItem.objects.select_for_update()
        .filter(cart=cart)
        .select_related("product", "variant")
        .order_by("variant_id")
    )

    if not cart_items:
        raise ValidationError("Your cart is empty.")

    subtotal = Decimal("0.00")
    items_snapshot = []

    # Generate immutable checkout item data.
    for cart_item in cart_items:
        product = cart_item.product
        variant = cart_item.variant

        if variant.product_id != product.pk:
            raise ValidationError("Invalid product variant in cart.")

        if not product.is_active:
            raise ValidationError(
                f"{product.name} is no longer available."
            )

        unit_price = (
            product.price
            * (Decimal("100.00") - product.discount_percentage)
            / Decimal("100.00")
        ).quantize(Decimal("0.01"))

        line_total = (
            unit_price * cart_item.quantity
        ).quantize(Decimal("0.01"))

        subtotal += line_total

        items_snapshot.append({
            "product_id": product.pk,
            "variant_id": variant.pk,
            "product_name": product.name,
            "variant_size": variant.size,
            "quantity": cart_item.quantity,
            "unit_price": str(unit_price),
            "discount_percentage": str(
                product.discount_percentage
            ),
            "line_total": str(line_total),
        })

    subtotal = subtotal.quantize(Decimal("0.01"))

    # Validate and calculate coupon discount.
    discount_amount = Decimal("0.00")

    if coupon_code:
        try:
            coupon = Coupon.objects.get(
                code__iexact=coupon_code,
                is_active=True,
            )
        except Coupon.DoesNotExist:
            raise ValidationError("Invalid coupon code.")

        now = timezone.now()

        if not coupon.valid_from <= now <= coupon.valid_until:
            raise ValidationError("Coupon has expired or is not active.")

        if subtotal < coupon.minimum_order_amount:
            raise ValidationError(
                "Minimum order amount not reached for this coupon."
            )

        discount_amount = (
            subtotal * coupon.discount_percentage
            / Decimal("100.00")
        ).quantize(Decimal("0.01"))

        discount_amount = min(discount_amount, subtotal)

    total_amount = (
        subtotal
        - discount_amount
        + delivery_fee
        + tip_amount
    ).quantize(Decimal("0.01"))

    if total_amount <= 0:
        raise ValidationError("Payment amount must be greater than zero.")

    # Create immutable checkout snapshot.
    checkout_data = {
        "delivery_method": delivery_method,
        "delivery_address": delivery_address,
        "coupon_code": coupon_code,
        "subtotal": str(subtotal),
        "discount_amount": str(discount_amount),
        "delivery_fee": str(delivery_fee),
        "tip_amount": str(tip_amount),
        "total_amount": str(total_amount),
        "items": items_snapshot,
    }

    payment = Payment.objects.create(
        user=user,
        transaction_id=f"RONGORA-{uuid.uuid4().hex.upper()}",
        amount=total_amount,
        currency="BDT",
        checkout_data=checkout_data,
    )

    # Reserve stock before starting gateway checkout.
    reserve_stock(payment=payment)

    return payment




def validate_sslcommerz_payment(*, payment, val_id):
    """
    Validate a payment directly with SSLCommerz.
    This function does not mark the payment as successful
    or create an order.
    """

    if not val_id or len(val_id) > 50:
        raise ValidationError("Invalid SSLCommerz validation ID.")

    if payment.status != Payment.Status.PENDING:
        raise ValidationError("Payment is not pending.")

    if payment.gateway != Payment.Gateway.SSLCOMMERZ:
        raise ValidationError("Unsupported payment gateway.")

    if not payment.expires_at or payment.expires_at <= timezone.now():
        raise ValidationError("Payment reservation has expired.")

    if settings.SSLCOMMERZ_IS_SANDBOX:
        validation_url = (
            "https://sandbox.sslcommerz.com/"
            "validator/api/validationserverAPI.php"
        )
    else:
        validation_url = (
            "https://securepay.sslcommerz.com/"
            "validator/api/validationserverAPI.php"
        )

    try:
        response = requests.get(
            validation_url,
            params={
                "val_id": val_id,
                "store_id": settings.SSLCOMMERZ_STORE_ID,
                "store_passwd": settings.SSLCOMMERZ_STORE_PASSWORD,
                "format": "json",
            },
            timeout=settings.SSLCOMMERZ_TIMEOUT,
        )

        response.raise_for_status()
        data = response.json()

    except (requests.RequestException, ValueError):
        raise ValidationError(
            "Could not validate payment with SSLCommerz."
        )

    if not isinstance(data, dict):
        raise ValidationError("Invalid SSLCommerz response.")

    if data.get("status") not in ("VALID", "VALIDATED"):
        raise ValidationError("SSLCommerz payment is not valid.")

    if data.get("tran_id") != payment.transaction_id:
        raise ValidationError("Transaction ID mismatch.")

    if data.get("val_id") != val_id:
        raise ValidationError("Validation ID mismatch.")

    try:
        gateway_amount = Decimal(str(data["amount"])).quantize(
            Decimal("0.01")
        )
    except (KeyError, InvalidOperation, TypeError, ValueError):
        raise ValidationError("Invalid payment amount from gateway.")

    try:
        expected_amount = Decimal(str(payment.amount)).quantize(
            Decimal("0.01")
        )
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError("Invalid expected payment amount.")

    if (
        not gateway_amount.is_finite()
        or not expected_amount.is_finite()
        or gateway_amount != expected_amount
    ):
        raise ValidationError("Payment amount mismatch.")

    if data.get("currency") != payment.currency:
        raise ValidationError("Payment currency mismatch.")

    return data






def process_successful_payment(*, payment_id, val_id):
    """
    Verify SSLCommerz payment and create an order exactly once.

    Gateway validation happens outside the database transaction.
    Payment, reservation and order processing happen atomically.
    """

    # Fetch payment before contacting the gateway.
    try:
        payment = Payment.objects.get(pk=payment_id)
    except Payment.DoesNotExist:
        raise ValidationError("Payment does not exist.")

    # Idempotency: return the existing order for repeated callbacks.
    if payment.status == Payment.Status.SUCCESS:
        if payment.order_id:
            return payment.order
        raise ValidationError(
            "Successful payment has no linked order. Manual reconciliation required."
        )

    # Verify directly with SSLCommerz outside the DB transaction.
    gateway_data = validate_sslcommerz_payment(
        payment=payment,
        val_id=val_id,
    )

    with transaction.atomic():
        # Lock payment to prevent concurrent order creation.
        payment = (
            Payment.objects
            .select_for_update()
            .get(pk=payment_id)
        )

        # Another callback may have completed while we contacted gateway.
        if payment.status == Payment.Status.SUCCESS:
            if payment.order_id:
                return payment.order

            raise ValidationError(
                "Successful payment has no linked order. Manual reconciliation required."
            )

        if payment.status != Payment.Status.PENDING:
            raise ValidationError("Payment is not pending.")

        # Recheck the verified gateway response against locked payment.
        if gateway_data.get("tran_id") != payment.transaction_id:
            raise ValidationError("Transaction ID mismatch.")

        if gateway_data.get("val_id") != val_id:
            raise ValidationError("Validation ID mismatch.")

        try:
            gateway_amount = Decimal(
                str(gateway_data["amount"])
            ).quantize(Decimal("0.01"))

            expected_amount = Decimal(
                str(payment.amount)
            ).quantize(Decimal("0.01"))
        except (KeyError, InvalidOperation, TypeError, ValueError):
            raise ValidationError("Invalid payment amount.")

        if (
            not gateway_amount.is_finite()
            or gateway_amount != expected_amount
            or gateway_data.get("currency") != payment.currency
        ):
            raise ValidationError("Payment details do not match.")

        # Lock stock reservation.
        try:
            reservation = (
                StockReservation.objects
                .select_for_update()
                .get(payment=payment)
            )
        except StockReservation.DoesNotExist:
            raise ValidationError("Stock reservation does not exist.")

        if reservation.status != StockReservation.Status.ACTIVE:
            raise ValidationError("Stock reservation is not active.")

        now = timezone.now()

        if (
            reservation.expires_at <= now
            or payment.expires_at is None
            or payment.expires_at <= now
        ):
            raise ValidationError("Stock reservation has expired.")

        # Validate immutable checkout snapshot.
        checkout_data = payment.checkout_data

        try:
            items_snapshot = checkout_data["items"]

            subtotal = Decimal(str(checkout_data["subtotal"]))
            discount_amount = Decimal(
                str(checkout_data["discount_amount"])
            )
            delivery_fee = Decimal(str(checkout_data["delivery_fee"]))
            tip_amount = Decimal(str(checkout_data["tip_amount"]))
            total_amount = Decimal(str(checkout_data["total_amount"]))

            delivery_method = checkout_data["delivery_method"]
            delivery_address = checkout_data["delivery_address"]
            coupon_code = checkout_data.get("coupon_code", "")

        except (KeyError, InvalidOperation, TypeError, ValueError):
            raise ValidationError("Invalid checkout snapshot.")

        if (
            not isinstance(items_snapshot, list)
            or not items_snapshot
            or delivery_method not in Order.DeliveryMethod.values
        ):
            raise ValidationError("Invalid checkout snapshot.")

        if (
            not all(value.is_finite() for value in [
                subtotal,
                discount_amount,
                delivery_fee,
                tip_amount,
                total_amount,
            ])
            or subtotal < 0
            or discount_amount < 0
            or delivery_fee < 0
            or tip_amount < 0
            or total_amount <= 0
            or total_amount != expected_amount
        ):
            raise ValidationError("Invalid checkout amounts.")

        if (
            delivery_method == Order.DeliveryMethod.DELIVERY
            and not delivery_address.strip()
        ):
            raise ValidationError("Delivery address is missing.")

        # Validate snapshot items and compare them with reserved stock.
        snapshot_quantities = {}

        for item in items_snapshot:
            try:
                product_id = int(item["product_id"])
                variant_id = int(item["variant_id"])
                quantity = int(item["quantity"])

                unit_price = Decimal(str(item["unit_price"]))
                discount_percentage = Decimal(
                    str(item["discount_percentage"])
                )
                line_total = Decimal(str(item["line_total"]))

                product_name = item["product_name"]
                variant_size = item["variant_size"]

            except (KeyError, TypeError, ValueError, InvalidOperation):
                raise ValidationError("Invalid checkout item snapshot.")

            if (
                quantity <= 0
                or not all(value.is_finite() for value in [
                    unit_price,
                    discount_percentage,
                    line_total,
                ])
                or unit_price < 0
                or discount_percentage < 0
                or discount_percentage > 100
                or line_total != (
                    unit_price * quantity
                ).quantize(Decimal("0.01"))
            ):
                raise ValidationError("Invalid checkout item values.")

            if variant_id in snapshot_quantities:
                raise ValidationError("Duplicate variant in checkout snapshot.")

            snapshot_quantities[variant_id] = {
                "product_id": product_id,
                "quantity": quantity,
            }

        reservation_items = list(
            reservation.items.select_for_update()
            .order_by("variant_id")
        )

        reserved_quantities = {
            item.variant_id: item.quantity
            for item in reservation_items
        }

        if reserved_quantities != {
            variant_id: item["quantity"]
            for variant_id, item in snapshot_quantities.items()
        }:
            raise ValidationError(
                "Stock reservation does not match checkout snapshot."
            )

        # Lock variants and verify their product relationships.
        variant_ids = sorted(snapshot_quantities.keys())

        variants = {
            variant.pk: variant
            for variant in Variant.objects.select_for_update()
            .filter(pk__in=variant_ids)
            .order_by("pk")
        }

        if set(variants.keys()) != set(variant_ids):
            raise ValidationError("A reserved product variant no longer exists.")

        products = {}

        for variant_id, snapshot_item in snapshot_quantities.items():
            variant = variants[variant_id]

            if variant.product_id != snapshot_item["product_id"]:
                raise ValidationError("Product and variant do not match.")

            products[variant.product_id] = variant.product

        # Create order from the checkout snapshot, not current cart prices.
        order = Order.objects.create(
            user=payment.user,
            delivery_method=delivery_method,
            delivery_address=delivery_address,
            coupon_code=coupon_code,
            subtotal=subtotal,
            discount_amount=discount_amount,
            delivery_fee=delivery_fee,
            tip_amount=tip_amount,
            total_amount=total_amount,
        )

        for item in items_snapshot:
            product_id = int(item["product_id"])
            variant_id = int(item["variant_id"])

            OrderItem.objects.create(
                order=order,
                product=products[product_id],
                variant=variants[variant_id],
                product_name=item["product_name"],
                variant_size=item["variant_size"],
                quantity=int(item["quantity"]),
                unit_price=Decimal(str(item["unit_price"])),
                discount_percentage=Decimal(
                    str(item["discount_percentage"])
                ),
                line_total=Decimal(str(item["line_total"])),
            )

        # Consume reservation. Do not deduct stock again.
        reservation.status = StockReservation.Status.CONSUMED
        reservation.save(update_fields=["status", "updated_at"])

        # Remove only cart items that are unchanged since checkout.
        cart = (
            Cart.objects
            .select_for_update()
            .filter(user=payment.user)
            .first()
        )

        if cart:
            current_items = list(
                CartItem.objects.select_for_update()
                .filter(cart=cart)
            )

            for cart_item in current_items:
                snapshot_item = snapshot_quantities.get(
                    cart_item.variant_id
                )

                if (
                    snapshot_item
                    and cart_item.product_id == snapshot_item["product_id"]
                    and cart_item.quantity == snapshot_item["quantity"]
                ):
                    cart_item.delete()

        # Store successful payment and link the order.
        payment.status = Payment.Status.SUCCESS
        payment.order = order
        payment.gateway_validation_id = val_id
        payment.gateway_transaction_id = (
            gateway_data.get("bank_tran_id") or None
        )
        payment.validated_at = now

        payment.save(
            update_fields=[
                "status",
                "order",
                "gateway_validation_id",
                "gateway_transaction_id",
                "validated_at",
                "updated_at",
            ]
        )

        return order
