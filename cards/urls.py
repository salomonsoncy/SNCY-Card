from django.urls import path

from cards import admin_views, views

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
    path(
        "friends/invite/",
        views.invite_friends_to_direct_game,
        name="direct_invite_send",
    ),
    path(
        "friends/invite/<str:token>/accept/",
        views.accept_direct_invite,
        name="direct_invite_accept",
    ),
    path(
        "friends/invite/<str:token>/decline/",
        views.decline_direct_invite,
        name="direct_invite_decline",
    ),
    path("gestion/", admin_views.dashboard, name="admin_dashboard"),
    path("gestion/live/", admin_views.live_data, name="admin_live_data"),
    path(
        "gestion/partie/<str:code>/",
        admin_views.observe_game,
        name="admin_observe_game",
    ),
    path(
        "gestion/partie/<str:code>/live/",
        admin_views.observe_game_data,
        name="admin_observe_game_data",
    ),
    path(
        "gestion/administrateurs/ajouter/",
        admin_views.add_administrator,
        name="admin_add",
    ),
    path(
        "gestion/administrateurs/<int:user_id>/retirer/",
        admin_views.remove_administrator,
        name="admin_remove",
    ),
    path("conditions/", admin_views.terms, name="terms"),
    path("rooms/create/", views.create_room, name="create_room"),
    path("rooms/join/", views.join_room, name="join_room"),
    path("rooms/<str:code>/", views.game_room, name="game_room"),
]
