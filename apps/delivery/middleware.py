from channels.db import database_sync_to_async
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import UntypedToken


@database_sync_to_async
def get_user_from_token(token):
    from django.contrib.auth import get_user_model

    User = get_user_model()
    try:
        validated_token = UntypedToken(token)

        # WebSocket connections must use access tokens only.
        if validated_token.get("token_type") != "access":
            return AnonymousUser()

        user_id = validated_token.get("user_id")
        if not user_id:
            return AnonymousUser()

        user = User.objects.filter(
            pk=user_id,
            is_active=True,
        ).first()
        return user if user else AnonymousUser()
    except (InvalidToken, TokenError, TypeError, ValueError):
        return AnonymousUser()


class JwtSubprotocolAuthMiddleware:
    """
    WebSocket client protocols:
        ["access", "<JWT access token>"]

    The server accepts only the "access" subprotocol.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        scope = dict(scope)
        scope["user"] = AnonymousUser()

        protocols = scope.get("subprotocols", [])
        if len(protocols) >= 2 and protocols[0] == "access":
            scope["user"] = await get_user_from_token(protocols[1])

        return await self.app(scope, receive, send)
