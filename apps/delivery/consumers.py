from decimal import Decimal, InvalidOperation

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.contrib.auth.models import AnonymousUser

from apps.accounts.models import User
from .models import DeliveryAssignment, DriverProfile
from .services import update_driver_location


ACTIVE_STATUSES = (
    DeliveryAssignment.Status.ACCEPTED,
    DeliveryAssignment.Status.PICKED_UP,
    DeliveryAssignment.Status.ON_THE_WAY,
)


def order_group_name(order_number):
    return f"delivery_order_{str(order_number).replace('-', '')}"


@database_sync_to_async
def get_driver_access(user):
    if not user or not user.is_authenticated:
        return False

    if user.role != User.Role.DRIVER:
        return False

    return DriverProfile.objects.filter(
        user=user,
        application_status=DriverProfile.ApplicationStatus.APPROVED,
        kyc_status=DriverProfile.KYCStatus.VERIFIED,
    ).exists()


@database_sync_to_async
def save_location_and_get_orders(user, latitude, longitude):
    profile = update_driver_location(
        driver=user,
        latitude=latitude,
        longitude=longitude,
    )

    assignments = (
        DeliveryAssignment.objects
        .filter(
            driver=profile,
            status__in=ACTIVE_STATUSES,
            order__delivery_method="delivery",
        )
        .select_related("order")
    )

    return [
        {
            "group": order_group_name(item.order.order_number),
            "order_number": str(item.order.order_number),
            "latitude": str(profile.latitude),
            "longitude": str(profile.longitude),
            "last_location_at": profile.last_location_at.isoformat(),
            "vehicle_type": profile.vehicle_type,
        }
        for item in assignments
    ]


@database_sync_to_async
def customer_can_track(user, order_number):
    from apps.orders.models import Order

    if not user or not user.is_authenticated:
        return False

    if user.role != User.Role.CUSTOMER:
        return False

    return Order.objects.filter(
        order_number=order_number,
        user=user,
        delivery_method=Order.DeliveryMethod.DELIVERY,
    ).exists()


class DriverLocationConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope.get("user", AnonymousUser())

        if not await get_driver_access(user):
            await self.close(code=4401 if not user.is_authenticated else 4403)
            return

        self.user = user
        await self.accept(subprotocol="access")

    async def receive_json(self, content, **kwargs):
        if not isinstance(content, dict):
            await self.close(code=4400)
            return

        if content.get("type") != "location.update":
            await self.send_json({
                "type": "error",
                "message": "Unsupported message type.",
            })
            return

        try:
            latitude = Decimal(str(content["latitude"]))
            longitude = Decimal(str(content["longitude"]))

            if not latitude.is_finite() or not longitude.is_finite():
                raise ValueError

            if not Decimal("-90") <= latitude <= Decimal("90"):
                raise ValueError

            if not Decimal("-180") <= longitude <= Decimal("180"):
                raise ValueError

        except (KeyError, TypeError, ValueError, InvalidOperation):
            await self.send_json({
                "type": "error",
                "message": "Valid latitude and longitude are required.",
            })
            return

        try:
            locations = await save_location_and_get_orders(
                self.user,
                latitude,
                longitude,
            )
        except Exception as exc:
            from rest_framework.exceptions import ValidationError

            if isinstance(exc, ValidationError):
                await self.send_json({
                    "type": "error",
                    "message": "Location update is not allowed without an active delivery.",
                })
                return
            raise

        if not locations:
            await self.send_json({
                "type": "error",
                "message": "No active delivery assignment found.",
            })
            return

        for location in locations:
            await self.channel_layer.group_send(
                location["group"],
                {
                    "type": "delivery.location",
                    "payload": {
                        "type": "location.update",
                        "order_number": location["order_number"],
                        "latitude": location["latitude"],
                        "longitude": location["longitude"],
                        "last_location_at": location["last_location_at"],
                        "vehicle_type": location["vehicle_type"],
                    },
                },
            )

        await self.send_json({
            "type": "location.updated",
            "updated_deliveries": len(locations),
        })


class CustomerDeliveryTrackingConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope.get("user", AnonymousUser())
        self.order_number = self.scope["url_route"]["kwargs"]["order_number"]

        if not user.is_authenticated:
            await self.close(code=4401)
            return

        if not await customer_can_track(user, self.order_number):
            await self.close(code=4403)
            return

        self.group_name = order_group_name(self.order_number)

        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name,
        )
        await self.accept(subprotocol="access")

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(
                self.group_name,
                self.channel_name,
            )

    async def delivery_location(self, event):
        await self.send_json(event["payload"])
