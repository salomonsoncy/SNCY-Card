from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from cards.models import AdminActionLog, SiteAdministrator
from cards.presence import presence_registry
from cards.rooms import room_manager


User = get_user_model()


def _administrator_role(user):
    administrator = SiteAdministrator.objects.filter(user=user).first()
    if administrator is None:
        raise PermissionDenied
    return administrator.role


def _active_games():
    return [
        room
        for room in room_manager.rooms.values()
        if room.game is not None and not room.game.round_over
    ]


@login_required
def dashboard(request):
    role = _administrator_role(request.user)
    return render(
        request,
        "cards/admin_dashboard.html",
        {
            "role": role,
            "is_owner": role == SiteAdministrator.Role.OWNER,
            "accounts": User.objects.order_by("-date_joined"),
            "administrators": SiteAdministrator.objects.select_related("user").order_by(
                "role", "user__username"
            ),
            "admin_logs": AdminActionLog.objects.select_related("actor").all()[:50],
            "active_games": _active_games(),
        },
    )


@login_required
def live_data(request):
    _administrator_role(request.user)
    connected_ids = presence_registry.connected_user_ids()
    connected_usernames = list(
        User.objects.filter(pk__in=connected_ids)
        .order_by("username")
        .values_list("username", flat=True)
    )
    games = []
    for room in _active_games():
        game = room.game
        games.append(
            {
                "code": room.code,
                "current_player": game.names[game.current],
                "players": [
                    {
                        "name": player.name,
                        "connected": player.connected,
                        "card_count": len(game.hands[index]),
                    }
                    for index, player in enumerate(room.players)
                ],
                "recent_actions": game.history[-5:],
                "scores": [
                    {"name": name, "score": game.scores[index]}
                    for index, name in enumerate(game.names)
                ],
            }
        )
    return JsonResponse(
        {"games": games, "connected_players": connected_usernames}
    )


@login_required
def observe_game(request, code):
    _administrator_role(request.user)
    room = room_manager.rooms.get(code.upper())
    if room is None or room.game is None:
        raise PermissionDenied("Cette partie n'est pas disponible.")
    game = room.game
    return render(
        request,
        "cards/admin_observe.html",
        {
            "room": room,
            "game": game,
            "current_player": game.names[game.current],
            "scores": [
                {"name": name, "score": game.scores[index]}
                for index, name in enumerate(game.names)
            ],
            "players": [
                {
                    "name": player.name,
                    "cards": game.hands[index],
                    "is_current": index == game.current,
                }
                for index, player in enumerate(room.players)
            ],
        },
    )


@login_required
def observe_game_data(request, code):
    _administrator_role(request.user)
    room = room_manager.rooms.get(code.upper())
    if room is None or room.game is None:
        raise PermissionDenied("Cette partie n'est pas disponible.")
    game = room.game
    return JsonResponse(
        {
            "current_player": game.names[game.current],
            "history": game.history[-5:],
            "scores": [
                {"name": name, "score": game.scores[index]}
                for index, name in enumerate(game.names)
            ],
            "players": [
                {
                    "name": player.name,
                    "is_current": index == game.current,
                    "cards": [
                        {"label": card.label, "color": card.color}
                        for card in game.hands[index]
                    ],
                }
                for index, player in enumerate(room.players)
            ],
        }
    )


@login_required
@require_POST
def add_administrator(request):
    role = _administrator_role(request.user)
    if role != SiteAdministrator.Role.OWNER:
        raise PermissionDenied
    username = request.POST.get("username", "").strip()
    target = User.objects.filter(username=username).first()
    if target is None:
        messages.error(request, "Aucun compte ne correspond à ce pseudo.")
        return redirect("admin_dashboard")
    if target.pk == request.user.pk:
        messages.error(request, "Le propriétaire ne peut pas être administrateur.")
        return redirect("admin_dashboard")
    try:
        with transaction.atomic():
            administrator, created = SiteAdministrator.objects.get_or_create(
                user=target,
                defaults={
                    "role": SiteAdministrator.Role.ADMIN,
                    "created_by": request.user,
                },
            )
            if not created:
                raise ValueError("Ce compte possède déjà un rôle d'administration.")
            AdminActionLog.objects.create(
                actor=request.user,
                actor_username=request.user.username,
                target_user=target,
                target_username=target.username,
                action=AdminActionLog.Action.ADDED,
            )
    except (IntegrityError, ValueError):
        messages.error(request, "Ce compte possède déjà un rôle d'administration.")
    else:
        messages.success(request, "Administrateur ajouté.")
    return redirect("admin_dashboard")


@login_required
@require_POST
def remove_administrator(request, user_id):
    role = _administrator_role(request.user)
    if role != SiteAdministrator.Role.OWNER:
        raise PermissionDenied
    target = get_object_or_404(User, pk=user_id)
    administrator = SiteAdministrator.objects.filter(user=target).first()
    if administrator is None or administrator.role != SiteAdministrator.Role.ADMIN:
        raise PermissionDenied("Seul un administrateur peut être retiré.")
    with transaction.atomic():
        AdminActionLog.objects.create(
            actor=request.user,
            actor_username=request.user.username,
            target_user=target,
            target_username=target.username,
            action=AdminActionLog.Action.REMOVED,
        )
        administrator.delete()
    messages.success(request, "Administrateur retiré.")
    return redirect("admin_dashboard")


def terms(request):
    return render(request, "cards/terms.html")
