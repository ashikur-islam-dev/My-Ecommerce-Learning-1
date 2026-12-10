from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.vendors.models import VendorProfile
from apps.catalog.models import Category, Product, Variant

from .models import Cart, CartItem, Wishlist, Coupon


class CartAPITestCase(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="customer@example.com",
            password="TestPassword123!",
        )

        self.vendor_user = User.objects.create_user(
            email="vendor@example.com",
            password="TestPassword123!",
            role="vendor",
        )

        self.vendor = VendorProfile.objects.create(
            user=self.vendor_user,
            business_name="Test Vendor",
            application_status="approved",
        )

        self.category = Category.objects.create(
            name="Test Category",
            slug="test-category",
        )

        self.product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            name="Test Product",
            slug="test-product",
            price=Decimal("1000.00"),
            discount_percentage=Decimal("10.00"),
        )

        self.variant = Variant.objects.create(
            product=self.product,
            size="M",
            sku="TEST-M",
            stock=10,
        )

        self.cart = Cart.objects.create(user=self.user)

        self.client.force_authenticate(user=self.user)

    def test_user_can_retrieve_cart(self):
        response = self.client.get("/api/cart/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_user_can_add_cart_item(self):
        response = self.client.post(
            "/api/cart/items/",
            {
                "product": self.product.id,
                "variant": self.variant.id,
                "quantity": 2,
            },
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(CartItem.objects.count(), 1)

    def test_duplicate_variant_increases_quantity(self):
        self.client.post(
            "/api/cart/items/",
            {
                "product": self.product.id,
                "variant": self.variant.id,
                "quantity": 2,
            },
        )

        self.client.post(
            "/api/cart/items/",
            {
                "product": self.product.id,
                "variant": self.variant.id,
                "quantity": 3,
            },
        )

        item = CartItem.objects.get(cart=self.cart)

        self.assertEqual(item.quantity, 5)

    def test_user_cannot_add_quantity_above_stock(self):
        response = self.client.post(
            "/api/cart/items/",
            {
                "product": self.product.id,
                "variant": self.variant.id,
                "quantity": 11,
            },
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_user_cannot_add_wrong_product_variant(self):
        another_product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            name="Another Product",
            slug="another-product",
            price=Decimal("500.00"),
        )

        response = self.client.post(
            "/api/cart/items/",
            {
                "product": another_product.id,
                "variant": self.variant.id,
                "quantity": 1,
            },
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_user_can_view_wishlist(self):
        Wishlist.objects.create(
            user=self.user,
            product=self.product,
        )

        response = self.client.get("/api/cart/wishlist/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_user_cannot_add_duplicate_wishlist_product(self):
        Wishlist.objects.create(
            user=self.user,
            product=self.product,
        )

        response = self.client.post(
            "/api/cart/wishlist/",
            {"product": self.product.id},
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_cart_item_is_not_visible_to_another_user(self):
        another_user = User.objects.create_user(
            email="another@example.com",
            password="TestPassword123!",
        )

        item = CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            variant=self.variant,
            quantity=1,
        )

        self.client.force_authenticate(user=another_user)

        response = self.client.get(
            f"/api/cart/items/{item.id}/"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_coupon_discount_calculation(self):
        now = timezone.now()

        Coupon.objects.create(
            code="SAVE10",
            discount_percentage=Decimal("10.00"),
            minimum_order_amount=Decimal("100.00"),
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=1),
        )

        CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            variant=self.variant,
            quantity=1,
        )

        response = self.client.post(
            "/api/cart/coupons/validate/",
            {"code": "SAVE10"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            Decimal(str(response.data["subtotal"])),
            Decimal("900.00"),
        )
        self.assertEqual(
            Decimal(str(response.data["coupon_discount"])),
            Decimal("90.00"),
        )
        self.assertEqual(
            Decimal(str(response.data["total"])),
            Decimal("810.00"),
        )
    
