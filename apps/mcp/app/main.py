from __future__ import annotations

from .auth import BearerAuth
from .config import load_settings
from .hub_client import HubClient
from .tools import build_server


def create_app(settings=None, transport=None):
    s = settings or load_settings()
    hub = HubClient(s.hub_url, s.username, s.password, transport=transport)
    mcp = build_server(hub)
    return BearerAuth(mcp.streamable_http_app(), s.token)


def _run() -> None:
    import uvicorn

    uvicorn.run(create_app(), host="0.0.0.0", port=8000, log_level="warning")


if __name__ == "__main__":
    _run()
