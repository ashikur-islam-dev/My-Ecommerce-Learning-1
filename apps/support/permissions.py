from rest_framework.permissions import BasePermission


SUPPORT_ROLES = {"admin", "manager", "tech_support"}


class IsSupportStaff(BasePermission):
    message = "Only authorized support staff can perform this action."

    def has_permission(self, request, view):
        user = request.user
        return (
            user.is_authenticated
            and user.is_active
            and user.is_staff
            and user.role in SUPPORT_ROLES
        )


class IsCustomer(BasePermission):
    message = "Only customer accounts can perform this action."

    def has_permission(self, request, view):
        user = request.user
        return (
            user.is_authenticated
            and user.is_active
            and user.role == "customer"
            and not user.is_staff
        )
