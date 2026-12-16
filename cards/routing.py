from django.urls import path

from cards.consumers import GameConsumer

websocket_urlpatterns = [path("ws/rooms/<str:code>/", GameConsumer.as_asgi())]
