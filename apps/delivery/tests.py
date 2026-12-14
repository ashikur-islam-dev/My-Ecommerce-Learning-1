from io import BytesIO
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from .models import DriverProfile
from .services import (
    submit_driver_application,
    review_driver_application,
    review_driver_kyc,
    set_driver_availability,
)


class DriverServiceTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            email="customer@example.com",
            password="TestPass123!",
            role=User.Role.CUSTOMER,
        )

        self.admin = User.objects.create_user(
            email="admin@example.com",
            password="TestPass123!",
            role=User.Role.ADMIN,
            is_staff=True,
        )

    def make_valid_image(self, filename):
        image = Image.new("RGB", (10, 10), color="white")
        buffer = BytesIO()
        image.save(buffer, format="JPEG")
        return SimpleUploadedFile(
            filename,
            buffer.getvalue(),
            content_type="image/jpeg",
        )

    def get_application_data(self):
        return {
            "profile_photo": self.make_valid_image("photo.jpg"),
            "nid_front": self.make_valid_image("nid-front.jpg"),
            "nid_back": self.make_valid_image("nid-back.jpg"),
            "driving_license": self.make_valid_image("license.jpg"),
            "vehicle_document": self.make_valid_image("vehicle.jpg"),
            "vehicle_type": "Motorcycle",
            "vehicle_registration_number": "DHAKA-METRO-12345",
        }

    def create_application(self):
        return submit_driver_application(
            user=self.customer,
            **self.get_application_data(),
        )

    def test_customer_can_submit_driver_application(self):
        profile = self.create_application()

        self.assertEqual(
            profile.application_status,
            DriverProfile.ApplicationStatus.PENDING,
        )
        self.assertEqual(profile.kyc_status, DriverProfile.KYCStatus.PENDING)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.role, User.Role.CUSTOMER)

    def test_duplicate_application_is_rejected(self):
        self.create_application()

        with self.assertRaises(ValidationError):
            self.create_application()

    def test_missing_documents_are_rejected(self):
        with self.assertRaises(ValidationError):
            submit_driver_application(
                user=self.customer,
                vehicle_type="Motorcycle",
            )

    def test_unexpected_application_fields_are_rejected(self):
        data = self.get_application_data()
        data["is_online"] = True

        with self.assertRaises(ValidationError):
            submit_driver_application(
                user=self.customer,
                **data,
            )

    def test_staff_account_cannot_apply(self):
        with self.assertRaises(ValidationError):
            submit_driver_application(
                user=self.admin,
                **self.get_application_data(),
            )

    def test_vendor_account_cannot_apply(self):
        vendor = User.objects.create_user(
            email="vendor@example.com",
            password="TestPass123!",
            role=User.Role.VENDOR,
        )

        with self.assertRaises(ValidationError):
            submit_driver_application(
                user=vendor,
                **self.get_application_data(),
            )

    def test_non_admin_cannot_review_application(self):
        profile = self.create_application()

        with self.assertRaises(ValidationError):
            review_driver_application(
                profile=profile,
                reviewer=self.customer,
                approve=True,
            )

    def test_approval_changes_user_role_to_driver(self):
        profile = self.create_application()

        review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=True,
        )

        profile.refresh_from_db()
        self.customer.refresh_from_db()

        self.assertEqual(
            profile.application_status,
            DriverProfile.ApplicationStatus.APPROVED,
        )
        self.assertEqual(self.customer.role, User.Role.DRIVER)

    def test_rejection_keeps_customer_role(self):
        profile = self.create_application()

        review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=False,
        )

        profile.refresh_from_db()
        self.customer.refresh_from_db()

        self.assertEqual(
            profile.application_status,
            DriverProfile.ApplicationStatus.REJECTED,
        )
        self.assertEqual(self.customer.role, User.Role.CUSTOMER)
        self.assertFalse(profile.is_online)

    def test_already_reviewed_application_cannot_be_reviewed_again(self):
        profile = self.create_application()

        review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=True,
        )

        with self.assertRaises(ValidationError):
            review_driver_application(
                profile=profile,
                reviewer=self.admin,
                approve=False,
            )

    def test_kyc_can_be_verified_after_application_approval(self):
        profile = self.create_application()

        profile = review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=True,
        )

        profile = review_driver_kyc(
            profile=profile,
            reviewer=self.admin,
            verify=True,
        )

        self.assertEqual(
            profile.kyc_status,
            DriverProfile.KYCStatus.VERIFIED,
        )

    def test_kyc_cannot_be_verified_before_application_approval(self):
        profile = self.create_application()

        with self.assertRaises(ValidationError):
            review_driver_kyc(
                profile=profile,
                reviewer=self.admin,
                verify=True,
            )

    def test_non_admin_cannot_review_kyc(self):
        profile = self.create_application()

        review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=True,
        )

        with self.assertRaises(ValidationError):
            review_driver_kyc(
                profile=profile,
                reviewer=self.customer,
                verify=True,
            )

    def test_driver_cannot_go_online_before_kyc_verification(self):
        profile = self.create_application()

        profile = review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=True,
        )

        with self.assertRaises(ValidationError):
            set_driver_availability(
                profile=profile,
                is_online=True,
            )

    def test_verified_driver_can_go_online_and_offline(self):
        profile = self.create_application()

        profile = review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=True,
        )
        profile = review_driver_kyc(
            profile=profile,
            reviewer=self.admin,
            verify=True,
        )

        profile = set_driver_availability(
            profile=profile,
            is_online=True,
        )
        self.assertTrue(profile.is_online)

        profile = set_driver_availability(
            profile=profile,
            is_online=False,
        )
        self.assertFalse(profile.is_online)

    def test_invalid_availability_value_is_rejected(self):
        profile = self.create_application()

        profile = review_driver_application(
            profile=profile,
            reviewer=self.admin,
            approve=True,
        )
        profile = review_driver_kyc(
            profile=profile,
            reviewer=self.admin,
            verify=True,
        )

        with self.assertRaises(ValidationError):
            set_driver_availability(
                profile=profile,
                is_online="yes",
            )

    def test_invalid_image_content_is_rejected(self):
        data = self.get_application_data()
        data["nid_front"] = SimpleUploadedFile(
            "fake.jpg",
            b"this-is-not-an-image",
            content_type="image/jpeg",
        )

        with self.assertRaises(ValidationError):
            submit_driver_application(user=self.customer, **data)

    def test_oversized_profile_photo_is_rejected(self):
        data = self.get_application_data()
        data["profile_photo"] = SimpleUploadedFile(
            "large.jpg",
            b"x" * (5 * 1024 * 1024 + 1),
            content_type="image/jpeg",
        )

        with self.assertRaises(ValidationError):
            submit_driver_application(user=self.customer, **data)
