from rest_framework.permissions import BasePermission


class IsCustomer(BasePermission):
    message = "Only customer accounts can apply for driver registration."

    def has_permission(self, request, view):
        user = request.user
        return (
            user.is_authenticated
            and user.is_active
            and not user.is_staff
            and user.role == "customer"
        )


class IsDriver(BasePermission):
    message = "Only driver accounts can access this resource."

    def has_permission(self, request, view):
        user = request.user
        return (
            user.is_authenticated
            and user.is_active
            and user.role == "driver"
        )


class IsAdmin(BasePermission):
    message = "Only active admin staff can access this resource."

    def has_permission(self, request, view):
        user = request.user
        return (
            user.is_authenticated
            and user.is_active
            and user.is_staff
            and user.role == "admin"
        )
