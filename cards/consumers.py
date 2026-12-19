import asyncio
import random

from channels.generic.websocket import AsyncJsonWebsocketConsumer

from cards.engine import choose_ai_move
from cards.presence import presence_registry
from cards.realtime import broadcast_presence
from cards.rooms import room_manager


class GameConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        self.code = self.scope["url_route"]["kwargs"]["code"].upper()
        self.player_id = self.scope["session"].get("sncy_player_id")
        try:
            room, _ = room_manager.get_for_player(self.code, self.player_id or "")
        except ValueError:
            await self.close(code=4404)
            return
        user = self.scope["user"]
        if not room.is_ai_game and not user.is_authenticated:
            await self.close(code=4401)
            return
        self.user_id = user.pk if user.is_authenticated else None
        old_presence = None
        if self.user_id is not None:
            old_presence = presence_registry.connect(
                self.user_id,
                self.channel_name,
                is_game=True,
                in_game=room.game is not None and not room.game.round_over,
            )
        room_manager.prepare_ai_turn(room)
        self.group_name = f"room_{room.code}"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        room_manager.reconnect(self.code, self.player_id)
        await self.accept()
        if (
            self.user_id is not None
            and old_presence != presence_registry.status(self.user_id)
        ):
            await broadcast_presence(self.user_id)
        await self.send_state()
        await self.channel_layer.group_send(self.group_name, {"type": "state.refresh"})

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            room, _ = room_manager.get_for_player(self.code, self.player_id)
            if room.is_ai_game:
                room.ai_turn_pending = False
                room.ai_turn_id = None
            room_manager.mark_disconnected(self.code, self.player_id)
            await self.channel_layer.group_discard(self.group_name, self.channel_name)
            asyncio.create_task(self._expire_disconnected_player())
            if self.user_id is not None:
                old_presence = presence_registry.disconnect(
                    self.user_id, self.channel_name
                )
                if old_presence != presence_registry.status(self.user_id):
                    await broadcast_presence(self.user_id)

    async def receive_json(self, content, **kwargs):
        try:
            room, player_index = room_manager.get_for_player(self.code, self.player_id)
            action = content.get("action")
            game = room.game
            if action == "continue_ai":
                if (
                    not room.is_ai_game
                    or not room.ai_turn_pending
                    or content.get("turn_id") != room.ai_turn_id
                    or self.player_id != room.host_id
                ):
                    raise ValueError("Le tour de l'IA n'est pas prêt.")
                room.ai_turn_pending = False
                room.ai_turn_id = None
                self._play_ai_turn(room)
                room_manager.prepare_ai_turn(room)
            elif room.ai_turn_pending and action != "announce_uno":
                raise ValueError("Attendez la fin du tour de l'IA.")
            elif action == "start":
                room_manager.start(room, self.player_id)
            elif game is None:
                raise ValueError("La partie n'a pas encore commencé.")
            elif action == "play":
                game.play(player_index, content.get("card_id", ""), content.get("color"))
            elif action == "draw":
                game.draw(player_index)
            elif action == "pass":
                game.pass_turn(player_index)
            elif action == "challenge":
                game.challenge_wild4(player_index)
            elif action == "accept":
                game.accept_wild4(player_index)
            elif action == "call_uno":
                game.call_uno(player_index)
            elif action == "announce_uno":
                game.announce_uno(player_index)
            elif action == "new_round":
                if self.player_id != room.host_id:
                    raise ValueError("Seul l'hôte peut lancer la manche suivante.")
                game.new_round()
                room.deal_animation_seen.clear()
                room_manager.prepare_ai_turn(room)
            else:
                raise ValueError("Action inconnue.")
            if action not in ("continue_ai", "announce_uno") and room.is_ai_game and room.game:
                room_manager.prepare_ai_turn(room)
            await self._update_game_presence(room)
            await self.channel_layer.group_send(self.group_name, {"type": "state.refresh"})
        except (ValueError, KeyError, TypeError) as exc:
            await self.send_json({"type": "error", "message": str(exc)})

    async def state_refresh(self, event):
        await self.send_state()

    async def send_state(self):
        try:
            room, player_index = room_manager.get_for_player(self.code, self.player_id)
            await self.send_json({"type": "state", "data": room_manager.public_view(room, player_index)})
        except ValueError:
            await self.send_json({"type": "error", "message": "Votre connexion à la salle a expiré."})
            await self.close(code=4404)

    async def _update_game_presence(self, room):
        in_game = room.game is not None and not room.game.round_over
        for player in room.players:
            if not player.id.startswith("user-"):
                continue
            try:
                user_id = int(player.id.removeprefix("user-"))
            except ValueError:
                continue
            old_status = presence_registry.set_game_status(user_id, in_game)
            if old_status != presence_registry.status(user_id):
                await broadcast_presence(user_id)

    def _play_ai_turn(self, room):
        game = room.game
        if not game or game.round_over or not room.players[game.current].is_ai:
            return
        player = game.current
        if game.challenge:
            if random.random() < 0.3:
                game.challenge_wild4(player)
            else:
                game.accept_wild4(player)
            return
        card, color = choose_ai_move(game, player)
        if card is None:
            card = game.draw(player)
            if game.draw_offer:
                color = game._choose_color(player) if card.kind in ("wild", "wild4", "shuffle") else None
                game.play(player, card.id, color)
                self._announce_ai_snc_y(room, player)
            return
        game.play(player, card.id, color)
        self._announce_ai_snc_y(room, player)

    @staticmethod
    def _announce_ai_snc_y(room, player):
        if room.players[player].is_ai and room.game.uno_pending == player:
            room.game.announce_uno(player)

    async def _expire_disconnected_player(self):
        await asyncio.sleep(60)
        removed = room_manager.expire_player(self.code, self.player_id)
        if removed and hasattr(self, "group_name"):
            await self.channel_layer.group_send(self.group_name, {"type": "state.refresh"})
