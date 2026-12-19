from threading import RLock


class PresenceRegistry:
    def __init__(self):
        self.connections: dict[int, dict[str, dict[str, bool]]] = {}
        self.lock = RLock()

    def status(self, user_id: int) -> str:
        with self.lock:
            connections = self.connections.get(user_id, {})
            if not connections:
                return "offline"
            if any(connection["in_game"] for connection in connections.values()):
                return "in_game"
            return "online"

    def connect(
        self, user_id: int, channel_name: str, *, is_game: bool, in_game: bool = False
    ) -> str:
        with self.lock:
            old_status = self.status(user_id)
            self.connections.setdefault(user_id, {})[channel_name] = {
                "is_game": is_game,
                "in_game": is_game and in_game,
            }
            return old_status

    def disconnect(self, user_id: int, channel_name: str) -> str:
        with self.lock:
            old_status = self.status(user_id)
            connections = self.connections.get(user_id)
            if connections:
                connections.pop(channel_name, None)
                if not connections:
                    self.connections.pop(user_id, None)
            return old_status

    def set_game_status(self, user_id: int, in_game: bool) -> str:
        with self.lock:
            old_status = self.status(user_id)
            for connection in self.connections.get(user_id, {}).values():
                if connection["is_game"]:
                    connection["in_game"] = in_game
            return old_status

    def connected_user_ids(self) -> set[int]:
        with self.lock:
            return set(self.connections)


presence_registry = PresenceRegistry()
