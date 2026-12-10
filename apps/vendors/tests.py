from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase, APIClient

from .models import VendorProfile, Showroom


User = get_user_model()


class VendorAPITests(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="vendor@example.com",
            password="TestPassword123",
        )

        self.client.force_authenticate(user=self.user)

        self.vendor = VendorProfile.objects.create(
            user=self.user,
            business_name="Test Business",
        )

        self.showroom_data = {
            "name": "Main Showroom",
            "address": "Dhaka, Bangladesh",
            "opening_time": "09:00:00",
            "closing_time": "18:00:00",
        }

    def test_vendor_application_create(self):
        user = User.objects.create_user(
            email="newvendor@example.com",
            password="TestPassword123",
        )

        self.client.force_authenticate(user=user)

        response = self.client.post(
            "/api/vendors/apply/",
            {"business_name": "New Business"},
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            VendorProfile.objects.filter(user=user).exists()
        )

    def test_duplicate_vendor_application_rejected(self):
        response = self.client.post(
            "/api/vendors/apply/",
            {"business_name": "Another Business"},
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_vendor_can_view_own_profile(self):
        response = self.client.get("/api/vendors/me/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["business_name"],
            "Test Business",
        )

    def test_vendor_profile_not_found(self):
        user = User.objects.create_user(
            email="novendor@example.com",
            password="TestPassword123",
        )

        self.client.force_authenticate(user=user)

        response = self.client.get("/api/vendors/me/")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_vendor_can_create_showroom(self):
        response = self.client.post(
            "/api/vendors/showrooms/",
            self.showroom_data,
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            Showroom.objects.filter(vendor=self.vendor).exists()
        )

    def test_vendor_can_list_own_showrooms(self):
        Showroom.objects.create(
            vendor=self.vendor,
            **self.showroom_data,
        )

        response = self.client.get("/api/vendors/showrooms/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_vendor_cannot_create_showroom_without_profile(self):
        user = User.objects.create_user(
            email="novendor2@example.com",
            password="TestPassword123",
        )

        self.client.force_authenticate(user=user)

        response = self.client.post(
            "/api/vendors/showrooms/",
            self.showroom_data,
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_vendor_can_update_own_showroom(self):
        showroom = Showroom.objects.create(
            vendor=self.vendor,
            **self.showroom_data,
        )

        response = self.client.patch(
            f"/api/vendors/showrooms/{showroom.id}/",
            {"name": "Updated Showroom"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        showroom.refresh_from_db()
        self.assertEqual(showroom.name, "Updated Showroom")

    def test_vendor_can_delete_own_showroom(self):
        showroom = Showroom.objects.create(
            vendor=self.vendor,
            **self.showroom_data,
        )

        response = self.client.delete(
            f"/api/vendors/showrooms/{showroom.id}/"
        )

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(
            Showroom.objects.filter(id=showroom.id).exists()
        )

    def test_vendor_cannot_access_another_vendor_showroom(self):
        another_user = User.objects.create_user(
            email="another@example.com",
            password="TestPassword123",
        )

        another_vendor = VendorProfile.objects.create(
            user=another_user,
            business_name="Another Business",
        )

        showroom = Showroom.objects.create(
            vendor=another_vendor,
            **self.showroom_data,
        )

        response = self.client.get(
            f"/api/vendors/showrooms/{showroom.id}/"
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_unauthenticated_vendor_application_denied(self):
        client = APIClient()

        response = client.post(
            "/api/vendors/apply/",
            {"business_name": "Unauthorized Business"},
        )

        self.assertIn(
            response.status_code,
            [
                status.HTTP_401_UNAUTHORIZED,
                status.HTTP_403_FORBIDDEN,
            ],
        )
    
