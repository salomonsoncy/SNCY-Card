import asyncio
from unittest.mock import patch

from channels.testing import WebsocketCommunicator
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import (
    Client,
    SimpleTestCase,
    TestCase,
    TransactionTestCase,
    override_settings,
)
from django.urls import reverse
from django.utils import timezone

from cards.models import FriendRequest, Friendship, LoginAttempt, UserBlock
from cards.presence import PresenceRegistry, presence_registry
from cards.rooms import room_manager
from sncy.asgi import application


User = get_user_model()
VALID_PASSWORD = "mango-umbrella-planet-57"


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AccountFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="PlayerOne", password=VALID_PASSWORD
        )

    def test_registration_hashes_password_and_email_is_optional(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "NewPlayer",
                "email": "",
                "password1": VALID_PASSWORD,
                "password2": VALID_PASSWORD,
            },
        )
        self.assertRedirects(response, reverse("login"))
        user = User.objects.get(username="NewPlayer")
        self.assertEqual(user.email, "")
        self.assertNotEqual(user.password, VALID_PASSWORD)
        self.assertTrue(user.check_password(VALID_PASSWORD))

    def test_registration_rejects_short_password_and_duplicate_pseudo(self):
        data = {
            "username": "PlayerTwo",
            "email": "",
            "password1": "short",
            "password2": "short",
        }
        response = self.client.post(reverse("register"), data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="PlayerTwo").exists())

        data.update(
            {
                "username": "playerone",
                "password1": VALID_PASSWORD,
                "password2": VALID_PASSWORD,
            }
        )
        response = self.client.post(reverse("register"), data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.filter(username__iexact="playerone").count(), 1)

    def test_registration_checks_password_similarity_to_submitted_username(self):
        username = "mango-umbrella-planet-57"
        response = self.client.post(
            reverse("register"),
            {
                "username": username,
                "email": "",
                "password1": username,
                "password2": username,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username=username).exists())
        self.assertContains(response, "trop semblable")

    def test_login_remember_option_controls_session_lifetime(self):
        response = self.client.post(
            reverse("login"),
            {
                "username": self.user.username,
                "password": VALID_PASSWORD,
                "remember": "on",
            },
        )
        self.assertRedirects(response, reverse("profile"))
        self.assertAlmostEqual(
            self.client.session.get_expiry_age(),
            60 * 60 * 24 * 30,
            delta=2,
        )
        self.assertFalse(self.client.session.get_expire_at_browser_close())

        browser_session = Client()
        response = browser_session.post(
            reverse("login"),
            {"username": self.user.username, "password": VALID_PASSWORD},
        )
        self.assertRedirects(response, reverse("profile"))
        self.assertTrue(browser_session.session.get_expire_at_browser_close())

    def test_five_failed_logins_temporarily_block_further_attempts(self):
        data = {"username": self.user.username, "password": "wrong-password"}
        for _ in range(5):
            response = self.client.post(reverse("login"), data)
        self.assertEqual(response.status_code, 429)
        record = LoginAttempt.objects.get(username_key="playerone")
        self.assertEqual(record.failed_attempts, 5)
        self.assertGreater(record.locked_until, timezone.now())

        response = self.client.post(
            reverse("login"),
            {"username": self.user.username, "password": VALID_PASSWORD},
        )
        self.assertEqual(response.status_code, 429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_online_room_requires_login_but_solo_ai_does_not(self):
        response = self.client.post(reverse("create_room"))
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('create_room')}")

        response = self.client.post(reverse("play_ai"), {"name": "Invité"})
        self.assertEqual(response.status_code, 302)
        self.assertIn("/rooms/", response["Location"])


class RegistrationPasswordValidationTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_registration_renders_password_rules_confirmation_and_toggle(self):
        response = self.client.get(reverse("register"))
        self.assertContains(response, "Au moins 12 caractères.")
        self.assertContains(response, "Ne pas être uniquement composé de chiffres.")
        self.assertContains(
            response,
            "Être différent du pseudo et ne pas être trop proche du pseudo ou de l’adresse e-mail.",
        )
        self.assertContains(response, "Ne pas être un mot de passe trop courant.")
        self.assertContains(response, 'id="password-match"')
        self.assertContains(response, 'id="toggle-password-visibility"')
        self.assertContains(response, 'id="register-submit"')
        self.assertContains(response, 'disabled>Créer mon compte</button>')
        self.assertContains(response, "cards/password-validation.js")

    def test_password_endpoint_uses_django_validators_without_echoing_password(self):
        password = "mango-umbrella-planet-57"
        response = self.client.post(
            reverse("password_validation"),
            {"username": "NewPlayer", "password": password},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"similar": True, "common": True})
        self.assertNotIn(password, response.content.decode())
        self.assertFalse(User.objects.filter(username="NewPlayer").exists())

        similar_response = self.client.post(
            reverse("password_validation"),
            {"username": "NewPlayer", "password": "NewPlayer"},
        )
        self.assertFalse(similar_response.json()["similar"])

        common_response = self.client.post(
            reverse("password_validation"),
            {"username": "DifferentPlayer", "password": "password"},
        )
        self.assertFalse(common_response.json()["common"])

        email_similar_response = self.client.post(
            reverse("password_validation"),
            {
                "username": "DifferentPlayer",
                "email": "mango-umbrella-planet-57@example.com",
                "password": password,
            },
        )
        self.assertFalse(email_similar_response.json()["similar"])

    def test_password_endpoint_limits_requests_per_ip(self):
        payload = {"username": "NewPlayer", "password": VALID_PASSWORD}
        with patch("cards.views.PASSWORD_CHECK_RATE_LIMIT", 1):
            first = self.client.post(reverse("password_validation"), payload)
            second = self.client.post(reverse("password_validation"), payload)

            other_ip = Client(REMOTE_ADDR="192.0.2.10")
            from_other_ip = other_ip.post(reverse("password_validation"), payload)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)
        self.assertEqual(from_other_ip.status_code, 200)
        self.assertNotIn(VALID_PASSWORD, second.content.decode())


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class FriendFlowTests(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user(
            username="Alice", password=VALID_PASSWORD
        )
        self.bob = User.objects.create_user(username="Bob", password=VALID_PASSWORD)
        self.charlie = User.objects.create_user(
            username="Charlie", password=VALID_PASSWORD
        )
        self.alice_client = Client(HTTP_HOST="localhost")
        self.bob_client = Client(HTTP_HOST="localhost")
        self.alice_client.force_login(self.alice)
        self.bob_client.force_login(self.bob)

    def test_exact_pseudo_search_and_complete_friend_request_lifecycle(self):
        response = self.alice_client.get(
            reverse("friends"), {"username": self.bob.username}
        )
        self.assertContains(response, 'value="Bob"')
        self.assertNotContains(response, 'value="Charlie"')

        self.alice_client.post(
            reverse("friend_request_send"), {"username": self.bob.username}
        )
        request = FriendRequest.objects.get(sender=self.alice, receiver=self.bob)
        self.assertEqual(request.status, FriendRequest.Status.PENDING)

        self.bob_client.post(
            reverse("friend_request_decline", args=(request.pk,))
        )
        request.refresh_from_db()
        self.assertEqual(request.status, FriendRequest.Status.DECLINED)

        self.alice_client.post(
            reverse("friend_request_send"), {"username": self.bob.username}
        )
        request = FriendRequest.objects.get(
            sender=self.alice,
            receiver=self.bob,
            status=FriendRequest.Status.PENDING,
        )
        self.alice_client.post(
            reverse("friend_request_cancel", args=(request.pk,))
        )
        request.refresh_from_db()
        self.assertEqual(request.status, FriendRequest.Status.CANCELLED)

        self.alice_client.post(
            reverse("friend_request_send"), {"username": self.bob.username}
        )
        request = FriendRequest.objects.get(
            sender=self.alice,
            receiver=self.bob,
            status=FriendRequest.Status.PENDING,
        )
        self.bob_client.post(
            reverse("friend_request_accept", args=(request.pk,))
        )
        request.refresh_from_db()
        self.assertEqual(request.status, FriendRequest.Status.ACCEPTED)
        self.assertTrue(
            Friendship.objects.filter(user_a=self.alice, user_b=self.bob).exists()
        )

        self.alice_client.post(reverse("friend_remove", args=(self.bob.pk,)))
        self.assertFalse(Friendship.objects.exists())

    def test_blocking_removes_relationship_and_prevents_new_requests(self):
        Friendship.objects.create(user_a=self.alice, user_b=self.bob)
        self.alice_client.post(reverse("friend_block", args=(self.bob.pk,)))
        self.assertTrue(UserBlock.objects.filter(blocker=self.alice, blocked=self.bob).exists())
        self.assertFalse(Friendship.objects.exists())

        self.bob_client.post(
            reverse("friend_request_send"), {"username": self.alice.username}
        )
        self.assertFalse(
            FriendRequest.objects.filter(
                sender=self.bob,
                receiver=self.alice,
                status=FriendRequest.Status.PENDING,
            ).exists()
        )

        self.alice_client.post(reverse("friend_unblock", args=(self.bob.pk,)))
        self.assertFalse(UserBlock.objects.exists())


class PresenceRegistryTests(SimpleTestCase):
    def test_presence_tracks_multiple_websockets_and_game_state(self):
        registry = PresenceRegistry()
        registry.connect(1, "presence", is_game=False)
        self.assertEqual(registry.status(1), "online")
        registry.connect(1, "game", is_game=True, in_game=True)
        self.assertEqual(registry.status(1), "in_game")
        registry.disconnect(1, "game")
        self.assertEqual(registry.status(1), "online")
        registry.disconnect(1, "presence")
        self.assertEqual(registry.status(1), "offline")


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PresenceWebSocketTests(TransactionTestCase):
    def setUp(self):
        self.alice = User.objects.create_user(
            username="Alice", password=VALID_PASSWORD
        )
        self.bob = User.objects.create_user(username="Bob", password=VALID_PASSWORD)
        self.charlie = User.objects.create_user(
            username="Charlie", password=VALID_PASSWORD
        )
        Friendship.objects.create(user_a=self.alice, user_b=self.bob)
        self.alice_client = Client(HTTP_HOST="localhost")
        self.bob_client = Client(HTTP_HOST="localhost")
        self.charlie_client = Client(HTTP_HOST="localhost")
        self.alice_client.force_login(self.alice)
        self.bob_client.force_login(self.bob)
        self.charlie_client.force_login(self.charlie)
        self.alice_headers = self._headers_for(self.alice_client)
        self.bob_headers = self._headers_for(self.bob_client)
        self.charlie_headers = self._headers_for(self.charlie_client)
        self.addCleanup(presence_registry.connections.clear)
        self.addCleanup(room_manager.rooms.clear)

    @staticmethod
    def _headers_for(client):
        cookie = client.cookies["sessionid"].value
        return [
            (b"cookie", f"sessionid={cookie}".encode()),
            (b"origin", b"http://localhost"),
        ]

    def test_friends_receive_live_online_and_offline_updates(self):
        async def run():
            alice = WebsocketCommunicator(
                application, "/ws/presence/", headers=self.alice_headers
            )
            bob = WebsocketCommunicator(
                application, "/ws/presence/", headers=self.bob_headers
            )
            self.assertTrue((await alice.connect())[0])
            alice_init = await alice.receive_json_from()
            self.assertEqual(alice_init["type"], "presence.init")
            self.assertEqual(alice_init["friends"][0]["status"], "offline")

            self.assertTrue((await bob.connect())[0])
            bob_init = await bob.receive_json_from()
            self.assertEqual(bob_init["type"], "presence.init")
            self.assertEqual(bob_init["friends"][0]["status"], "online")
            online = await alice.receive_json_from()
            self.assertEqual(online, {
                "type": "presence",
                "user_id": self.bob.pk,
                "status": "online",
            })

            await bob.disconnect()
            offline = await alice.receive_json_from()
            self.assertEqual(offline["user_id"], self.bob.pk)
            self.assertEqual(offline["status"], "offline")
            await alice.disconnect()

        asyncio.run(run())

    def test_incoming_friend_request_is_sent_over_presence_websocket(self):
        async def run():
            receiver = WebsocketCommunicator(
                application, "/ws/presence/", headers=self.charlie_headers
            )
            self.assertTrue((await receiver.connect())[0])
            await receiver.receive_json_from()

            await sync_to_async(
                self.alice_client.post, thread_sensitive=True
            )(reverse("friend_request_send"), {"username": self.charlie.username})
            notification = await receiver.receive_json_from()
            self.assertEqual(notification["type"], "notification")
            self.assertEqual(notification["event"], "friend_request")
            self.assertEqual(notification["username"], self.alice.username)
            await receiver.disconnect()

        asyncio.run(run())

    def test_online_room_start_changes_friends_presence_to_in_game(self):
        async def run():
            room_response = await sync_to_async(
                self.alice_client.post, thread_sensitive=True
            )(reverse("create_room"))
            code = room_response["Location"].strip("/").split("/")[-1]
            await sync_to_async(
                self.bob_client.post, thread_sensitive=True
            )(reverse("join_room"), {"code": code})

            alice_presence = WebsocketCommunicator(
                application, "/ws/presence/", headers=self.alice_headers
            )
            bob_presence = WebsocketCommunicator(
                application, "/ws/presence/", headers=self.bob_headers
            )
            alice_game = WebsocketCommunicator(
                application,
                f"/ws/rooms/{code}/",
                headers=self._headers_for(self.alice_client),
            )
            bob_game = WebsocketCommunicator(
                application,
                f"/ws/rooms/{code}/",
                headers=self._headers_for(self.bob_client),
            )
            self.assertTrue((await alice_presence.connect())[0])
            await alice_presence.receive_json_from()
            self.assertTrue((await bob_presence.connect())[0])
            await bob_presence.receive_json_from()
            await alice_presence.receive_json_from()

            alice_connected = await alice_game.connect()
            self.assertTrue(alice_connected[0], alice_connected)
            bob_connected = await bob_game.connect()
            self.assertTrue(bob_connected[0], bob_connected)
            await alice_game.receive_json_from()
            await bob_game.receive_json_from()
            await alice_game.send_json_to({"action": "start"})

            alice_update = await alice_presence.receive_json_from()
            bob_update = await bob_presence.receive_json_from()
            self.assertEqual(alice_update["status"], "in_game")
            self.assertEqual(alice_update["user_id"], self.bob.pk)
            self.assertEqual(bob_update["status"], "in_game")
            self.assertEqual(bob_update["user_id"], self.alice.pk)

            await alice_game.disconnect()
            await bob_game.disconnect()
            await alice_presence.disconnect()
            await bob_presence.disconnect()

        asyncio.run(run())

    def test_presence_websocket_rejects_anonymous_users(self):
        async def run():
            communicator = WebsocketCommunicator(
                application,
                "/ws/presence/",
                headers=[(b"origin", b"http://localhost")],
            )
            connected, close_code = await communicator.connect()
            self.assertFalse(connected)
            self.assertEqual(close_code, 4401)

        asyncio.run(run())
