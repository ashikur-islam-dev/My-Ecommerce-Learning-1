from decimal import Decimal

from django.utils import timezone

from .models import Coupon


def calculate_cart_subtotal(cart):
    subtotal = Decimal("0.00")

    for item in cart.items.select_related(
        "product",
        "variant",
    ):
        product = item.product

        discounted_price = product.price * (
            Decimal("1.00")
            - product.discount_percentage / Decimal("100.00")
        )

        subtotal += discounted_price * item.quantity

    return subtotal.quantize(Decimal("0.01"))


def calculate_coupon_discount(cart, coupon_code):
    try:
        coupon = Coupon.objects.get(
            code__iexact=coupon_code,
            is_active=True,
        )
    except Coupon.DoesNotExist:
        return Decimal("0.00")

    now = timezone.now()

    if not coupon.valid_from <= now <= coupon.valid_until:
        return Decimal("0.00")

    subtotal = calculate_cart_subtotal(cart)

    if subtotal < coupon.minimum_order_amount:
        return Decimal("0.00")

    discount = subtotal * (
        coupon.discount_percentage / Decimal("100.00")
    )

    return min(discount, subtotal).quantize(Decimal("0.01"))


def calculate_cart_total(cart, coupon_code=None):
    subtotal = calculate_cart_subtotal(cart)

    coupon_discount = Decimal("0.00")

    if coupon_code:
        coupon_discount = calculate_coupon_discount(
            cart,
            coupon_code,
        )

    total = subtotal - coupon_discount

    return {
        "subtotal": subtotal,
        "coupon_discount": coupon_discount,
        "total": total.quantize(Decimal("0.01")),
    }

