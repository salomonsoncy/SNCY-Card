from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from django.db.models import Q

from cards.models import Friendship
from cards.presence import presence_registry


def user_group(user_id: int) -> str:
    return f"user_{user_id}"


def friend_ids(user_id: int) -> list[int]:
    friendships = Friendship.objects.filter(Q(user_a_id=user_id) | Q(user_b_id=user_id))
    result = []
    for friendship in friendships:
        result.append(
            friendship.user_b_id if friendship.user_a_id == user_id else friendship.user_a_id
        )
    return result


async def broadcast_presence(user_id: int) -> None:
    channel_layer = get_channel_layer()
    status = presence_registry.status(user_id)
    for friend_id in await database_sync_to_async(friend_ids)(user_id):
        await channel_layer.group_send(
            user_group(friend_id),
            {
                "type": "presence.update",
                "user_id": user_id,
                "status": status,
            },
        )


def broadcast_presence_to_user(user_id: int, recipient_id: int) -> None:
    async_to_sync(get_channel_layer().group_send)(
        user_group(recipient_id),
        {
            "type": "presence.update",
            "user_id": user_id,
            "status": presence_registry.status(user_id),
        },
    )


def notify_user(user_id: int, payload: dict) -> None:
    channel_layer = get_channel_layer()
    async_to_sync(channel_layer.group_send)(
        user_group(user_id),
        {"type": "direct.notification", "payload": payload},
    )
