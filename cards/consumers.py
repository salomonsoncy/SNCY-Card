import asyncio
import random

from channels.generic.websocket import AsyncJsonWebsocketConsumer

from cards.engine import choose_ai_move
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
        room_manager.prepare_ai_turn(room)
        self.group_name = f"room_{room.code}"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        room_manager.reconnect(self.code, self.player_id)
        await self.accept()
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
