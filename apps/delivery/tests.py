from io import BytesIO
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from .models import DriverProfile, DeliveryAssignment, DriverOffer
from apps.orders.models import Order, OrderItem
from apps.catalog.models import Category, Product, Variant
from apps.vendors.models import VendorProfile
from .services import (
    submit_driver_application,
    review_driver_application,
    review_driver_kyc,
    set_driver_availability,
    create_delivery_assignment_for_order,
    offer_next_driver,
    respond_to_driver_offer,
    expire_driver_offer,
    admin_assign_driver,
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


class DeliveryAssignmentServiceTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="assignment-admin@example.com",
            password="TestPass123!",
            role=User.Role.ADMIN,
            is_staff=True,
        )

        self.customer = User.objects.create_user(
            email="assignment-customer@example.com",
            password="TestPass123!",
            role=User.Role.CUSTOMER,
        )

        vendor_user = User.objects.create_user(
            email="assignment-vendor@example.com",
            password="TestPass123!",
            role=User.Role.VENDOR,
        )

        self.vendor = VendorProfile.objects.create(
            user=vendor_user,
            business_name="Assignment Test Vendor",
            application_status="approved",
        )

        self.category = Category.objects.create(
            name="Assignment Category",
            slug="assignment-category",
        )

        self.product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            name="Assignment Product",
            slug="assignment-product",
            description="Delivery assignment test product",
            price="100.00",
            discount_percentage="0.00",
            is_active=True,
        )

        self.variant = Variant.objects.create(
            product=self.product,
            size="M",
            sku="ASSIGNMENT-M-001",
            stock=50,
        )

    def create_order(self, item_count=1, item_status=OrderItem.Status.SHIPPED):
        order = Order.objects.create(
            user=self.customer,
            delivery_method=Order.DeliveryMethod.DELIVERY,
            delivery_address="Dhaka, Bangladesh",
            subtotal="200.00",
            discount_amount="0.00",
            delivery_fee="50.00",
            tip_amount="0.00",
            total_amount="250.00",
        )

        for index in range(item_count):
            OrderItem.objects.create(
                order=order,
                product=self.product,
                variant=self.variant,
                product_name=f"Assignment Product {index + 1}",
                variant_size="M",
                quantity=1,
                unit_price="100.00",
                discount_percentage="0.00",
                line_total="100.00",
                status=item_status,
            )

        return order

    def create_driver(self, email, online=True):
        user = User.objects.create_user(
            email=email,
            password="TestPass123!",
            role=User.Role.DRIVER,
        )

        profile = DriverProfile.objects.create(
            user=user,
            profile_photo="",
            nid_front="",
            nid_back="",
            driving_license="",
            vehicle_document="",
            vehicle_type="Motorcycle",
            vehicle_registration_number=f"REG-{user.pk}",
            application_status=DriverProfile.ApplicationStatus.APPROVED,
            kyc_status=DriverProfile.KYCStatus.VERIFIED,
            is_online=online,
        )

        return profile

    def create_assignment(self, order=None):
        order = order or self.create_order()
        return create_delivery_assignment_for_order(order=order)

    def test_assignment_is_created_only_after_all_items_are_shipped(self):
        order = self.create_order(
            item_count=2,
            item_status=OrderItem.Status.PROCESSING,
        )

        items = list(order.items.order_by("pk"))

        from apps.orders.services import update_order_item_status

        update_order_item_status(
            order_item=items[0],
            new_status=OrderItem.Status.SHIPPED,
        )

        self.assertFalse(
            DeliveryAssignment.objects.filter(order=order).exists()
        )

        update_order_item_status(
            order_item=items[1],
            new_status=OrderItem.Status.SHIPPED,
        )

        self.assertTrue(
            DeliveryAssignment.objects.filter(order=order).exists()
        )

    def test_unshipped_order_cannot_be_assigned(self):
        order = self.create_order(
            item_status=OrderItem.Status.PROCESSING,
        )

        with self.assertRaises(ValidationError):
            create_delivery_assignment_for_order(order=order)

        self.assertFalse(
            DeliveryAssignment.objects.filter(order=order).exists()
        )

    def test_empty_order_cannot_be_assigned(self):
        order = self.create_order()
        order.items.all().delete()

        with self.assertRaises(ValidationError):
            create_delivery_assignment_for_order(order=order)

    def test_pickup_order_cannot_be_assigned(self):
        order = self.create_order()
        order.delivery_method = Order.DeliveryMethod.PICKUP
        order.save(update_fields=["delivery_method"])

        with self.assertRaises(ValidationError):
            create_delivery_assignment_for_order(order=order)

    def test_assignment_is_created_once_for_same_order(self):
        self.create_driver("first-assignment-driver@example.com")

        order = self.create_order()

        first = create_delivery_assignment_for_order(order=order)
        second = create_delivery_assignment_for_order(order=order)

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(
            DeliveryAssignment.objects.filter(order=order).count(),
            1,
        )
        self.assertEqual(
            DriverOffer.objects.filter(assignment=first).count(),
            1,
        )

    def test_first_eligible_driver_receives_offer(self):
        driver = self.create_driver("first-driver@example.com")
        order = self.create_order()

        assignment = create_delivery_assignment_for_order(order=order)

        offer = DriverOffer.objects.get(assignment=assignment)

        self.assertEqual(offer.driver, driver)
        self.assertEqual(offer.status, DriverOffer.Status.PENDING)
        self.assertEqual(assignment.status, DeliveryAssignment.Status.PENDING)

    def test_rejected_offer_goes_to_next_driver(self):
        first_driver = self.create_driver("reject-driver-1@example.com")
        second_driver = self.create_driver("reject-driver-2@example.com")

        assignment = self.create_assignment()

        first_offer = DriverOffer.objects.get(
            assignment=assignment,
            driver=first_driver,
        )

        result = respond_to_driver_offer(
            offer=first_offer,
            driver=first_driver.user,
            accept=False,
        )

        self.assertFalse(result["accepted"])
        self.assertEqual(
            result["next_offer"].driver,
            second_driver,
        )

        first_offer.refresh_from_db()
        self.assertEqual(first_offer.status, DriverOffer.Status.REJECTED)

    def test_expired_offer_goes_to_next_driver(self):
        first_driver = self.create_driver("expire-driver-1@example.com")
        second_driver = self.create_driver("expire-driver-2@example.com")

        assignment = self.create_assignment()

        first_offer = DriverOffer.objects.get(
            assignment=assignment,
            driver=first_driver,
        )

        from django.utils import timezone
        from datetime import timedelta

        first_offer.expires_at = timezone.now() - timedelta(seconds=5)
        first_offer.save(update_fields=["expires_at"])

        next_offer = expire_driver_offer(offer_id=first_offer.pk)

        first_offer.refresh_from_db()

        self.assertEqual(first_offer.status, DriverOffer.Status.EXPIRED)
        self.assertEqual(next_offer.driver, second_driver)

    def test_driver_can_accept_own_offer(self):
        driver = self.create_driver("accept-driver@example.com")
        assignment = self.create_assignment()

        offer = DriverOffer.objects.get(
            assignment=assignment,
            driver=driver,
        )

        result = respond_to_driver_offer(
            offer=offer,
            driver=driver.user,
            accept=True,
        )

        assignment.refresh_from_db()
        offer.refresh_from_db()
        driver.refresh_from_db()

        self.assertTrue(result["accepted"])
        self.assertEqual(assignment.driver, driver)
        self.assertEqual(
            assignment.status,
            DeliveryAssignment.Status.ACCEPTED,
        )
        self.assertEqual(offer.status, DriverOffer.Status.ACCEPTED)
        self.assertFalse(driver.is_online)

    def test_another_driver_cannot_accept_someone_elses_offer(self):
        driver = self.create_driver("offer-owner@example.com")
        other_driver = self.create_driver("offer-outsider@example.com")

        assignment = self.create_assignment()

        offer = DriverOffer.objects.get(
            assignment=assignment,
            driver=driver,
        )

        with self.assertRaises(ValidationError):
            respond_to_driver_offer(
                offer=offer,
                driver=other_driver.user,
                accept=True,
            )

        assignment.refresh_from_db()
        self.assertIsNone(assignment.driver)

    def test_driver_cannot_receive_two_active_pending_offers(self):
        first_driver = self.create_driver("exclusive-driver-1@example.com")
        second_driver = self.create_driver("exclusive-driver-2@example.com")

        first_assignment = self.create_assignment()

        first_offer = DriverOffer.objects.get(
            assignment=first_assignment,
            driver=first_driver,
        )
        self.assertEqual(first_offer.status, DriverOffer.Status.PENDING)

        second_order = self.create_order()
        second_assignment = create_delivery_assignment_for_order(
            order=second_order
        )

        second_offer = DriverOffer.objects.get(
            assignment=second_assignment,
        )

        self.assertEqual(second_offer.driver, second_driver)
        self.assertNotEqual(first_offer.driver, second_offer.driver)

    def test_admin_can_manually_assign_offline_eligible_driver(self):
        assignment = self.create_assignment()
        driver = self.create_driver(
            "manual-assignment-driver@example.com",
            online=False,
        )

        assigned = admin_assign_driver(
            assignment=assignment,
            driver_profile=driver,
            reviewer=self.admin,
        )

        self.assertEqual(assigned.driver, driver)
        self.assertEqual(
            assigned.status,
            DeliveryAssignment.Status.ACCEPTED,
        )

        driver.refresh_from_db()
        self.assertFalse(driver.is_online)

    def test_non_admin_cannot_manually_assign_driver(self):
        assignment = self.create_assignment()
        driver = self.create_driver("manual-reject-driver@example.com")

        with self.assertRaises(ValidationError):
            admin_assign_driver(
                assignment=assignment,
                driver_profile=driver,
                reviewer=self.customer,
            )

    def test_admin_cannot_assign_busy_driver(self):
        driver = self.create_driver("busy-driver@example.com")

        first_assignment = self.create_assignment()
        admin_assign_driver(
            assignment=first_assignment,
            driver_profile=driver,
            reviewer=self.admin,
        )

        second_assignment = self.create_assignment()

        with self.assertRaises(ValidationError):
            admin_assign_driver(
                assignment=second_assignment,
                driver_profile=driver,
                reviewer=self.admin,
            )

    def test_admin_cannot_assign_driver_with_another_active_offer(self):
        driver = self.create_driver("pending-offer-driver@example.com")
        self.create_driver("pending-offer-backup@example.com")

        first_assignment = self.create_assignment()
        second_assignment = self.create_assignment()

        with self.assertRaises(ValidationError):
            admin_assign_driver(
                assignment=second_assignment,
                driver_profile=driver,
                reviewer=self.admin,
            )

        self.assertEqual(first_assignment.status, DeliveryAssignment.Status.PENDING)

    def test_expire_service_does_not_expire_active_offer_early(self):
        driver = self.create_driver("not-expired-driver@example.com")
        assignment = self.create_assignment()

        offer = DriverOffer.objects.get(
            assignment=assignment,
            driver=driver,
        )

        result = expire_driver_offer(offer_id=offer.pk)

        offer.refresh_from_db()

        self.assertEqual(result.pk, offer.pk)
        self.assertEqual(offer.status, DriverOffer.Status.PENDING)

    def test_offer_next_driver_rejects_invalid_timeout(self):
        assignment = self.create_assignment()

        with self.assertRaises(ValidationError):
            offer_next_driver(
                assignment=assignment,
                timeout_seconds=0,
            )
