import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    crafty_base_url: str
    crafty_verify_tls: bool
    cookie_secure: bool
    session_ttl_seconds: int
    cors_origins: tuple[str, ...]


def load_settings() -> Settings:
    raw_origins = os.getenv("HUB_CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173")
    origins = tuple(o.strip() for o in raw_origins.split(",") if o.strip())
    return Settings(
        crafty_base_url=os.getenv("CRAFTY_BASE_URL", "https://127.0.0.1:18443").rstrip("/"),
        crafty_verify_tls=os.getenv("CRAFTY_VERIFY_TLS", "false").lower() == "true",
        cookie_secure=os.getenv("HUB_COOKIE_SECURE", "false").lower() == "true",
        session_ttl_seconds=int(os.getenv("HUB_SESSION_TTL_SECONDS", "28800")),
        cors_origins=origins,
    )
