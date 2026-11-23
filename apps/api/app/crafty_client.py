from typing import Any
import httpx


class CraftyError(Exception):
    def __init__(self, status_code: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.code = code
        self.detail = detail


class CraftyClient:
    def __init__(
        self,
        base_url: str,
        verify_tls: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._verify_tls = verify_tls
        self._transport = transport

    def _client(self, token: str | None = None) -> httpx.AsyncClient:
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return httpx.AsyncClient(
            base_url=self._base_url,
            verify=self._verify_tls,
            timeout=10.0,
            headers=headers,
            transport=self._transport,
        )

    async def check_health(self) -> dict[str, Any]:
        try:
            async with self._client() as client:
                resp = await client.get("/api/v2/crafty/check")
            return {"reachable": resp.status_code < 500, "status_code": resp.status_code}
        except httpx.HTTPError as exc:
            return {"reachable": False, "error": type(exc).__name__}

    async def login(self, username: str, password: str) -> str:
        payload = {"username": username, "password": password}
        data = await self._request("POST", "/api/v2/auth/login", json=payload)
        token = (data.get("data") or {}).get("token")
        if not isinstance(token, str) or not token:
            raise CraftyError(502, "INVALID_CRAFTY_RESPONSE", "Resposta inválida do Crafty.")
        return token

    async def get_me(self, token: str) -> dict[str, Any]:
        data = await self._request("GET", "/api/v2/users/@me", token=token)
        return data.get("data") or {}

    async def list_servers(self, token: str) -> list[dict[str, Any]]:
        servers_resp = await self._request("GET", "/api/v2/servers", token=token)
        servers = servers_resp.get("data") or []
        statuses: dict[str, dict[str, Any]] = {}
        try:
            status_resp = await self._request("GET", "/api/v2/servers/status", token=token)
            raw_status = status_resp.get("data")
            if isinstance(raw_status, dict):
                statuses = {
                    str(k): v
                    for k, v in raw_status.items()
                    if isinstance(v, dict)
                }
            elif isinstance(raw_status, list):
                for item in raw_status:
                    if not isinstance(item, dict):
                        continue
                    item_id = item.get("server_id") or item.get("id")
                    if item_id is not None and str(item_id):
                        statuses[str(item_id)] = item
        except CraftyError:
            statuses = {}

        merged: list[dict[str, Any]] = []
        for srv in servers:
            sid = str(srv.get("server_id") or srv.get("id") or "")
            st = statuses.get(sid)
            merged.append({**srv, "runtime": st if isinstance(st, dict) else {}})
        return merged

    async def get_server(self, token: str, server_id: str) -> dict[str, Any]:
        srv_resp = await self._request("GET", f"/api/v2/servers/{server_id}", token=token)
        stats: dict[str, Any] = {}
        try:
            stats_resp = await self._request("GET", f"/api/v2/servers/{server_id}/stats", token=token)
            stats = stats_resp.get("data") or {}
        except CraftyError:
            stats = {}
        return {"server": srv_resp.get("data") or {}, "stats": stats}

    async def send_action(self, token: str, server_id: str, action: str) -> dict[str, Any]:
        return await self._request("POST", f"/api/v2/servers/{server_id}/action/{action}", token=token)

    async def _request(
        self,
        method: str,
        path: str,
        token: str | None = None,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            async with self._client(token=token) as client:
                resp = await client.request(method, path, json=json)
        except httpx.HTTPError as exc:
            raise CraftyError(503, "CRAFTY_UNREACHABLE", f"Não foi possível conectar ao Crafty ({type(exc).__name__}).") from exc

        try:
            body = resp.json()
        except ValueError:
            body = {}

        if resp.status_code >= 400 or body.get("status") == "error":
            err_code = str(body.get("error") or f"HTTP_{resp.status_code}")
            err_detail = str(body.get("error_data") or err_code)
            if resp.status_code == 401 or err_code in ("INVALID_TOKEN", "UNAUTHENTICATED"):
                mapped_status = 401
            elif resp.status_code == 403 or err_code == "NOT_AUTHORIZED":
                mapped_status = 403
            elif resp.status_code >= 400:
                mapped_status = resp.status_code
            else:
                mapped_status = 400
            raise CraftyError(mapped_status, err_code, err_detail)
        return body