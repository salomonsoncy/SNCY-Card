from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from cards.presence import presence_registry
from cards.realtime import broadcast_presence, friend_ids, user_group


class PresenceConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope["user"]
        if not user.is_authenticated:
            await self.close(code=4401)
            return

        self.user_id = user.pk
        self.group_name = user_group(self.user_id)
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        old_status = presence_registry.connect(
            self.user_id, self.channel_name, is_game=False
        )
        await self.accept()
        if old_status != presence_registry.status(self.user_id):
            await broadcast_presence(self.user_id)

        ids = await database_sync_to_async(friend_ids)(self.user_id)
        await self.send_json(
            {
                "type": "presence.init",
                "friends": [
                    {"user_id": friend_id, "status": presence_registry.status(friend_id)}
                    for friend_id in ids
                ],
            }
        )

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            old_status = presence_registry.disconnect(self.user_id, self.channel_name)
            await self.channel_layer.group_discard(self.group_name, self.channel_name)
            if old_status != presence_registry.status(self.user_id):
                await broadcast_presence(self.user_id)

    async def presence_update(self, event):
        await self.send_json(
            {
                "type": "presence",
                "user_id": event["user_id"],
                "status": event["status"],
            }
        )

    async def direct_notification(self, event):
        await self.send_json({"type": "notification", **event["payload"]})
