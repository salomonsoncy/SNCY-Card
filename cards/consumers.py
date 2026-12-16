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
        self.group_name = f"room_{room.code}"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        room_manager.reconnect(self.code, self.player_id)
        await self.accept()
        await self.send_state()
        await self.channel_layer.group_send(self.group_name, {"type": "state.refresh"})

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            room_manager.mark_disconnected(self.code, self.player_id)
            await self.channel_layer.group_discard(self.group_name, self.channel_name)
            asyncio.create_task(self._expire_disconnected_player())

    async def receive_json(self, content, **kwargs):
        try:
            room, player_index = room_manager.get_for_player(self.code, self.player_id)
            action = content.get("action")
            game = room.game
            if action == "start":
                room_manager.start(room, self.player_id)
            elif game is None:
                raise ValueError("La partie n'a pas encore commencé.")
            elif action == "play":
                game.play(player_index, content.get("card_id", ""), content.get("color"), bool(content.get("declare_uno")))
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
            elif action == "new_round":
                if self.player_id != room.host_id:
                    raise ValueError("Seul l'hôte peut lancer la manche suivante.")
                game.new_round()
                room.deal_animation_seen.clear()
            else:
                raise ValueError("Action inconnue.")
            if room.is_ai_game and room.game:
                await self._play_ai_turns(room)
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

    async def _play_ai_turns(self, room):
        game = room.game
        while game and not game.round_over and room.players[game.current].is_ai:
            await asyncio.sleep(0.35)
            player = game.current
            if game.challenge:
                if random.random() < 0.3:
                    game.challenge_wild4(player)
                else:
                    game.accept_wild4(player)
                continue
            if game.draw_offer:
                card = game.draw_offer
                color = game._choose_color(player) if card.kind in ("wild", "wild4", "shuffle") else None
                game.play(player, card.id, color, declare_uno=len(game.hands[player]) == 2)
                continue
            card, color = choose_ai_move(game, player)
            if card is None:
                game.draw(player)
                if game.draw_offer:
                    card = game.draw_offer
                    color = game._choose_color(player) if card.kind in ("wild", "wild4", "shuffle") else None
                    game.play(player, card.id, color, declare_uno=len(game.hands[player]) == 2)
                continue
            game.play(player, card.id, color, declare_uno=len(game.hands[player]) == 2)

    async def _expire_disconnected_player(self):
        await asyncio.sleep(60)
        removed = room_manager.expire_player(self.code, self.player_id)
        if removed and hasattr(self, "group_name"):
            await self.channel_layer.group_send(self.group_name, {"type": "state.refresh"})
