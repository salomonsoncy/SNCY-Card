from django.urls import path

from cards import views

urlpatterns = [
    path("", views.home, name="home"),
    path("play/ai/", views.play_ai, name="play_ai"),
    path("rooms/create/", views.create_room, name="create_room"),
    path("rooms/join/", views.join_room, name="join_room"),
    path("rooms/<str:code>/", views.game_room, name="game_room"),
]
