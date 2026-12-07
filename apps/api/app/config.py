import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    crafty_base_url: str
    crafty_verify_tls: bool
    cookie_secure: bool
    session_ttl_seconds: int
    cors_origins: tuple[str, ...]
    hub_db_path: str = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "hub.sqlite3")
    # Contas que so podem usar a allowlist de rotas (ex.: o usuario do MCP). Vazio = ninguem restrito.
    restricted_users: tuple[str, ...] = ()


def load_settings() -> Settings:
    raw_origins = os.getenv("HUB_CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173")
    origins = tuple(o.strip() for o in raw_origins.split(",") if o.strip())
    restricted = tuple(u.strip().lower() for u in os.getenv("HUB_RESTRICTED_USERS", "").split(",") if u.strip())
    return Settings(
        restricted_users=restricted,
        crafty_base_url=os.getenv("CRAFTY_BASE_URL", "https://127.0.0.1:18443").rstrip("/"),
        crafty_verify_tls=os.getenv("CRAFTY_VERIFY_TLS", "false").lower() == "true",
        cookie_secure=os.getenv("HUB_COOKIE_SECURE", "false").lower() == "true",
        session_ttl_seconds=int(os.getenv("HUB_SESSION_TTL_SECONDS", "28800")),
        cors_origins=origins,
        hub_db_path=os.getenv(
            "HUB_DB_PATH",
            os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "hub.sqlite3"),
        ),
    )
