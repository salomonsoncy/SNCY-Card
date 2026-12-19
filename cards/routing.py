from django.urls import path

from cards.consumers import GameConsumer
from cards.presence_consumers import PresenceConsumer

websocket_urlpatterns = [
    path("ws/rooms/<str:code>/", GameConsumer.as_asgi()),
    path("ws/presence/", PresenceConsumer.as_asgi()),
]
