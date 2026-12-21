from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.vendors.models import VendorProfile
from .models import Category, Product


class CatalogAPITests(APITestCase):

    def setUp(self):
        self.customer = User.objects.create_user(
            email="customer@example.com",
            password="TestPass123!",
        )

        self.vendor_user = User.objects.create_user(
            email="vendor@example.com",
            password="TestPass123!",
        )

        self.vendor = VendorProfile.objects.create(
            user=self.vendor_user,
            business_name="Test Fashion",
            application_status=VendorProfile.ApplicationStatus.APPROVED,
        )

        self.category = Category.objects.create(
            name="Men's Fashion",
            slug="mens-fashion",
            is_active=True,
        )

        self.product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            name="Test Shirt",
            slug="test-shirt",
            price=1200,
            discount_percentage=10,
            is_active=True,
        )

    def test_public_can_list_categories(self):
        response = self.client.get(reverse("category-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_public_can_list_products(self):
        response = self.client.get(reverse("product-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_public_can_search_products(self):
        response = self.client.get(
            reverse("product-list"),
            {"search": "Shirt"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_public_can_filter_products_by_category(self):
        response = self.client.get(
            reverse("product-list"),
            {"category": self.category.id},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_vendor_can_list_own_products(self):
        self.client.force_authenticate(user=self.vendor_user)

        response = self.client.get(
            reverse("vendor-product-list-create")
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_vendor_can_create_product(self):
        self.client.force_authenticate(user=self.vendor_user)

        response = self.client.post(
            reverse("vendor-product-list-create"),
            {
                "category": self.category.id,
                "name": "New Shirt",
                "slug": "new-shirt",
                "description": "A new shirt",
                "price": "1500.00",
                "discount_percentage": "5.00",
                "is_active": True,
            },
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Product.objects.count(), 2)

    def test_customer_cannot_create_product(self):
        self.client.force_authenticate(user=self.customer)

        response = self.client.post(
            reverse("vendor-product-list-create"),
            {
                "category": self.category.id,
                "name": "Customer Shirt",
                "slug": "customer-shirt",
                "price": "1000.00",
            },
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_unauthenticated_user_cannot_access_vendor_products(self):
        response = self.client.get(
            reverse("vendor-product-list-create")
        )

        # JWTAuthentication returns 401 when no credentials are provided.
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_vendor_cannot_access_another_vendors_product(self):
        another_user = User.objects.create_user(
            email="another@example.com",
            password="TestPass123!",
        )

        self.client.force_authenticate(user=another_user)

        response = self.client.get(
            reverse(
                "vendor-product-detail",
                kwargs={"pk": self.product.id},
            )
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
    
