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

    def prune_expired(self, now: float | None = None) -> None:
        current = now if now is not None else time.time()
        expired = [sid for sid, rec in self._sessions.items() if current >= rec.expires_at]
        for sid in expired:
            self._sessions.pop(sid, None)

    def create(self, crafty_token: str, username: str) -> str:
        self.prune_expired()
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


class LoginRateLimiter:
    def __init__(self, max_attempts: int = 5, window_seconds: int = 60) -> None:
        self._max = max_attempts
        self._window = window_seconds
        self._hits: dict[str, list[float]] = {}

    def check_and_record(self, key: str, now: float | None = None) -> bool:
        current = now if now is not None else time.time()
        cutoff = current - self._window
        bucket = [ts for ts in self._hits.get(key, []) if ts > cutoff]
        if len(bucket) >= self._max:
            self._hits[key] = bucket
            return False
        bucket.append(current)
        self._hits[key] = bucket
        return True

    def reset(self, key: str) -> None:
        self._hits.pop(key, None)