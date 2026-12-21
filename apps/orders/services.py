from decimal import Decimal

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from rest_framework.exceptions import ValidationError

from apps.cart.models import Cart, CartItem
from apps.catalog.models import Variant

from .models import Order, OrderItem


@transaction.atomic
def create_order(
    *,
    user,
    delivery_method,
    delivery_address="",
    delivery_fee=Decimal("0.00"),
    tip_amount=Decimal("0.00"),
    coupon_code="",
    discount_amount=Decimal("0.00"),
    payment_verified=False,
):
    if not payment_verified:
        raise ValidationError(
            "Payment must be verified before creating an order."
        )

    if delivery_method == Order.DeliveryMethod.DELIVERY and not delivery_address:
        raise ValidationError(
            "Delivery address is required for home delivery."
        )

    if delivery_method not in Order.DeliveryMethod.values:
        raise ValidationError("Invalid delivery method.")

    if delivery_fee < 0 or tip_amount < 0 or discount_amount < 0:
        raise ValidationError("Amounts cannot be negative.")

    try:
        cart = Cart.objects.get(user=user)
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

    locked_variants = {
        variant.pk: variant
        for variant in Variant.objects.select_for_update().filter(
            pk__in=[item.variant_id for item in cart_items]
        )
    }

    subtotal = Decimal("0.00")
    order_items_data = []

    for cart_item in cart_items:
        variant = locked_variants.get(cart_item.variant_id)

        if variant is None:
            raise ValidationError("A selected product variant no longer exists.")

        product = cart_item.product

        if variant.product_id != product.pk or not product.is_active:
            raise ValidationError(
                f"{product.name} is no longer available."
            )

        if variant.stock < cart_item.quantity:
            raise ValidationError(
                f"Insufficient stock for {product.name}."
            )

        original_price = product.price
        discount_percentage = product.discount_percentage

        unit_price = (
            original_price
            * (Decimal("100") - discount_percentage)
            / Decimal("100")
        ).quantize(Decimal("0.01"))

        line_total = unit_price * cart_item.quantity
        subtotal += line_total

        order_items_data.append({
            "product": product,
            "variant": variant,
            "product_name": product.name,
            "variant_size": variant.size,
            "quantity": cart_item.quantity,
            "unit_price": unit_price,
            "discount_percentage": discount_percentage,
            "line_total": line_total,
        })

    if discount_amount > subtotal:
        raise ValidationError(
            "Discount cannot exceed the order subtotal."
        )

    total_amount = (
        subtotal
        - discount_amount
        + delivery_fee
        + tip_amount
    )

    order = Order.objects.create(
        user=user,
        delivery_method=delivery_method,
        delivery_address=delivery_address,
        coupon_code=coupon_code,
        subtotal=subtotal,
        discount_amount=discount_amount,
        delivery_fee=delivery_fee,
        tip_amount=tip_amount,
        total_amount=total_amount,
    )

    for item_data in order_items_data:
        variant = item_data["variant"]

        updated = Variant.objects.filter(
            pk=variant.pk,
            stock__gte=item_data["quantity"],
        ).update(
            stock=F("stock") - item_data["quantity"]
        )

        if updated != 1:
            raise ValidationError(
                f"Insufficient stock for {item_data['product_name']}."
            )

        OrderItem.objects.create(
            order=order,
            **item_data,
        )

    CartItem.objects.filter(cart=cart).delete()

    return order


@transaction.atomic
def update_order_item_status(*, order_item, new_status):
    # Lock the parent order first. This serializes status transitions
    # across all items belonging to the same order.
    locked_order = Order.objects.select_for_update().get(
        pk=order_item.order_id
    )

    # Then lock the specific order item.
    order_item = OrderItem.objects.select_for_update().get(
        pk=order_item.pk,
        order_id=order_item.order_id,
    )

    # Delivery orders can only be completed through the verified
    # driver delivery flow, never through the vendor status endpoint.
    if (
        new_status == OrderItem.Status.DELIVERED
        and locked_order.delivery_method == Order.DeliveryMethod.DELIVERY
    ):
        raise ValidationError(
            "Delivery orders can only be marked delivered after "
            "driver delivery OTP verification."
        )

    # Allowed status transitions.
    allowed_transitions = {
        OrderItem.Status.PENDING: [
            OrderItem.Status.CONFIRMED,
            OrderItem.Status.CANCELLED,
        ],
        OrderItem.Status.CONFIRMED: [
            OrderItem.Status.PROCESSING,
            OrderItem.Status.CANCELLED,
        ],
        OrderItem.Status.PROCESSING: [
            OrderItem.Status.SHIPPED,
        ],
        OrderItem.Status.SHIPPED: [
            OrderItem.Status.DELIVERED,
        ],
    }

    # Validate the new status.
    if new_status not in OrderItem.Status.values:
        raise ValidationError("Invalid order item status.")

    # Validate status transition.
    if new_status not in allowed_transitions.get(order_item.status, []):
        raise ValidationError(
            f"Cannot change status from {order_item.status} to {new_status}."
        )

    # Restore product stock when an order item is cancelled.
    if new_status == OrderItem.Status.CANCELLED:
        Variant.objects.filter(
            pk=order_item.variant_id
        ).update(
            stock=F("stock") + order_item.quantity
        )

    # Update order item status.
    order_item.status = new_status

    if new_status == OrderItem.Status.DELIVERED:
        order_item.delivered_at = timezone.now()

    order_item.save(
        update_fields=[
            "status",
            "delivered_at",
            "updated_at",
        ]
    )

    # Recalculate the overall order status.
    order = order_item.order

    item_statuses = list(
        order.items.values_list("status", flat=True)
    )

    if all(
        status == OrderItem.Status.CANCELLED
        for status in item_statuses
    ):
        order.status = Order.Status.CANCELLED

    elif all(
        status == OrderItem.Status.DELIVERED
        for status in item_statuses
    ):
        order.status = Order.Status.DELIVERED

    elif OrderItem.Status.SHIPPED in item_statuses:
        order.status = Order.Status.SHIPPED

    elif OrderItem.Status.PROCESSING in item_statuses:
        order.status = Order.Status.PROCESSING

    elif OrderItem.Status.CONFIRMED in item_statuses:
        order.status = Order.Status.CONFIRMED

    else:
        order.status = Order.Status.PENDING

    order.save(
        update_fields=[
            "status",
            "updated_at",
        ]
    )

    # Create delivery assignment only after every item is shipped.
    if (
        order.delivery_method == Order.DeliveryMethod.DELIVERY
        and order.items.exists()
        and not order.items.exclude(
            status=OrderItem.Status.SHIPPED
        ).exists()
    ):
        from apps.delivery.services import (
            create_delivery_assignment_for_order,
        )

        create_delivery_assignment_for_order(order=order)

    return order_item