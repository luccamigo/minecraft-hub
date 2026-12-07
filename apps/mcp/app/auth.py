"""Middleware ASGI: exige Authorization: Bearer <HUB_MCP_TOKEN> (comparação em tempo constante)."""

from __future__ import annotations

import hmac


class BearerAuth:
    def __init__(self, app, token: str) -> None:
        if not token:
            raise ValueError("Token do MCP vazio: recusando subir sem autenticação.")
        self.app = app
        self._token = token.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] == "http":
            header = dict(scope["headers"]).get(b"authorization", b"")
            scheme, _, value = header.partition(b" ")
            if scheme.lower() == b"bearer" and hmac.compare_digest(value.strip(), self._token):
                return await self.app(scope, receive, send)
            body = b'{"error":"unauthorized"}'
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                        (b"www-authenticate", b"Bearer"),
                    ],
                }
            )
            return await send({"type": "http.response.body", "body": body})
        # websocket e outros: recusa
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
