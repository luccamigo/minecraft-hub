import ast
import html as html_lib
import json
import json as _json
import re
import ssl
import uuid
from typing import Any
from urllib.parse import quote
import httpx

_SENTINEL_STRINGS = frozenset({"false", "none", "null", ""})
_MEM_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([a-zA-Z]*)\s*$")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")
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


def sanitize_log_line(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    text = _HTML_TAG_RE.sub("", text)
    return html_lib.unescape(text)


def normalize_relative_path(raw_path: str, *, allow_empty: bool = False) -> str:
    if raw_path is None:
        raw_path = ""
    if any(ord(ch) < 32 or ord(ch) == 0x7F for ch in raw_path):
        raise CraftyError(400, "INVALID_PATH", "Caminho contém caracteres de controle inválidos.")
    if "\\" in raw_path:
        raise CraftyError(403, "PATH_TRAVERSAL", "Barra invertida não é permitida em caminhos.")
    if raw_path.startswith("/") or raw_path.startswith("~") or _WINDOWS_DRIVE_RE.match(raw_path):
        raise CraftyError(403, "PATH_TRAVERSAL", "Caminho absoluto não é permitido.")

    trimmed = raw_path.strip("/")
    if not trimmed:
        if allow_empty:
            return ""
        raise CraftyError(400, "INVALID_PATH", "Caminho do arquivo é obrigatório.")

    segments = trimmed.split("/")
    cleaned: list[str] = []
    for seg in segments:
        if not seg or seg == ".":
            raise CraftyError(400, "INVALID_PATH", "Caminho inválido.")
        if seg == "..":
            raise CraftyError(403, "PATH_TRAVERSAL", "Tentativa de path traversal bloqueada.")
        cleaned.append(seg)
    return "/".join(cleaned)


def validate_entry_name(name: str) -> str:
    if not isinstance(name, str):
        raise CraftyError(400, "INVALID_NAME", "Nome inválido.")
    if any(ord(ch) < 32 or ord(ch) == 0x7F for ch in name):
        raise CraftyError(400, "INVALID_NAME", "Nome contém caracteres de controle inválidos.")
    cleaned = name.strip()
    if not cleaned:
        raise CraftyError(400, "INVALID_NAME", "Nome não pode ser vazio.")
    if "/" in cleaned or "\\" in cleaned or cleaned in (".", "..") or _WINDOWS_DRIVE_RE.match(cleaned):
        raise CraftyError(403, "PATH_TRAVERSAL", "Nome contém separadores ou sequência proibida.")
    return cleaned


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

    def _client(self, token: str | None = None, *, timeout: float = 10.0) -> httpx.AsyncClient:
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return httpx.AsyncClient(
            base_url=self._base_url,
            verify=self._verify_tls,
            timeout=timeout,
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

    async def update_server_config(self, token: str, server_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        return await self._request("PATCH", f"/api/v2/servers/{server_id}", token=token, json=updates)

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
            "html": "false",
        }
        logs_resp = await self._request("GET", f"/api/v2/servers/{server_id}/logs", token=token, params=params)
        raw_logs = logs_resp.get("data")
        if not isinstance(raw_logs, list):
            return []
        return [sanitize_log_line(line) for line in raw_logs]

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

    async def list_files(self, token: str, server_id: str, rel_path: str = "") -> list[dict[str, Any]]:
        resp = await self._request(
            "POST",
            f"/api/v2/servers/{server_id}/files",
            token=token,
            json={"page": "files", "path": rel_path},
        )
        raw_data = resp.get("data")
        if not isinstance(raw_data, dict):
            return []
        entries: list[dict[str, Any]] = []
        for name, meta in raw_data.items():
            if name == "root_path" or not isinstance(meta, dict):
                continue
            item_path = f"{rel_path}/{name}" if rel_path else str(name)
            is_dir = bool(meta.get("dir", False))
            entries.append(
                {
                    "name": str(name),
                    "path": item_path,
                    "is_dir": is_dir,
                    "size": None if is_dir else clean_sentinel(meta.get("size")),
                    "modified": clean_sentinel(meta.get("modified")),
                    "can_open": False if is_dir else bool(meta.get("can_open", False)),
                    "mime": None if is_dir else clean_sentinel(meta.get("mime")),
                }
            )
        entries.sort(key=lambda e: (not e["is_dir"], e["name"].casefold()))
        return entries

    async def ensure_exists(self, token: str, server_id: str, rel_path: str, *, must_be_dir: bool = False) -> None:
        """O Crafty devolve 500 (com traceback) para caminhos inexistentes; checamos antes."""
        if rel_path == "":
            return
        parent, _, name = rel_path.rpartition("/")
        try:
            entries = await self.list_files(token, server_id, parent)
        except CraftyError as exc:
            if exc.code == "HTTP_500":
                raise CraftyError(404, "NOT_FOUND", "Arquivo ou diretório não encontrado.") from exc
            raise
        match = next((e for e in entries if e["name"] == name), None)
        if match is None or (must_be_dir and not match["is_dir"]):
            raise CraftyError(404, "NOT_FOUND", "Arquivo ou diretório não encontrado.")

    async def read_file(
        self, token: str, server_id: str, rel_path: str, *, max_bytes: int = 12 * 1024 * 1024
    ) -> dict[str, Any]:
        resp = await self._request(
            "POST",
            f"/api/v2/servers/{server_id}/files",
            token=token,
            json={"page": "files", "path": rel_path},
            max_bytes=max_bytes,
        )
        raw_data = resp.get("data")
        if not isinstance(raw_data, dict) or "content" not in raw_data:
            raise CraftyError(400, "NOT_A_FILE", "O caminho informado não é um arquivo de texto legível.")
        return {
            "content": str(raw_data.get("content", "")),
            "attributes": raw_data.get("attributes") if isinstance(raw_data.get("attributes"), dict) else {},
        }

    async def save_file(
        self,
        token: str,
        server_id: str,
        rel_path: str,
        contents: str,
        *,
        modified_epoch: float | None = None,
        overwrite: bool = True,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "path": rel_path,
            "contents": contents,
            "overwrite": overwrite,
        }
        if modified_epoch is not None:
            body["modified_epoch"] = modified_epoch
        resp = await self._request("PATCH", f"/api/v2/servers/{server_id}/files", token=token, json=body)
        data = resp.get("data")
        return data.get("attributes") if isinstance(data, dict) and isinstance(data.get("attributes"), dict) else {}

    async def create_file_entry(
        self,
        token: str,
        server_id: str,
        parent: str,
        name: str,
        *,
        is_dir: bool = False,
    ) -> dict[str, Any]:
        return await self._request(
            "PUT",
            f"/api/v2/servers/{server_id}/files/create",
            token=token,
            json={"parent": parent, "name": name, "directory": is_dir},
        )

    async def rename_file_entry(
        self,
        token: str,
        server_id: str,
        rel_path: str,
        new_name: str,
    ) -> dict[str, Any]:
        return await self._request(
            "PATCH",
            f"/api/v2/servers/{server_id}/files/create",
            token=token,
            json={"path": rel_path, "new_name": new_name},
        )

    async def delete_file_entry(self, token: str, server_id: str, rel_path: str) -> dict[str, Any]:
        return await self._request(
            "DELETE",
            f"/api/v2/servers/{server_id}/files",
            token=token,
            json={"file_system_objects": [{"filename": rel_path}]},
        )

    async def upload_file(
        self,
        token: str,
        server_id: str,
        rel_dir: str,
        filename: str,
        data: bytes,
    ) -> dict[str, Any]:
        headers = {
            "Content-Type": "application/octet-stream",
            "fileName": filename,
            "fileSize": str(len(data)),
            "fileId": str(uuid.uuid4()),
            "totalChunks": "1",
            "location": rel_dir,
        }
        return await self._request(
            "POST",
            f"/api/v2/servers/{server_id}/files/upload",
            token=token,
            content=data,
            headers=headers,
            timeout=30.0,
        )

    async def download_file(
        self,
        token: str,
        server_id: str,
        rel_path: str,
        *,
        max_bytes: int = 50 * 1024 * 1024,
    ) -> tuple[bytes, str]:
        encoded = quote(rel_path, safe="/")
        path = f"/api/v2/servers/{server_id}/files/{encoded}/download"
        status, headers, raw = await self._bounded_get(token, "GET", path, max_bytes=max_bytes, timeout=30.0)
        content_type = headers.get("content-type", "application/octet-stream")
        if status >= 400 or "application/json" in content_type.lower():
            try:
                body = json.loads(raw)
            except ValueError:
                body = {}
            if not isinstance(body, dict):
                body = {}
            if status >= 400 or body.get("status") == "error":
                err_code = str(body.get("error") or f"HTTP_{status}")
                err_detail = str(body.get("error_data") or err_code)
                if status == 401 or err_code in ("INVALID_TOKEN", "UNAUTHENTICATED"):
                    mapped = 401
                elif status == 403 or err_code in ("NOT_AUTHORIZED", "TRAVERSAL DETECTED"):
                    mapped = 403
                elif status == 404:
                    mapped = 404
                else:
                    mapped = status if status >= 400 else 400
                raise CraftyError(mapped, err_code, err_detail)
        return raw, content_type

    async def _bounded_get(
        self,
        token: str | None,
        method: str,
        path: str,
        *,
        max_bytes: int,
        timeout: float = 10.0,
        json_body: dict[str, Any] | None = None,
    ) -> tuple[int, httpx.Headers, bytes]:
        """Le a resposta em stream e aborta com 413 ao passar de max_bytes."""
        too_big = CraftyError(413, "FILE_TOO_LARGE", "Arquivo excede o limite máximo permitido.")
        try:
            async with self._client(token=token, timeout=timeout) as client:
                async with client.stream(method, path, json=json_body) as resp:
                    declared = resp.headers.get("content-length")
                    if declared and declared.isdigit() and int(declared) > max_bytes:
                        raise too_big
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in resp.aiter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            raise too_big
                        chunks.append(chunk)
                    return resp.status_code, resp.headers, b"".join(chunks)
        except httpx.HTTPError as exc:
            raise CraftyError(503, "CRAFTY_UNREACHABLE", f"Não foi possível conectar ao Crafty ({type(exc).__name__}).") from exc

    async def _request(
        self,
        method: str,
        path: str,
        token: str | None = None,
        json: dict[str, Any] | None = None,
        content: bytes | None = None,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = 10.0,
        max_bytes: int | None = None,
    ) -> dict[str, Any]:
        if max_bytes is not None:
            status_code, _hdrs, raw = await self._bounded_get(
                token, method, path, max_bytes=max_bytes, timeout=timeout, json_body=json
            )
            try:
                body = _json.loads(raw)
            except ValueError:
                body = {}
            resp = httpx.Response(status_code)
        else:
            try:
                async with self._client(token=token, timeout=timeout) as client:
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
        if not isinstance(body, dict):
            body = {}

        if resp.status_code >= 400 or body.get("status") == "error":
            err_code = str(body.get("error") or f"HTTP_{resp.status_code}")
            err_detail = str(body.get("error_data") or err_code)
            if resp.status_code == 401 or err_code in ("INVALID_TOKEN", "UNAUTHENTICATED"):
                mapped_status = 401
            elif resp.status_code == 403 or err_code in ("NOT_AUTHORIZED", "TRAVERSAL DETECTED", "TRAVERSAL_DETECTED"):
                mapped_status = 403
            elif err_code == "SERVER_NOT_RUNNING" or resp.status_code == 409:
                mapped_status = 409
            elif err_code == "FILE EXISTS":
                mapped_status = 409
                err_code = "FILE_EXISTS"
            elif resp.status_code >= 400:
                mapped_status = resp.status_code
            else:
                mapped_status = 400
            raise CraftyError(mapped_status, err_code, err_detail)
        return body
