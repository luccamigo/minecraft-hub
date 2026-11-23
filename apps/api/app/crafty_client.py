import ast
import json
import re
import ssl
from typing import Any
from urllib.parse import quote
import httpx

_SENTINEL_STRINGS = frozenset({"false", "none", "null", ""})
_MEM_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([a-zA-Z]*)\s*$")
_MEM_UNIT_TO_MB = {
    "": 1.0,
    "b": 1.0 / (1024.0 * 1024.0),
    "kb": 1.0 / 1024.0,
    "kib": 1.0 / 1024.0,
    "mb": 1.0,
    "mib": 1.0,
    "gb": 1024.0,
    "gib": 1024.0,
    "tb": 1024.0 * 1024.0,
    "tib": 1024.0 * 1024.0,
}


def clean_sentinel(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    if text.lower() in _SENTINEL_STRINGS:
        return None
    return text


def parse_players(value: Any) -> list[str]:
    if value is None or isinstance(value, bool):
        return []
    if isinstance(value, list):
        return [str(p).strip() for p in value if str(p).strip()]
    if isinstance(value, str):
        text = value.strip()
        if text.lower() in _SENTINEL_STRINGS:
            return []
        for loader in (json.loads, ast.literal_eval):
            try:
                parsed = loader(text)
                if isinstance(parsed, list):
                    return [str(p).strip() for p in parsed if str(p).strip()]
            except (ValueError, SyntaxError):
                continue
        return [text]
    return []


def parse_mem_mb(value: Any) -> float:
    if value is None or isinstance(value, bool):
        return 0.0
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    if isinstance(value, str):
        text = value.strip()
        if text.lower() in _SENTINEL_STRINGS:
            return 0.0
        match = _MEM_RE.match(text)
        if not match:
            return 0.0
        amount = float(match.group(1))
        unit = match.group(2).lower()
        factor = _MEM_UNIT_TO_MB.get(unit, 1.0)
        return round(amount * factor, 2)
    return 0.0


def format_mem_display(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return "0 MB"
    if isinstance(value, (int, float)):
        if float(value) == 0.0:
            return "0 MB"
        return f"{round(float(value), 1)} MB"
    cleaned = clean_sentinel(value)
    return cleaned or "0 MB"


def _extract_server_id(raw: dict[str, Any], fallback: str | None = None) -> str:
    raw_sid = raw.get("server_id")
    if isinstance(raw_sid, dict):
        return str(raw_sid.get("server_id") or raw_sid.get("id") or fallback or "")
    if raw_sid is not None and str(raw_sid):
        return str(raw_sid)
    raw_id = raw.get("id")
    if raw_id is not None and str(raw_id):
        return str(raw_id)
    return str(fallback or "")


def normalize_stats(raw: dict[str, Any], server_id: str | None = None) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raw = {}
    return {
        "server_id": _extract_server_id(raw, fallback=server_id),
        "created": clean_sentinel(raw.get("created")),
        "running": bool(raw.get("running", False)),
        "started": clean_sentinel(raw.get("started")),
        "cpu": round(float(raw.get("cpu") or 0.0), 2),
        "mem": format_mem_display(raw.get("mem")),
        "mem_mb": parse_mem_mb(raw.get("mem")),
        "mem_percent": round(float(raw.get("mem_percent") or 0.0), 2),
        "world_name": clean_sentinel(raw.get("world_name")),
        "world_size": clean_sentinel(raw.get("world_size")),
        "server_port": raw.get("server_port"),
        "online": int(raw.get("online") or 0),
        "max": int(raw.get("max") or 0),
        "players": parse_players(raw.get("players")),
        "version": clean_sentinel(raw.get("version")),
        "desc": clean_sentinel(raw.get("desc")),
        "icon": clean_sentinel(raw.get("icon")),
        "updating": bool(raw.get("updating", False)),
        "waiting_start": bool(raw.get("waiting_start", False)),
        "crashed": bool(raw.get("crashed", False)),
        "importing": bool(raw.get("importing", False)),
    }


def normalize_history_point(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "timestamp": clean_sentinel(raw.get("created")),
        "running": bool(raw.get("running", False)),
        "cpu": round(float(raw.get("cpu") or 0.0), 2),
        "mem": format_mem_display(raw.get("mem")),
        "mem_mb": parse_mem_mb(raw.get("mem")),
        "mem_percent": round(float(raw.get("mem_percent") or 0.0), 2),
        "online": int(raw.get("online") or 0),
        "max": int(raw.get("max") or 0),
        "players": parse_players(raw.get("players")),
    }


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

    def build_ws_url(self, server_id: str) -> str:
        if self._base_url.startswith("https://"):
            ws_base = "wss://" + self._base_url[len("https://") :]
        elif self._base_url.startswith("http://"):
            ws_base = "ws://" + self._base_url[len("http://") :]
        else:
            ws_base = self._base_url
        page = quote("/panel/server_detail", safe="/")
        params = quote(f"id={server_id}", safe="=")
        return f"{ws_base}/ws?page={page}&page_query_params={params}"

    def ws_ssl_context(self) -> ssl.SSLContext | None:
        if not self._base_url.startswith("https://"):
            return None
        if not self._verify_tls:
            return ssl._create_unverified_context()
        return ssl.create_default_context()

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
            raw_stats = stats_resp.get("data")
            if isinstance(raw_stats, dict):
                stats = normalize_stats(raw_stats, server_id=server_id)
        except CraftyError:
            stats = {}
        return {"server": srv_resp.get("data") or {}, "stats": stats}

    async def get_server_stats(self, token: str, server_id: str) -> dict[str, Any]:
        stats_resp = await self._request("GET", f"/api/v2/servers/{server_id}/stats", token=token)
        raw_stats = stats_resp.get("data")
        return normalize_stats(raw_stats if isinstance(raw_stats, dict) else {}, server_id=server_id)

    async def get_server_history(self, token: str, server_id: str) -> list[dict[str, Any]]:
        hist_resp = await self._request("GET", f"/api/v2/servers/{server_id}/history", token=token)
        raw_hist = hist_resp.get("data")
        if not isinstance(raw_hist, list):
            return []
        return [normalize_history_point(item) for item in raw_hist if isinstance(item, dict)]

    async def get_server_logs(
        self,
        token: str,
        server_id: str,
        *,
        file: bool = False,
        colors: bool = False,
        raw: bool = False,
        html: bool = False,
    ) -> list[str]:
        params = {
            "file": str(file).lower(),
            "colors": str(colors).lower(),
            "raw": str(raw).lower(),
            "html": str(html).lower(),
        }
        logs_resp = await self._request("GET", f"/api/v2/servers/{server_id}/logs", token=token, params=params)
        raw_logs = logs_resp.get("data")
        if not isinstance(raw_logs, list):
            return []
        return [str(line) for line in raw_logs]

    async def send_action(self, token: str, server_id: str, action: str) -> dict[str, Any]:
        return await self._request("POST", f"/api/v2/servers/{server_id}/action/{action}", token=token)

    async def send_stdin(self, token: str, server_id: str, command: str) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/api/v2/servers/{server_id}/stdin",
            token=token,
            content=command.encode("utf-8"),
            headers={"Content-Type": "text/plain; charset=utf-8"},
        )

    async def _request(
        self,
        method: str,
        path: str,
        token: str | None = None,
        json: dict[str, Any] | None = None,
        content: bytes | None = None,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        try:
            async with self._client(token=token) as client:
                resp = await client.request(
                    method,
                    path,
                    json=json,
                    content=content,
                    params=params,
                    headers=headers,
                )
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
            elif err_code == "SERVER_NOT_RUNNING":
                mapped_status = 409
            elif resp.status_code >= 400:
                mapped_status = resp.status_code
            else:
                mapped_status = 400
            raise CraftyError(mapped_status, err_code, err_detail)
        return body
