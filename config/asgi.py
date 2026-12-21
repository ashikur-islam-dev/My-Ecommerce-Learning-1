"""
ASGI configuration for RONGORA.
"""

import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from django.core.asgi import get_asgi_application

django_asgi_app = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter
from apps.delivery.middleware import JwtSubprotocolAuthMiddleware
from apps.delivery.routing import websocket_urlpatterns

application = ProtocolTypeRouter({
    "http": django_asgi_app,
    "websocket": JwtSubprotocolAuthMiddleware(
        URLRouter(websocket_urlpatterns)
    ),
})
