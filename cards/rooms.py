from __future__ import annotations

import secrets
import time
import uuid
from dataclasses import dataclass, field

from cards.engine import GameState


CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
DISCONNECT_GRACE = 60


@dataclass
class Player:
    id: str
    name: str
    connected: bool = True
    disconnected_at: float | None = None
    is_ai: bool = False


@dataclass
class Room:
    code: str
    host_id: str
    players: list[Player] = field(default_factory=list)
    game: GameState | None = None
    is_ai_game: bool = False
    deal_animation_seen: set[str] = field(default_factory=set)
    ai_turn_pending: bool = False
    ai_turn_id: str | None = None


class RoomManager:
    def __init__(self) -> None:
        self.rooms: dict[str, Room] = {}

    def create(self, player_id: str, name: str) -> Room:
        code = self._new_code()
        room = Room(code, player_id, [Player(player_id, name)])
        self.rooms[code] = room
        return room

    def create_ai_game(self, player_id: str, name: str) -> Room:
        room = self.create(player_id, name)
        room.is_ai_game = True
        room.players.append(Player(f"ai-{uuid.uuid4().hex}", "NOKI Bot", is_ai=True))
        room.game = GameState([player.name for player in room.players])
        self.prepare_ai_turn(room)
        return room

    def create_direct_game(
        self, host_id: str, host_name: str, guest_id: str, guest_name: str
    ) -> Room:
        room = self.create(host_id, host_name)
        self.join(room.code, guest_id, guest_name)
        self.start(room, host_id)
        return room

    def has_active_game(self, player_id: str) -> bool:
        return any(
            room.game is not None
            and not room.game.round_over
            and any(player.id == player_id for player in room.players)
            for room in self.rooms.values()
        )

    def join(self, code: str, player_id: str, name: str) -> Room:
        room = self.rooms.get(code.upper())
        if room is None:
            raise ValueError("Salle introuvable. Vérifiez le code.")
        if room.game is not None:
            raise ValueError("Cette partie a déjà commencé.")
        if any(player.id == player_id for player in room.players):
            return room
        if len(room.players) >= 8:
            raise ValueError("Cette salle est complète (8 joueurs maximum).")
        room.players.append(Player(player_id, name))
        return room

    def start(self, room: Room, player_id: str) -> None:
        if room.host_id != player_id:
            raise ValueError("Seul l'hôte peut lancer la partie.")
        if room.game is not None:
            raise ValueError("La partie a déjà commencé.")
        if len(room.players) < 2:
            raise ValueError("Il faut au moins 2 joueurs.")
        room.game = GameState([player.name for player in room.players])
        room.deal_animation_seen.clear()
        self.prepare_ai_turn(room)

    @staticmethod
    def prepare_ai_turn(room: Room) -> None:
        if room.is_ai_game and room.game and not room.game.round_over and room.players[room.game.current].is_ai:
            room.ai_turn_pending = True
            room.ai_turn_id = uuid.uuid4().hex
        else:
            room.ai_turn_pending = False
            room.ai_turn_id = None

    def get_for_player(self, code: str, player_id: str) -> tuple[Room, int]:
        room = self.rooms.get(code.upper())
        if room is None:
            raise ValueError("Salle introuvable.")
        for index, player in enumerate(room.players):
            if player.id == player_id:
                return room, index
        raise ValueError("Vous ne faites pas partie de cette salle.")

    def mark_disconnected(self, code: str, player_id: str) -> None:
        room = self.rooms.get(code.upper())
        if room:
            for player in room.players:
                if player.id == player_id:
                    player.connected = False
                    player.disconnected_at = time.monotonic()
                    break

    def reconnect(self, code: str, player_id: str) -> None:
        room, _ = self.get_for_player(code, player_id)
        for player in room.players:
            if player.id == player_id:
                player.connected = True
                player.disconnected_at = None
                break

    def expire_player(self, code: str, player_id: str) -> bool:
        room = self.rooms.get(code.upper())
        if room is None:
            return False
        index = next((i for i, player in enumerate(room.players) if player.id == player_id), None)
        if index is None:
            return False
        player = room.players[index]
        if player.connected or player.disconnected_at is None:
            return False
        if time.monotonic() - player.disconnected_at < DISCONNECT_GRACE:
            return False
        if room.game:
            game = room.game
            returned = game.hands.pop(index)
            game.rng.shuffle(returned)
            game.draw_pile.extend(returned)
            game.rng.shuffle(game.draw_pile)
            game.names.pop(index)
            game.scores.pop(index)
            if index < game.current:
                game.current -= 1
            elif index == game.current:
                game.current %= max(1, len(game.names))
            if game.challenge:
                if index in (game.challenge["actor"], game.challenge["target"]):
                    game.challenge = None
                    game.pending_winner = None
                else:
                    for key in ("actor", "target"):
                        if game.challenge[key] > index:
                            game.challenge[key] -= 1
            if game.uno_pending == index:
                game.uno_pending = None
            elif game.uno_pending is not None and game.uno_pending > index:
                game.uno_pending -= 1
            if game.winner == index:
                game.winner = None
            elif game.winner is not None and game.winner > index:
                game.winner -= 1
            if len(room.players) - 1 < 2:
                game.round_over = True
                game.winner = None
                game.history.append("La partie s'arrête : il reste moins de 2 joueurs.")
        room.players.pop(index)
        if room.host_id == player_id and room.players:
            room.host_id = room.players[0].id
        if not room.players:
            self.rooms.pop(room.code, None)
        return True

    def public_view(self, room: Room, player_index: int) -> dict:
        player = room.players[player_index]
        if room.game is None:
            return {
                "status": "lobby",
                "code": room.code,
                "host": player.id == room.host_id,
                "players": [
                    {"name": item.name, "connected": item.connected, "is_you": item.id == player.id}
                    for item in room.players
                ],
                "can_start": player.id == room.host_id and len(room.players) >= 2,
                "is_ai_game": room.is_ai_game,
            }
        state = room.game.player_view(player_index)
        state["deal_animation"] = player.id not in room.deal_animation_seen
        room.deal_animation_seen.add(player.id)
        state.update(
            {
                "status": "game",
                "code": room.code,
                "is_host": player.id == room.host_id,
                "ai_turn_pending": room.ai_turn_pending,
                "ai_turn_id": room.ai_turn_id if room.ai_turn_pending and player.id == room.host_id else None,
            }
        )
        return state

    def _new_code(self) -> str:
        for _ in range(100):
            code = "".join(secrets.choice(CODE_CHARS) for _ in range(6))
            if code not in self.rooms:
                return code
        raise RuntimeError("Impossible de générer un code de salle.")


room_manager = RoomManager()
