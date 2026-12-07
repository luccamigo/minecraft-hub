from __future__ import annotations

import os
from dataclasses import dataclass, field


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    token: str = field(repr=False)
    username: str
    password: str = field(repr=False)
    hub_url: str = "http://api:8080"


def load_settings(env: dict[str, str] | None = None) -> Settings:
    e = os.environ if env is None else env
    token = (e.get("HUB_MCP_TOKEN") or "").strip()
    if len(token) < 16:
        raise ConfigError("HUB_MCP_TOKEN ausente ou curto demais (mínimo 16 caracteres). O MCP não sobe sem ele.")
    username = (e.get("HUB_MCP_USERNAME") or "").strip()
    password = e.get("HUB_MCP_PASSWORD") or ""
    if not username or not password:
        raise ConfigError("HUB_MCP_USERNAME e HUB_MCP_PASSWORD são obrigatórios.")
    return Settings(token=token, username=username, password=password, hub_url=(e.get("HUB_API_URL") or "http://api:8080").rstrip("/"))
