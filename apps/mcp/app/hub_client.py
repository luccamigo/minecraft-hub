"""Cliente do BFF do Minecraft Hub: login, cookie de sessão, CSRF e relogin em 401.

Nunca fala com o Crafty. Segredos (senha, cookie) não entram em logs nem em mensagens de erro.
"""

from __future__ import annotations

import asyncio
from http.cookies import SimpleCookie
from typing import Any

import httpx

SESSION_COOKIE = "mchub_session"
CSRF_HEADER = {"X-Requested-With": "MinecraftHub"}


class HubError(Exception):
    """Erro seguro para devolver ao cliente MCP (sem segredos)."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


class HubClient:
    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 20.0,
    ) -> None:
        self._username = username
        self._password = password
        self._session: str | None = None
        self._lock = asyncio.Lock()
        self._http = httpx.AsyncClient(base_url=base_url, transport=transport, timeout=timeout)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _login(self) -> None:
        try:
            resp = await self._http.post(
                "/api/auth/login",
                json={"username": self._username, "password": self._password},
                headers=CSRF_HEADER,
            )
        except httpx.HTTPError as exc:
            raise HubError(503, "Hub indisponível (falha de rede no login).") from exc
        if resp.status_code != 200:
            raise HubError(resp.status_code, "Login do MCP no Hub recusado ou falhou.")
        session = None
        for raw in resp.headers.get_list("set-cookie"):
            jar: SimpleCookie = SimpleCookie()
            jar.load(raw)
            if SESSION_COOKIE in jar:
                session = jar[SESSION_COOKIE].value
        if not session:
            raise HubError(502, "Login do MCP no Hub não devolveu sessão.")
        self._session = session

    async def _send(self, method: str, path: str, json: Any, params: dict | None) -> httpx.Response:
        headers = dict(CSRF_HEADER)
        headers["Cookie"] = f"{SESSION_COOKIE}={self._session}"
        try:
            return await self._http.request(method, path, json=json, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise HubError(503, "Hub indisponível (falha de rede).") from exc

    async def request(self, method: str, path: str, *, json: Any = None, params: dict | None = None) -> Any:
        if self._session is None:
            async with self._lock:
                if self._session is None:
                    await self._login()
        resp = await self._send(method, path, json, params)
        if resp.status_code == 401:
            stale = self._session
            async with self._lock:
                if self._session == stale:  # outro chamador pode já ter refeito o login
                    await self._login()
            resp = await self._send(method, path, json, params)
        if resp.status_code >= 400:
            detail = ""
            try:
                body = resp.json()
                detail = body.get("detail") if isinstance(body, dict) else ""
            except ValueError:
                pass
            raise HubError(resp.status_code, f"Hub respondeu {resp.status_code}: {detail or 'erro'}")
        try:
            return resp.json()
        except ValueError as exc:
            raise HubError(502, "Resposta inválida do Hub.") from exc
