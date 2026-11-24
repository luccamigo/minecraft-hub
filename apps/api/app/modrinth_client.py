"""F3-02: Cliente Modrinth API v2 com seguranca estrita (RF-MOD-01, RF-MOD-02, RF-MOD-04).

- User-Agent identificavel conforme diretriz oficial do Modrinth;
- Filtro por versao do Minecraft, loader e project_type (mod|plugin);
- Bloqueio 422 (CLIENT_ONLY_MOD) para projetos com server_side == 'unsupported';
- Download verificado em streaming restrito a https://cdn.modrinth.com,
  revalidando redirects no mesmo allowlist, limitando tamanho e conferindo SHA-512
  antes de entregar o arquivo temporario (descartado em qualquer divergencia).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

MODRINTH_API_BASE = "https://api.modrinth.com/v2"
MODRINTH_USER_AGENT = "minecraft-hub/0.1 (self-hosted)"
ALLOWED_DOWNLOAD_HOSTS = frozenset({"cdn.modrinth.com"})
ALLOWED_LOADERS = frozenset({"fabric", "forge", "neoforge", "paper", "purpur", "spigot"})
ALLOWED_PROJECT_TYPES = frozenset({"mod", "plugin"})
ALLOWED_SEARCH_INDICES = frozenset({"relevance", "downloads", "follows", "newest", "updated"})
ALLOWED_SERVER_SIDES = frozenset({"required", "optional", "unsupported", "unknown"})

DEFAULT_MAX_RESPONSE_BYTES = 4 * 1024 * 1024  # 4 MiB para respostas JSON
DEFAULT_MAX_DOWNLOAD_BYTES = 100 * 1024 * 1024  # 100 MiB para .jar

_PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{2,64}$")
_SAFE_FILTER_RE = re.compile(r"^[A-Za-z0-9._+-]{1,48}$")
_HEX_SHA512_RE = re.compile(r"^[0-9a-fA-F]{128}$")
_HEX_SHA1_RE = re.compile(r"^[0-9a-fA-F]{40}$")


class ModrinthError(Exception):
    def __init__(self, status_code: int, code: str, detail: str) -> None:
        self.status_code = status_code
        self.code = code
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class VerifiedDownload:
    temp_path: Path
    size_bytes: int
    sha512: str
    sha1: str
    final_url: str


def _normalize_server_side(raw: Any) -> str:
    val = str(raw or "").strip().lower()
    return val if val in ALLOWED_SERVER_SIDES else "unknown"


def validate_modrinth_download_url(raw_url: Any) -> str:
    """Aceita exclusivamente HTTPS nos dominios oficiais do CDN do Modrinth."""
    if not isinstance(raw_url, str):
        raise ModrinthError(400, "UNTRUSTED_DOWNLOAD_URL", "URL de download inválida.")
    url = raw_url.strip()
    if not url or len(url) > 2048 or any(ord(ch) < 32 or ord(ch) == 0x7F for ch in url):
        raise ModrinthError(400, "UNTRUSTED_DOWNLOAD_URL", "URL de download inválida.")
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ModrinthError(
            400,
            "UNTRUSTED_DOWNLOAD_URL",
            "Downloads de mods/plugins só são permitidos via HTTPS oficial do Modrinth.",
        )
    if parsed.username or parsed.password:
        raise ModrinthError(
            400,
            "UNTRUSTED_DOWNLOAD_URL",
            "URL de download não pode conter credenciais embutidas.",
        )
    host = parsed.hostname.lower().rstrip(".")
    if host not in ALLOWED_DOWNLOAD_HOSTS:
        raise ModrinthError(
            400,
            "UNTRUSTED_DOWNLOAD_URL",
            f"Domínio de download não autorizado ({host}). Apenas cdn.modrinth.com é permitido.",
        )
    return url


def _normalize_search_hit(raw: dict[str, Any]) -> dict[str, Any]:
    server_side = _normalize_server_side(raw.get("server_side"))
    client_side = _normalize_server_side(raw.get("client_side"))
    return {
        "project_id": str(raw.get("project_id") or ""),
        "slug": str(raw.get("slug") or ""),
        "project_type": str(raw.get("project_type") or ""),
        "title": str(raw.get("title") or ""),
        "description": str(raw.get("description") or ""),
        "author": str(raw.get("author") or ""),
        "icon_url": str(raw["icon_url"]) if raw.get("icon_url") else None,
        "downloads": int(raw.get("downloads") or 0),
        "follows": int(raw.get("follows") or 0),
        "categories": [str(c) for c in (raw.get("categories") or []) if isinstance(c, str)],
        "versions": [str(v) for v in (raw.get("versions") or []) if isinstance(v, str)],
        "latest_version": str(raw["latest_version"]) if raw.get("latest_version") else None,
        "date_modified": str(raw["date_modified"]) if raw.get("date_modified") else None,
        "server_side": server_side,
        "client_side": client_side,
        "is_server_compatible": server_side in ("required", "optional"),
    }


def _normalize_version(raw: dict[str, Any]) -> dict[str, Any]:
    files_out: list[dict[str, Any]] = []
    for f in raw.get("files") or []:
        if not isinstance(f, dict):
            continue
        hashes = f.get("hashes") if isinstance(f.get("hashes"), dict) else {}
        files_out.append(
            {
                "filename": str(f.get("filename") or ""),
                "url": str(f.get("url") or ""),
                "size": int(f.get("size") or 0),
                "primary": bool(f.get("primary", False)),
                "hashes": {
                    "sha512": str(hashes.get("sha512") or "").lower() or None,
                    "sha1": str(hashes.get("sha1") or "").lower() or None,
                },
            }
        )
    deps_out: list[dict[str, Any]] = []
    for d in raw.get("dependencies") or []:
        if not isinstance(d, dict):
            continue
        deps_out.append(
            {
                "version_id": str(d["version_id"]) if d.get("version_id") else None,
                "project_id": str(d["project_id"]) if d.get("project_id") else None,
                "file_name": str(d["file_name"]) if d.get("file_name") else None,
                "dependency_type": str(d.get("dependency_type") or ""),
            }
        )
    return {
        "version_id": str(raw.get("id") or ""),
        "project_id": str(raw.get("project_id") or ""),
        "name": str(raw.get("name") or ""),
        "version_number": str(raw.get("version_number") or ""),
        "version_type": str(raw.get("version_type") or "release"),
        "game_versions": [str(v) for v in (raw.get("game_versions") or []) if isinstance(v, str)],
        "loaders": [str(l) for l in (raw.get("loaders") or []) if isinstance(l, str)],
        "date_published": str(raw["date_published"]) if raw.get("date_published") else None,
        "downloads": int(raw.get("downloads") or 0),
        "dependencies": deps_out,
        "files": files_out,
    }


class ModrinthClient:
    """Cliente assincrono para a API v2 publica do Modrinth."""

    def __init__(
        self,
        *,
        base_url: str = MODRINTH_API_BASE,
        user_agent: str = MODRINTH_USER_AGENT,
        timeout: float = 15.0,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._user_agent = user_agent
        self._timeout = httpx.Timeout(timeout, connect=min(5.0, timeout))
        self._max_response_bytes = max_response_bytes
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        return {
            "User-Agent": self._user_agent,
            "Accept": "application/json",
        }

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self._base_url}{path}"
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                async with client.stream(
                    method,
                    url,
                    headers=self._headers(),
                    params=params,
                    json=json_body,
                ) as resp:
                    if resp.status_code == 429:
                        raise ModrinthError(
                            429,
                            "MODRINTH_RATE_LIMITED",
                            "Limite de requisições do Modrinth atingido. Tente novamente em instantes.",
                        )
                    if resp.status_code == 404:
                        raise ModrinthError(404, "MODRINTH_NOT_FOUND", "Projeto ou versão não encontrado no Modrinth.")
                    if 300 <= resp.status_code < 400:
                        raise ModrinthError(502, "MODRINTH_UNEXPECTED_REDIRECT", "Redirecionamento inesperado na API do Modrinth.")
                    if resp.status_code >= 500:
                        raise ModrinthError(502, "MODRINTH_UPSTREAM_ERROR", "O Modrinth retornou erro interno temporário.")
                    if resp.status_code >= 400:
                        raise ModrinthError(502, "MODRINTH_BAD_RESPONSE", "Resposta inválida do Modrinth.")

                    cl = resp.headers.get("content-length")
                    if cl and cl.isdigit() and int(cl) > self._max_response_bytes:
                        raise ModrinthError(413, "RESPONSE_TOO_LARGE", "Resposta do Modrinth excedeu o limite permitido.")

                    buf = bytearray()
                    async for chunk in resp.aiter_bytes(65536):
                        buf.extend(chunk)
                        if len(buf) > self._max_response_bytes:
                            raise ModrinthError(413, "RESPONSE_TOO_LARGE", "Resposta do Modrinth excedeu o limite permitido.")
        except ModrinthError:
            raise
        except httpx.TimeoutException as exc:
            raise ModrinthError(503, "MODRINTH_UNAVAILABLE", "Tempo esgotado ao consultar o Modrinth.") from exc
        except httpx.HTTPError as exc:
            raise ModrinthError(503, "MODRINTH_UNAVAILABLE", "Não foi possível conectar ao Modrinth.") from exc

        try:
            return json.loads(buf.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ModrinthError(502, "MODRINTH_INVALID_JSON", "Resposta JSON inválida do Modrinth.") from exc

    async def search_projects(
        self,
        query: str = "",
        *,
        game_version: str,
        loader: str,
        project_type: str = "mod",
        categories: list[str] | None = None,
        index: str = "relevance",
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        gv = game_version.strip()
        ld = loader.strip().lower()
        pt = project_type.strip().lower()
        idx = index.strip().lower()

        if not _SAFE_FILTER_RE.fullmatch(gv):
            raise ModrinthError(400, "INVALID_FILTER", "Versão do Minecraft inválida.")
        if ld not in ALLOWED_LOADERS:
            raise ModrinthError(400, "INVALID_FILTER", f"Loader não suportado: {loader}.")
        if pt not in ALLOWED_PROJECT_TYPES:
            raise ModrinthError(400, "INVALID_FILTER", f"project_type inválido: {project_type}.")
        if idx not in ALLOWED_SEARCH_INDICES:
            raise ModrinthError(400, "INVALID_FILTER", f"Ordenação inválida: {index}.")
        safe_limit = max(1, min(int(limit), 50))
        safe_offset = max(0, int(offset))

        facets: list[list[str]] = [
            [f"versions:{gv}"],
            [f"categories:{ld}"],
            [f"project_type:{pt}"],
        ]
        for cat in categories or []:
            c = cat.strip().lower()
            if c:
                if not _SAFE_FILTER_RE.fullmatch(c):
                    raise ModrinthError(400, "INVALID_FILTER", f"Categoria inválida: {cat}.")
                facets.append([f"categories:{c}"])

        params = {
            "query": query.strip()[:120],
            "facets": json.dumps(facets),
            "index": idx,
            "limit": safe_limit,
            "offset": safe_offset,
        }
        data = await self._request_json("GET", "/search", params=params)
        if not isinstance(data, dict):
            raise ModrinthError(502, "MODRINTH_INVALID_JSON", "Formato inesperado na busca do Modrinth.")

        hits = [_normalize_search_hit(h) for h in (data.get("hits") or []) if isinstance(h, dict)]
        return {
            "hits": hits,
            "offset": int(data.get("offset") or safe_offset),
            "limit": int(data.get("limit") or safe_limit),
            "total_hits": int(data.get("total_hits") or len(hits)),
        }

    async def get_project(self, project_id: str) -> dict[str, Any]:
        pid = project_id.strip()
        if not _PROJECT_ID_RE.fullmatch(pid):
            raise ModrinthError(400, "INVALID_PROJECT_ID", "Identificador de projeto Modrinth inválido.")
        data = await self._request_json("GET", f"/project/{pid}")
        if not isinstance(data, dict):
            raise ModrinthError(502, "MODRINTH_INVALID_JSON", "Resposta inválida de projeto do Modrinth.")
        server_side = _normalize_server_side(data.get("server_side"))
        client_side = _normalize_server_side(data.get("client_side"))
        return {
            "project_id": str(data.get("id") or pid),
            "slug": str(data.get("slug") or ""),
            "project_type": str(data.get("project_type") or ""),
            "title": str(data.get("title") or ""),
            "description": str(data.get("description") or ""),
            "icon_url": str(data["icon_url"]) if data.get("icon_url") else None,
            "server_side": server_side,
            "client_side": client_side,
            "is_server_compatible": server_side in ("required", "optional"),
        }

    @staticmethod
    def _ensure_server_supported(project: dict[str, Any]) -> None:
        if project.get("server_side") == "unsupported":
            raise ModrinthError(
                422,
                "CLIENT_ONLY_MOD",
                "Este projeto é exclusivo de cliente (server_side=unsupported) e não pode ser instalado no servidor.",
            )

    async def get_project_versions(
        self,
        project_id: str,
        *,
        game_version: str | None = None,
        loader: str | None = None,
    ) -> dict[str, Any]:
        project = await self.get_project(project_id)
        self._ensure_server_supported(project)

        params: dict[str, str] = {}
        if game_version:
            gv = game_version.strip()
            if not _SAFE_FILTER_RE.fullmatch(gv):
                raise ModrinthError(400, "INVALID_FILTER", "Versão do Minecraft inválida.")
            params["game_versions"] = json.dumps([gv])
        if loader:
            ld = loader.strip().lower()
            if ld not in ALLOWED_LOADERS:
                raise ModrinthError(400, "INVALID_FILTER", f"Loader não suportado: {loader}.")
            params["loaders"] = json.dumps([ld])

        raw_versions = await self._request_json(
            "GET",
            f"/project/{project['project_id']}/version",
            params=params or None,
        )
        if not isinstance(raw_versions, list):
            raise ModrinthError(502, "MODRINTH_INVALID_JSON", "Formato inesperado nas versões do Modrinth.")
        return {
            "project": project,
            "versions": [_normalize_version(v) for v in raw_versions if isinstance(v, dict)],
        }

    async def get_version(self, version_id: str) -> dict[str, Any]:
        vid = version_id.strip()
        if not _PROJECT_ID_RE.fullmatch(vid):
            raise ModrinthError(400, "INVALID_VERSION_ID", "Identificador de versão Modrinth inválido.")
        raw = await self._request_json("GET", f"/version/{vid}")
        if not isinstance(raw, dict):
            raise ModrinthError(502, "MODRINTH_INVALID_JSON", "Formato inesperado na versão do Modrinth.")
        ver = _normalize_version(raw)
        if ver["project_id"]:
            project = await self.get_project(ver["project_id"])
            self._ensure_server_supported(project)
            ver["server_side"] = project["server_side"]
        return ver

    async def lookup_version_files(
        self,
        hashes: list[str],
        *,
        algorithm: str = "sha512",
    ) -> dict[str, dict[str, Any]]:
        algo = algorithm.strip().lower()
        if algo not in ("sha512", "sha1"):
            raise ModrinthError(400, "INVALID_ALGORITHM", "Algoritmo de hash deve ser sha512 ou sha1.")
        if not hashes:
            return {}
        pattern = _HEX_SHA512_RE if algo == "sha512" else _HEX_SHA1_RE
        cleaned: list[str] = []
        for h in hashes:
            hs = str(h or "").strip().lower()
            if not pattern.fullmatch(hs):
                raise ModrinthError(400, "INVALID_HASH", f"Hash {algo} inválido.")
            if hs not in cleaned:
                cleaned.append(hs)

        raw = await self._request_json(
            "POST",
            "/version_files",
            json_body={"hashes": cleaned, "algorithm": algo},
        )
        if not isinstance(raw, dict):
            raise ModrinthError(502, "MODRINTH_INVALID_JSON", "Resposta inválida em /version_files do Modrinth.")
        return {
            str(k).lower(): _normalize_version(v)
            for k, v in raw.items()
            if isinstance(v, dict)
        }

    async def download_verified_file(
        self,
        url: str,
        *,
        expected_sha512: str,
        dest_dir: Path | str | None = None,
        max_bytes: int = DEFAULT_MAX_DOWNLOAD_BYTES,
        max_redirects: int = 3,
    ) -> VerifiedDownload:
        exp = str(expected_sha512 or "").strip().lower()
        if not _HEX_SHA512_RE.fullmatch(exp):
            raise ModrinthError(400, "INVALID_HASH", "Hash SHA-512 esperado inválido.")
        current_url = validate_modrinth_download_url(url)

        tmp_path: Path | None = None
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                for hop in range(max_redirects + 1):
                    async with client.stream(
                        "GET",
                        current_url,
                        headers={"User-Agent": self._user_agent},
                    ) as resp:
                        if 300 <= resp.status_code < 400:
                            location = resp.headers.get("location")
                            if not location or hop >= max_redirects:
                                raise ModrinthError(
                                    400,
                                    "UNTRUSTED_DOWNLOAD_URL",
                                    "Redirecionamento inválido ou excessivo no download do Modrinth.",
                                )
                            next_url = urljoin(current_url, location)
                            current_url = validate_modrinth_download_url(next_url)
                            continue

                        if resp.status_code == 429:
                            raise ModrinthError(429, "MODRINTH_RATE_LIMITED", "Limite de download do Modrinth atingido.")
                        if resp.status_code == 404:
                            raise ModrinthError(404, "MODRINTH_NOT_FOUND", "Arquivo não encontrado no CDN do Modrinth.")
                        if resp.status_code >= 400:
                            raise ModrinthError(502, "MODRINTH_DOWNLOAD_FAILED", "Falha ao baixar arquivo do Modrinth.")

                        cl = resp.headers.get("content-length")
                        if cl and cl.isdigit() and int(cl) > max_bytes:
                            raise ModrinthError(413, "FILE_TOO_LARGE", "Arquivo excede o limite máximo permitido.")

                        target_dir = str(dest_dir) if dest_dir is not None else None
                        if target_dir:
                            Path(target_dir).mkdir(parents=True, exist_ok=True)
                        fd, raw_tmp = tempfile.mkstemp(prefix="mchub-dl-", suffix=".part", dir=target_dir)
                        tmp_path = Path(raw_tmp)

                        sha512 = hashlib.sha512()
                        sha1 = hashlib.sha1()
                        total = 0
                        with os.fdopen(fd, "wb") as out:
                            async for chunk in resp.aiter_bytes(65536):
                                total += len(chunk)
                                if total > max_bytes:
                                    raise ModrinthError(
                                        413,
                                        "FILE_TOO_LARGE",
                                        "Arquivo excede o limite máximo permitido durante o download.",
                                    )
                                sha512.update(chunk)
                                sha1.update(chunk)
                                out.write(chunk)

                        actual_sha512 = sha512.hexdigest().lower()
                        if actual_sha512 != exp:
                            raise ModrinthError(
                                502,
                                "HASH_MISMATCH",
                                "Falha na verificação de integridade SHA-512 do arquivo baixado. O arquivo foi descartado.",
                            )

                        return VerifiedDownload(
                            temp_path=tmp_path,
                            size_bytes=total,
                            sha512=actual_sha512,
                            sha1=sha1.hexdigest().lower(),
                            final_url=current_url,
                        )

                raise ModrinthError(400, "UNTRUSTED_DOWNLOAD_URL", "Redirecionamentos excessivos no download.")
        except Exception:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            raise
