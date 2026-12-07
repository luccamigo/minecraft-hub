from __future__ import annotations

from contextlib import asynccontextmanager

from .auth import BearerAuth
from .config import load_settings
from .hub_client import HubClient
from .tools import build_server


def create_app(settings=None, transport=None):
    s = settings or load_settings()
    hub = HubClient(s.hub_url, s.username, s.password, transport=transport)
    mcp = build_server(hub)
    app = mcp.streamable_http_app()
    inner = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(a):
        try:
            async with inner(a):
                yield
        finally:
            await hub.aclose()

    app.router.lifespan_context = lifespan
    return BearerAuth(app, s.token)


def _run() -> None:
    import uvicorn

    uvicorn.run(create_app(), host="0.0.0.0", port=8000, log_level="warning")


if __name__ == "__main__":
    _run()
