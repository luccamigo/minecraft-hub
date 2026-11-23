import secrets
import time
from dataclasses import dataclass


@dataclass
class SessionRecord:
    crafty_token: str
    username: str
    expires_at: float


class SessionStore:
    def __init__(self, ttl_seconds: int = 28800) -> None:
        self._ttl = ttl_seconds
        self._sessions: dict[str, SessionRecord] = {}

    def create(self, crafty_token: str, username: str) -> str:
        session_id = secrets.token_urlsafe(32)
        self._sessions[session_id] = SessionRecord(
            crafty_token=crafty_token,
            username=username,
            expires_at=time.time() + self._ttl,
        )
        return session_id

    def get(self, session_id: str | None) -> SessionRecord | None:
        if not session_id:
            return None
        record = self._sessions.get(session_id)
        if not record:
            return None
        if time.time() >= record.expires_at:
            self._sessions.pop(session_id, None)
            return None
        return record

    def delete(self, session_id: str | None) -> None:
        if session_id:
            self._sessions.pop(session_id, None)
