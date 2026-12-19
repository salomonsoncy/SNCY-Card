from django.urls import path

from cards import views

urlpatterns = [
    path("", views.home, name="home"),
    path("play/ai/", views.play_ai, name="play_ai"),
    path(
        "register/check-password/",
        views.validate_registration_password,
        name="password_validation",
    ),
    path("register/", views.register, name="register"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("profile/", views.profile, name="profile"),
    path("friends/", views.friends, name="friends"),
    path("friends/request/", views.send_friend_request, name="friend_request_send"),
    path(
        "friends/requests/<int:request_id>/accept/",
        views.accept_friend_request,
        name="friend_request_accept",
    ),
    path(
        "friends/requests/<int:request_id>/decline/",
        views.decline_friend_request,
        name="friend_request_decline",
    ),
    path(
        "friends/requests/<int:request_id>/cancel/",
        views.cancel_friend_request,
        name="friend_request_cancel",
    ),
    path("friends/<int:user_id>/remove/", views.remove_friend, name="friend_remove"),
    path("friends/<int:user_id>/block/", views.block_user, name="friend_block"),
    path("friends/<int:user_id>/unblock/", views.unblock_user, name="friend_unblock"),
    path("rooms/create/", views.create_room, name="create_room"),
    path("rooms/join/", views.join_room, name="join_room"),
    path("rooms/<str:code>/", views.game_room, name="game_room"),
]
