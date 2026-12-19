from datetime import timedelta
from hashlib import sha256
import uuid

from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.contrib.auth.password_validation import validate_password
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import timezone
from django.views.decorators.http import require_POST

from cards.forms import FriendSearchForm, LoginForm, RegistrationForm
from cards.invitations import direct_invitations
from cards.models import FriendRequest, Friendship, LoginAttempt, SiteAdministrator, UserBlock
from cards.presence import presence_registry
from cards.realtime import broadcast_presence_to_user, notify_user
from cards.rooms import room_manager


User = get_user_model()
LOGIN_LOCKOUT_THRESHOLD = 5
LOGIN_LOCKOUT_DURATION = timedelta(minutes=15)
REMEMBER_ME_AGE = 60 * 60 * 24 * 30
PASSWORD_CHECK_RATE_LIMIT = 180
PASSWORD_CHECK_WINDOW = 60


def _player(request) -> tuple[str, str]:
    if request.user.is_authenticated:
        player_id = f"user-{request.user.pk}"
        request.session["sncy_player_id"] = player_id
        return player_id, request.user.username

    player_id = request.session.get("sncy_player_id")
    if not player_id:
        player_id = uuid.uuid4().hex
        request.session["sncy_player_id"] = player_id
    return player_id, request.session.get("sncy_name", "Joueur")


def home(request):
    _, name = _player(request)
    if request.method == "POST" and not request.user.is_authenticated:
        name = request.POST.get("name", "").strip()[:18] or "Joueur"
        request.session["sncy_name"] = name
    return render(request, "cards/home.html", {"name": name})


@require_POST
def play_ai(request):
    player_id, name = _player(request)
    if not request.user.is_authenticated:
        name = request.POST.get("name", "").strip()[:18] or name
        request.session["sncy_name"] = name
    room = room_manager.create_ai_game(player_id, name)
    return redirect("game_room", code=room.code)


@login_required
@require_POST
def create_room(request):
    player_id, name = _player(request)
    room = room_manager.create(player_id, name)
    return redirect("game_room", code=room.code)


@login_required
@require_POST
def join_room(request):
    player_id, name = _player(request)
    code = request.POST.get("code", "").strip().upper()
    try:
        room_manager.join(code, player_id, name)
    except ValueError as exc:
        return render(
            request,
            "cards/home.html",
            {"name": name, "error": str(exc), "join_code": code},
        )
    return redirect("game_room", code=code)


def game_room(request, code):
    room = room_manager.rooms.get(code.upper())
    if room is None:
        return render(
            request,
            "cards/home.html",
            {
                "name": request.session.get("sncy_name", "Joueur"),
                "error": "Cette salle n'est pas disponible pour cette session.",
            },
        )
    if not room.is_ai_game and not request.user.is_authenticated:
        return redirect("login")

    player_id, _ = _player(request)
    try:
        room, _ = room_manager.get_for_player(code, player_id)
    except ValueError:
        return render(
            request,
            "cards/home.html",
            {
                "name": request.session.get("sncy_name", "Joueur"),
                "error": "Cette salle n'est pas disponible pour cette session.",
            },
        )
    return render(request, "cards/game.html", {"room_code": room.code})


def register(request):
    if request.user.is_authenticated:
        return redirect("profile")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Votre compte est créé. Vous pouvez vous connecter.")
        return redirect("login")
    return render(request, "cards/register.html", {"form": form})


@require_POST
def validate_registration_password(request):
    client_ip = request.META.get("REMOTE_ADDR") or "unknown"
    ip_digest = sha256(client_ip.encode("utf-8")).hexdigest()
    cache_key = f"registration-password-check:{ip_digest}"
    if not cache.add(cache_key, 1, timeout=PASSWORD_CHECK_WINDOW):
        try:
            request_count = cache.incr(cache_key)
        except ValueError:
            request_count = 1
            cache.add(cache_key, request_count, timeout=PASSWORD_CHECK_WINDOW)
        if request_count > PASSWORD_CHECK_RATE_LIMIT:
            return JsonResponse(
                {"error": "Trop de vérifications. Réessayez dans une minute."},
                status=429,
            )

    username = request.POST.get("username", "").strip()
    email = request.POST.get("email", "").strip()
    password = request.POST.get("password", "")
    if not username or not password:
        return JsonResponse(
            {"error": "Saisissez un pseudo et un mot de passe."}, status=400
        )

    invalid_codes = set()
    try:
        validate_password(password, user=User(username=username, email=email))
    except ValidationError as exc:
        invalid_codes = {error.code for error in exc.error_list}

    return JsonResponse(
        {
            "similar": "password_too_similar" not in invalid_codes,
            "common": "password_too_common" not in invalid_codes,
        }
    )


def _login_attempt_key(request, username):
    return {
        "username_key": username.casefold(),
        "ip_address": request.META.get("REMOTE_ADDR") or "0.0.0.0",
    }


def _record_failed_login(identity):
    now = timezone.now()
    with transaction.atomic():
        attempt, _ = LoginAttempt.objects.select_for_update().get_or_create(**identity)
        if attempt.locked_until and attempt.locked_until <= now:
            attempt.failed_attempts = 0
            attempt.locked_until = None
        attempt.failed_attempts += 1
        locked = attempt.failed_attempts >= LOGIN_LOCKOUT_THRESHOLD
        if locked:
            attempt.locked_until = now + LOGIN_LOCKOUT_DURATION
        attempt.save(update_fields=("failed_attempts", "locked_until", "updated_at"))
    return locked


def login_view(request):
    if request.user.is_authenticated:
        return redirect("profile")
    form = LoginForm(request.POST or None)
    status = 200
    if request.method == "POST" and form.is_valid():
        username = form.cleaned_data["username"].strip()
        identity = _login_attempt_key(request, username)
        attempt = LoginAttempt.objects.filter(**identity).first()
        now = timezone.now()
        if attempt and attempt.locked_until and attempt.locked_until > now:
            form.add_error(None, "Trop de tentatives. Réessayez dans quelques minutes.")
            status = 429
        else:
            user = authenticate(
                request,
                username=username,
                password=form.cleaned_data["password"],
            )
            if user is None:
                locked = _record_failed_login(identity)
                if locked:
                    form.add_error(
                        None, "Trop de tentatives. Réessayez dans 15 minutes."
                    )
                    status = 429
                else:
                    form.add_error(None, "Pseudo ou mot de passe incorrect.")
            else:
                LoginAttempt.objects.filter(**identity).delete()
                login(request, user)
                request.session.set_expiry(
                    REMEMBER_ME_AGE if form.cleaned_data["remember"] else 0
                )
                redirect_to = request.POST.get("next") or request.GET.get("next")
                if redirect_to and url_has_allowed_host_and_scheme(
                    redirect_to,
                    allowed_hosts={request.get_host()},
                    require_https=request.is_secure(),
                ):
                    return redirect(redirect_to)
                return redirect("profile")
    return render(
        request,
        "cards/login.html",
        {
            "form": form,
            "next": request.POST.get("next") or request.GET.get("next", ""),
        },
        status=status,
    )


@login_required
@require_POST
def logout_view(request):
    logout(request)
    return redirect("home")


@login_required
def profile(request):
    return render(
        request,
        "cards/profile.html",
        {
            "account": request.user,
            "is_site_administrator": SiteAdministrator.objects.filter(
                user=request.user
            ).exists(),
        },
    )


def _friendship_query(user, friend):
    return Friendship.objects.filter(
        Q(user_a=user, user_b=friend) | Q(user_a=friend, user_b=user)
    )


def _is_blocked(user, other):
    return UserBlock.objects.filter(
        Q(blocker=user, blocked=other) | Q(blocker=other, blocked=user)
    ).exists()


@login_required
def friends(request):
    form = FriendSearchForm(request.GET or None)
    search_result = None
    if form.is_valid() and form.cleaned_data["username"]:
        search_result = User.objects.filter(
            username=form.cleaned_data["username"]
        ).first()

    friendships = Friendship.objects.filter(
        Q(user_a=request.user) | Q(user_b=request.user)
    ).select_related("user_a", "user_b")
    friend_list = []
    for friendship in friendships:
        friend = (
            friendship.user_b
            if friendship.user_a_id == request.user.pk
            else friendship.user_a
        )
        status = presence_registry.status(friend.pk)
        friend_list.append(
            {
                "user": friend,
                "status": status,
                "status_label": {
                    "online": "En ligne",
                    "in_game": "En partie",
                    "offline": "Hors ligne",
                }[status],
            }
        )

    return render(
        request,
        "cards/friends.html",
        {
            "search_form": form,
            "search_result": search_result,
            "friends": friend_list,
            "received_requests": FriendRequest.objects.filter(
                receiver=request.user, status=FriendRequest.Status.PENDING
            ).select_related("sender"),
            "sent_requests": FriendRequest.objects.filter(
                sender=request.user, status=FriendRequest.Status.PENDING
            ).select_related("receiver"),
            "blocks": UserBlock.objects.filter(blocker=request.user).select_related(
                "blocked"
            ),
        },
    )


@login_required
@require_POST
def send_friend_request(request):
    form = FriendSearchForm({"username": request.POST.get("username", "")})
    if not form.is_valid():
        messages.error(request, "Saisissez un pseudo valide.")
        return redirect("friends")
    receiver = User.objects.filter(username=form.cleaned_data["username"]).first()
    if receiver is None:
        messages.error(request, "Aucun joueur ne correspond exactement à ce pseudo.")
    elif receiver.pk == request.user.pk:
        messages.error(request, "Vous ne pouvez pas vous ajouter vous-même.")
    elif _is_blocked(request.user, receiver):
        messages.error(request, "Une relation bloquée ne peut pas recevoir de demande.")
    elif _friendship_query(request.user, receiver).exists():
        messages.info(request, "Ce joueur figure déjà dans votre liste d'amis.")
    elif FriendRequest.objects.filter(
        sender=receiver,
        receiver=request.user,
        status=FriendRequest.Status.PENDING,
    ).exists():
        messages.info(request, "Ce joueur vous a déjà envoyé une demande.")
    else:
        try:
            FriendRequest.objects.get_or_create(
                sender=request.user,
                receiver=receiver,
                status=FriendRequest.Status.PENDING,
            )
        except IntegrityError:
            messages.info(request, "Une demande est déjà en attente.")
        else:
            notify_user(
                receiver.pk,
                {"event": "friend_request", "username": request.user.username},
            )
            messages.success(request, "Demande d'ami envoyée.")
    return redirect("friends")


@login_required
@require_POST
def accept_friend_request(request, request_id):
    friend_request = get_object_or_404(
        FriendRequest,
        pk=request_id,
        receiver=request.user,
        status=FriendRequest.Status.PENDING,
    )
    user_a, user_b = sorted(
        (request.user, friend_request.sender), key=lambda user: user.pk
    )
    with transaction.atomic():
        Friendship.objects.get_or_create(user_a=user_a, user_b=user_b)
        friend_request.status = FriendRequest.Status.ACCEPTED
        friend_request.save(update_fields=("status", "updated_at"))
    broadcast_presence_to_user(request.user.pk, friend_request.sender_id)
    broadcast_presence_to_user(friend_request.sender_id, request.user.pk)
    messages.success(request, f"{friend_request.sender.username} est maintenant votre ami.")
    return redirect("friends")


@login_required
@require_POST
def decline_friend_request(request, request_id):
    friend_request = get_object_or_404(
        FriendRequest,
        pk=request_id,
        receiver=request.user,
        status=FriendRequest.Status.PENDING,
    )
    friend_request.status = FriendRequest.Status.DECLINED
    friend_request.save(update_fields=("status", "updated_at"))
    messages.info(request, "Demande refusée.")
    return redirect("friends")


@login_required
@require_POST
def cancel_friend_request(request, request_id):
    friend_request = get_object_or_404(
        FriendRequest,
        pk=request_id,
        sender=request.user,
        status=FriendRequest.Status.PENDING,
    )
    friend_request.status = FriendRequest.Status.CANCELLED
    friend_request.save(update_fields=("status", "updated_at"))
    messages.info(request, "Demande annulée.")
    return redirect("friends")


@login_required
@require_POST
def remove_friend(request, user_id):
    friend = get_object_or_404(User, pk=user_id)
    _friendship_query(request.user, friend).delete()
    messages.success(request, "Joueur supprimé de votre liste d'amis.")
    return redirect("friends")


@login_required
@require_POST
def block_user(request, user_id):
    blocked = get_object_or_404(User, pk=user_id)
    if blocked.pk == request.user.pk:
        messages.error(request, "Vous ne pouvez pas vous bloquer vous-même.")
        return redirect("friends")
    with transaction.atomic():
        UserBlock.objects.get_or_create(blocker=request.user, blocked=blocked)
        _friendship_query(request.user, blocked).delete()
        pending_requests = FriendRequest.objects.filter(
            Q(sender=request.user, receiver=blocked)
            | Q(sender=blocked, receiver=request.user),
            status=FriendRequest.Status.PENDING,
        )
        for friend_request in pending_requests:
            friend_request.status = FriendRequest.Status.CANCELLED
            friend_request.save(update_fields=("status", "updated_at"))
    messages.success(request, f"{blocked.username} a été bloqué.")
    return redirect("friends")


@login_required
@require_POST
def unblock_user(request, user_id):
    blocked = get_object_or_404(User, pk=user_id)
    UserBlock.objects.filter(blocker=request.user, blocked=blocked).delete()
    messages.success(request, f"{blocked.username} a été débloqué.")
    return redirect("friends")


@login_required
@require_POST
def invite_friends_to_direct_game(request):
    if room_manager.has_active_game(f"user-{request.user.pk}"):
        messages.error(request, "Vous êtes déjà dans une partie.")
        return redirect("friends")

    selected_ids = set()
    for raw_id in request.POST.getlist("friend_ids"):
        try:
            selected_ids.add(int(raw_id))
        except (TypeError, ValueError):
            continue
    friendship_rows = Friendship.objects.filter(
        Q(user_a=request.user, user_b_id__in=selected_ids)
        | Q(user_b=request.user, user_a_id__in=selected_ids)
    ).select_related("user_a", "user_b")

    available = set()
    for friendship in friendship_rows:
        friend = (
            friendship.user_b
            if friendship.user_a_id == request.user.pk
            else friendship.user_a
        )
        if _is_blocked(request.user, friend):
            continue
        if room_manager.has_active_game(f"user-{friend.pk}"):
            notify_user(
                friend.pk,
                {"event": "direct_invite_busy", "username": request.user.username},
            )
            continue
        status = presence_registry.status(friend.pk)
        if status == "in_game":
            notify_user(
                friend.pk,
                {"event": "direct_invite_busy", "username": request.user.username},
            )
        elif status == "online":
            available.add(friend.pk)

    if not available:
        messages.error(
            request,
            "Aucun ami sélectionné n'est disponible en ligne pour une invitation.",
        )
        return redirect("friends")

    invitation = direct_invitations.create(
        request.user.pk, request.user.username, available
    )
    for recipient_id in available:
        notify_user(
            recipient_id,
            {
                "event": "direct_invite",
                "token": invitation.token,
                "username": request.user.username,
                "expires_in": 60,
            },
        )
    messages.success(request, "Invitation envoyée pour 60 secondes.")
    return redirect("friends")


@login_required
@require_POST
def accept_direct_invite(request, token):
    try:
        invitation = direct_invitations.pending(token, request.user.pk)
        inviter = User.objects.get(pk=invitation.inviter_id)
        if _is_blocked(request.user, inviter):
            raise ValueError("Cette invitation n'est plus disponible.")
        if not _friendship_query(request.user, inviter).exists():
            raise ValueError("Cette invitation n'est plus disponible.")
        inviter_id = invitation.inviter_id
        if room_manager.has_active_game(f"user-{request.user.pk}") or room_manager.has_active_game(
            f"user-{inviter_id}"
        ):
            raise ValueError("Un joueur est déjà dans une partie.")
        if (
            presence_registry.status(request.user.pk) != "online"
            or presence_registry.status(inviter_id) != "online"
        ):
            raise ValueError("Un joueur n'est plus en ligne.")
        invitation = direct_invitations.accept(token, request.user.pk)
        room = room_manager.create_direct_game(
            f"user-{inviter.pk}",
            inviter.username,
            f"user-{request.user.pk}",
            request.user.username,
        )
    except (ValueError, User.DoesNotExist) as exc:
        messages.error(request, str(exc))
        return redirect("friends")

    game_url = reverse("game_room", kwargs={"code": room.code})
    notify_user(
        inviter_id,
        {"event": "direct_game_started", "url": game_url},
    )
    for recipient_id in invitation.recipient_ids - {request.user.pk}:
        notify_user(
            recipient_id,
            {
                "event": "direct_invite_closed",
                "token": invitation.token,
                "username": request.user.username,
            },
        )
    return redirect("game_room", code=room.code)


@login_required
@require_POST
def decline_direct_invite(request, token):
    try:
        invitation = direct_invitations.decline(token, request.user.pk)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("friends")
    notify_user(
        invitation.inviter_id,
        {
            "event": "direct_invite_declined",
            "username": request.user.username,
        },
    )
    messages.info(request, "Invitation refusée.")
    return redirect("friends")
