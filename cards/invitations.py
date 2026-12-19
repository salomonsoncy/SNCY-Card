from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field
from threading import RLock


INVITATION_TTL = 60


@dataclass
class DirectInvitation:
    token: str
    inviter_id: int
    inviter_name: str
    recipient_ids: set[int] = field(default_factory=set)
    expires_at: float = 0
    status: str = "pending"


class DirectInvitationRegistry:
    def __init__(self) -> None:
        self.invitations: dict[str, DirectInvitation] = {}
        self.lock = RLock()

    def create(
        self, inviter_id: int, inviter_name: str, recipient_ids: set[int]
    ) -> DirectInvitation:
        now = time.monotonic()
        with self.lock:
            self._remove_expired(now)
            invitation = DirectInvitation(
                token=secrets.token_urlsafe(18),
                inviter_id=inviter_id,
                inviter_name=inviter_name,
                recipient_ids=set(recipient_ids),
                expires_at=now + INVITATION_TTL,
            )
            self.invitations[invitation.token] = invitation
            return invitation

    def accept(self, token: str, recipient_id: int) -> DirectInvitation:
        with self.lock:
            invitation = self._get_pending(token, recipient_id)
            invitation.status = "accepted"
            return invitation

    def pending(self, token: str, recipient_id: int) -> DirectInvitation:
        with self.lock:
            return self._get_pending(token, recipient_id)

    def decline(self, token: str, recipient_id: int) -> DirectInvitation:
        with self.lock:
            invitation = self._get_pending(token, recipient_id)
            invitation.recipient_ids.discard(recipient_id)
            if not invitation.recipient_ids:
                invitation.status = "declined"
            return invitation

    def _get_pending(self, token: str, recipient_id: int) -> DirectInvitation:
        invitation = self.invitations.get(token)
        if invitation is None or invitation.expires_at <= time.monotonic():
            if invitation is not None:
                invitation.status = "expired"
            raise ValueError("Cette invitation a expiré.")
        if invitation.status != "pending":
            raise ValueError("Cette invitation n'est plus disponible.")
        if recipient_id not in invitation.recipient_ids:
            raise ValueError("Cette invitation ne vous est pas destinée.")
        return invitation

    def _remove_expired(self, now: float) -> None:
        for token, invitation in tuple(self.invitations.items()):
            if invitation.expires_at <= now or invitation.status != "pending":
                self.invitations.pop(token, None)


direct_invitations = DirectInvitationRegistry()
