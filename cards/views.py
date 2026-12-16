import uuid

from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from cards.rooms import room_manager


def _player(request) -> tuple[str, str]:
    player_id = request.session.get("sncy_player_id")
    if not player_id:
        player_id = uuid.uuid4().hex
        request.session["sncy_player_id"] = player_id
    name = request.session.get("sncy_name", "Joueur")
    return player_id, name


def home(request):
    _, name = _player(request)
    if request.method == "POST":
        name = request.POST.get("name", "").strip()[:18] or "Joueur"
        request.session["sncy_name"] = name
    return render(request, "cards/home.html", {"name": name})


@require_POST
def play_ai(request):
    player_id, _ = _player(request)
    name = request.POST.get("name", "").strip()[:18] or request.session.get("sncy_name", "Joueur")
    request.session["sncy_name"] = name
    room = room_manager.create_ai_game(player_id, name)
    return redirect("game_room", code=room.code)


@require_POST
def create_room(request):
    player_id, _ = _player(request)
    name = request.POST.get("name", "").strip()[:18] or request.session.get("sncy_name", "Joueur")
    request.session["sncy_name"] = name
    room = room_manager.create(player_id, name)
    return redirect("game_room", code=room.code)


@require_POST
def join_room(request):
    player_id, _ = _player(request)
    name = request.POST.get("name", "").strip()[:18] or request.session.get("sncy_name", "Joueur")
    code = request.POST.get("code", "").strip().upper()
    request.session["sncy_name"] = name
    try:
        room_manager.join(code, player_id, name)
    except ValueError as exc:
        return render(request, "cards/home.html", {"name": name, "error": str(exc), "join_code": code})
    return redirect("game_room", code=code)


def game_room(request, code):
    player_id = request.session.get("sncy_player_id")
    try:
        room, _ = room_manager.get_for_player(code, player_id or "")
    except ValueError:
        return render(request, "cards/home.html", {"name": request.session.get("sncy_name", "Joueur"), "error": "Cette salle n'est pas disponible pour cette session."})
    return render(request, "cards/game.html", {"room_code": room.code})
