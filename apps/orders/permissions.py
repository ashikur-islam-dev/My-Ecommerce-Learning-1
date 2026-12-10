from rest_framework.permissions import BasePermission


class IsOrderOwnerOrStaff(BasePermission):
    """
    Customers can access their own orders.
    Staff members can access orders for administration.
    """

    def has_object_permission(self, request, view, obj):
        if request.user.is_staff:
            return True

        return obj.user_id == request.user.id


class IsOrderItemOwnerOrVendor(BasePermission):
    """
    Customers can access their own order items.
    Vendors can access only their own products' order items.
    Staff members can access all order items.
    """

    def has_object_permission(self, request, view, obj):
        user = request.user

        if user.is_staff:
            return True

        if obj.order.user_id == user.id:
            return True

        return obj.product.vendor.user_id == user.id


class IsReturnRequestOwnerOrStaff(BasePermission):
    """
    Customers can access their own return requests.
    Staff members can access all return requests.
    """

    def has_object_permission(self, request, view, obj):
        return (
            request.user.is_staff
            or obj.user_id == request.user.id
        )

