from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from cards.engine import Card
from cards.invitations import direct_invitations
from cards.models import AdminActionLog, Friendship, SiteAdministrator
from cards.presence import presence_registry
from cards.rooms import room_manager


User = get_user_model()


class StageThreeTests(TestCase):
    def setUp(self):
        room_manager.rooms.clear()
        presence_registry.connections.clear()
        direct_invitations.invitations.clear()

    def tearDown(self):
        room_manager.rooms.clear()
        presence_registry.connections.clear()
        direct_invitations.invitations.clear()

    def make_online(self, user):
        presence_registry.connect(
            user.pk, f"test-channel-{user.pk}", is_game=False
        )

    def test_owner_is_assigned_to_first_superuser(self):
        owner = User.objects.create_superuser(
            username="owner", email="owner@example.test", password="Test-password-123!"
        )
        self.assertTrue(
            SiteAdministrator.objects.filter(
                user=owner, role=SiteAdministrator.Role.OWNER
            ).exists()
        )

    def test_direct_invitation_acceptance_starts_a_private_two_player_game(self):
        inviter = User.objects.create_user(username="inviter", password="pass")
        invitee = User.objects.create_user(username="invitee", password="pass")
        Friendship.objects.create(user_a=inviter, user_b=invitee)
        self.make_online(inviter)
        self.make_online(invitee)

        inviter_client = self.client
        inviter_client.force_login(inviter)
        with patch("cards.views.notify_user"):
            response = inviter_client.post(
                reverse("direct_invite_send"),
                {"friend_ids": str(invitee.pk)},
            )
        self.assertEqual(response.status_code, 302)
        invitation = next(iter(direct_invitations.invitations.values()))

        invitee_client = type(self.client)()
        invitee_client.force_login(invitee)
        with patch("cards.views.notify_user"):
            response = invitee_client.post(
                reverse("direct_invite_accept", kwargs={"token": invitation.token})
            )
        self.assertEqual(response.status_code, 302)
        room = next(iter(room_manager.rooms.values()))
        self.assertIsNotNone(room.game)
        self.assertEqual([player.id for player in room.players], [
            f"user-{inviter.pk}",
            f"user-{invitee.pk}",
        ])
        self.assertEqual(response.url, reverse("game_room", kwargs={"code": room.code}))
        self.assertNotIn("hands", room_manager.public_view(room, 0))
        self.assertNotIn("hands", room_manager.public_view(room, 1))

    def test_direct_invitation_expires_after_sixty_seconds(self):
        inviter = User.objects.create_user(username="inviter", password="pass")
        invitee = User.objects.create_user(username="invitee", password="pass")
        Friendship.objects.create(user_a=inviter, user_b=invitee)
        self.make_online(inviter)
        self.make_online(invitee)
        invitation = direct_invitations.create(
            inviter.pk, inviter.username, {invitee.pk}
        )
        client = type(self.client)()
        client.force_login(invitee)
        with patch(
            "cards.invitations.time.monotonic",
            return_value=invitation.expires_at + 0.01,
        ):
            response = client.post(
                reverse("direct_invite_accept", kwargs={"token": invitation.token})
            )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(room_manager.rooms)

    def test_offline_or_busy_friends_do_not_receive_direct_game_invites(self):
        inviter = User.objects.create_user(username="inviter", password="pass")
        offline_friend = User.objects.create_user(username="offline", password="pass")
        busy_friend = User.objects.create_user(username="busy", password="pass")
        Friendship.objects.create(user_a=inviter, user_b=offline_friend)
        Friendship.objects.create(user_a=inviter, user_b=busy_friend)
        self.make_online(inviter)
        presence_registry.connect(
            busy_friend.pk, f"game-channel-{busy_friend.pk}", is_game=True, in_game=True
        )
        room_manager.create_direct_game(
            f"user-{busy_friend.pk}", busy_friend.username, "another-player", "Autre"
        )
        client = type(self.client)()
        client.force_login(inviter)
        with patch("cards.views.notify_user") as notify:
            response = client.post(
                reverse("direct_invite_send"),
                {
                    "friend_ids": [
                        str(offline_friend.pk),
                        str(busy_friend.pk),
                    ]
                },
            )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(direct_invitations.invitations)
        notify.assert_called_once()
        self.assertEqual(notify.call_args.args[0], busy_friend.pk)
        self.assertEqual(
            notify.call_args.args[1]["event"], "direct_invite_busy"
        )

    def test_declined_invitation_cannot_start_a_game(self):
        inviter = User.objects.create_user(username="inviter", password="pass")
        invitee = User.objects.create_user(username="invitee", password="pass")
        Friendship.objects.create(user_a=inviter, user_b=invitee)
        self.make_online(inviter)
        self.make_online(invitee)
        invitation = direct_invitations.create(
            inviter.pk, inviter.username, {invitee.pk}
        )
        client = type(self.client)()
        client.force_login(invitee)
        response = client.post(
            reverse("direct_invite_decline", kwargs={"token": invitation.token})
        )
        self.assertEqual(response.status_code, 302)
        response = client.post(
            reverse("direct_invite_accept", kwargs={"token": invitation.token})
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(room_manager.rooms)

    def test_only_site_administrators_can_open_management_and_observer(self):
        owner = User.objects.create_superuser(
            username="owner", email="owner@example.test", password="Test-password-123!"
        )
        ordinary_user = User.objects.create_user(username="player", password="pass")
        room = room_manager.create_direct_game(
            f"user-{owner.pk}", owner.username, "guest", "Guest"
        )
        room.game.hands[0] = [Card("private-card", "red", "skip")]

        owner_client = type(self.client)()
        owner_client.force_login(owner)
        dashboard_page = owner_client.get(reverse("admin_dashboard"))
        self.assertEqual(dashboard_page.status_code, 200)
        self.assertContains(dashboard_page, "Administrateurs")
        dashboard_response = owner_client.get(reverse("admin_live_data"))
        self.assertEqual(dashboard_response.status_code, 200)
        self.assertNotIn("private-card", dashboard_response.content.decode())
        observer_response = owner_client.get(
            reverse("admin_observe_game", kwargs={"code": room.code})
        )
        self.assertEqual(observer_response.status_code, 200)
        self.assertContains(observer_response, "Passer")
        self.assertContains(observer_response, "LECTURE SEULE")
        observer_data = owner_client.get(
            reverse("admin_observe_game_data", kwargs={"code": room.code})
        )
        self.assertEqual(observer_data.status_code, 200)
        self.assertContains(observer_data, "Passer")

        player_client = type(self.client)()
        player_client.force_login(ordinary_user)
        self.assertEqual(
            player_client.get(reverse("admin_dashboard")).status_code, 403
        )
        self.assertEqual(
            player_client.get(
                reverse("admin_observe_game", kwargs={"code": room.code})
            ).status_code,
            403,
        )
        self.assertEqual(
            player_client.get(
                reverse("admin_observe_game_data", kwargs={"code": room.code})
            ).status_code,
            403,
        )

    def test_terms_explain_read_only_admin_observation(self):
        response = self.client.get(reverse("terms"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "observées en lecture seule")
        self.assertContains(response, "mains des joueurs")

    def test_owner_can_add_and_remove_admin_but_admin_cannot_remove_owner(self):
        owner = User.objects.create_superuser(
            username="owner", email="owner@example.test", password="Test-password-123!"
        )
        target = User.objects.create_user(username="moderator", password="pass")
        owner_client = type(self.client)()
        owner_client.force_login(owner)
        response = owner_client.post(reverse("admin_add"), {"username": target.username})
        self.assertEqual(response.status_code, 302)
        administrator = SiteAdministrator.objects.get(user=target)
        self.assertEqual(administrator.role, SiteAdministrator.Role.ADMIN)
        self.assertTrue(
            AdminActionLog.objects.filter(
                actor=owner, target_user=target, action=AdminActionLog.Action.ADDED
            ).exists()
        )

        admin_client = type(self.client)()
        admin_client.force_login(target)
        self.assertEqual(
            admin_client.post(
                reverse("admin_remove", kwargs={"user_id": owner.pk})
            ).status_code,
            403,
        )

        response = owner_client.post(
            reverse("admin_remove", kwargs={"user_id": target.pk})
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(SiteAdministrator.objects.filter(user=target).exists())
        self.assertTrue(
            AdminActionLog.objects.filter(
                actor=owner, target_user=target, action=AdminActionLog.Action.REMOVED
            ).exists()
        )
