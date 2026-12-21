
from django.test import TestCase
from rest_framework.test import APIClient
from django.contrib.auth import get_user_model

from .models import Address


User = get_user_model()


class AccountsAPITestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="user@example.com",
            password="TestPassword123",
        )

        self.other_user = User.objects.create_user(
            email="other@example.com",
            password="TestPassword123",
        )

        self.client = APIClient()

    def authenticate(self):
        self.client.force_authenticate(user=self.user)

    def test_unauthenticated_user_cannot_access_profile(self):
        response = self.client.get("/api/accounts/me/")

        self.assertEqual(response.status_code, 401)

    def test_authenticated_user_can_view_profile(self):
        self.authenticate()

        response = self.client.get("/api/accounts/me/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["email"], self.user.email)

    def test_authenticated_user_can_create_address(self):
        self.authenticate()

        data = {
            "full_name": "Test User",
            "phone_number": "01700000000",
            "address_line": "House 10, Road 5",
            "city": "Dhaka",
            "state": "Dhaka",
            "postal_code": "1216",
        }

        response = self.client.post(
            "/api/accounts/addresses/",
            data,
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(Address.objects.count(), 1)
        self.assertEqual(Address.objects.first().user, self.user)

    def test_user_can_list_own_addresses(self):
        Address.objects.create(
            user=self.user,
            full_name="My Address",
            phone_number="01700000000",
            address_line="My Road",
            city="Dhaka",
        )

        self.authenticate()

        response = self.client.get("/api/accounts/addresses/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)

    def test_user_cannot_access_other_users_address(self):
        address = Address.objects.create(
            user=self.other_user,
            full_name="Other User",
            phone_number="01800000000",
            address_line="Other Road",
            city="Dhaka",
        )

        self.authenticate()

        response = self.client.get(
            f"/api/accounts/addresses/{address.id}/"
        )

        self.assertEqual(response.status_code, 404)

    def test_user_can_update_own_address(self):
        address = Address.objects.create(
            user=self.user,
            full_name="My Address",
            phone_number="01700000000",
            address_line="My Road",
            city="Dhaka",
        )

        self.authenticate()

        response = self.client.patch(
            f"/api/accounts/addresses/{address.id}/",
            {"city": "Gazipur"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        address.refresh_from_db()
        self.assertEqual(address.city, "Gazipur")

    def test_user_can_delete_own_address(self):
        address = Address.objects.create(
            user=self.user,
            full_name="My Address",
            phone_number="01700000000",
            address_line="My Road",
            city="Dhaka",
        )

        self.authenticate()

        response = self.client.delete(
            f"/api/accounts/addresses/{address.id}/"
        )

        self.assertEqual(response.status_code, 204)
        self.assertFalse(Address.objects.filter(id=address.id).exists())


from rest_framework.test import APITestCase


class JWTAuthenticationAPITests(APITestCase):
    def setUp(self):
        self.password = "StrongTestPassword123!"
        self.user = User.objects.create_user(
            email="jwt-user@example.com",
            password=self.password,
        )

    def test_user_can_obtain_access_and_refresh_tokens(self):
        response = self.client.post(
            "/api/accounts/auth/login/",
            {
                "email": self.user.email,
                "password": self.password,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_invalid_credentials_are_rejected(self):
        response = self.client.post(
            "/api/accounts/auth/login/",
            {
                "email": self.user.email,
                "password": "WrongPassword123!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 401)

    def test_access_token_can_access_protected_profile(self):
        login_response = self.client.post(
            "/api/accounts/auth/login/",
            {
                "email": self.user.email,
                "password": self.password,
            },
            format="json",
        )

        access = login_response.data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        response = self.client.get("/api/accounts/me/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["email"], self.user.email)

    def test_refresh_token_can_generate_new_access_token(self):
        login_response = self.client.post(
            "/api/accounts/auth/login/",
            {
                "email": self.user.email,
                "password": self.password,
            },
            format="json",
        )

        refresh = login_response.data["refresh"]

        response = self.client.post(
            "/api/accounts/auth/refresh/",
            {"refresh": refresh},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)

    def test_refresh_token_cannot_be_used_as_access_token(self):
        login_response = self.client.post(
            "/api/accounts/auth/login/",
            {
                "email": self.user.email,
                "password": self.password,
            },
            format="json",
        )

        refresh = login_response.data["refresh"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh}")

        response = self.client.get("/api/accounts/me/")

        self.assertEqual(response.status_code, 401)
