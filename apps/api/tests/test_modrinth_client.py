"""F3-02: testes do cliente Modrinth API v2, anti-SSRF/allowlist de download, SHA-512 e rotas."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.crafty_client import CraftyClient
from app.hub_store import HubStore
from app.main import CSRF_HEADER_NAME, CSRF_HEADER_VALUE, create_app
from app.modrinth_client import (
    MODRINTH_USER_AGENT,
    ModrinthClient,
    ModrinthError,
    validate_modrinth_download_url,
)

SRV = "11111111-2222-4333-8444-555555555555"
NOPERM = "99999999-2222-4333-8444-555555555555"
TOKEN = "crafty-token-f302"
CSRF = {CSRF_HEADER_NAME: CSRF_HEADER_VALUE, "Origin": "http://localhost:5173"}

SAMPLE_BYTES = b"PK\x03\x04fake-jar-content-for-modrinth-test"
SAMPLE_SHA512 = hashlib.sha512(SAMPLE_BYTES).hexdigest()
SAMPLE_SHA1 = hashlib.sha1(SAMPLE_BYTES).hexdigest()


class FakeModrinth:
    def __init__(self) -> None:
        self.last_user_agent: str | None = None
        self.last_facets: list | None = None
        self.rate_limit = False
        self.timeout_next = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.last_user_agent = request.headers.get("User-Agent")
        if self.timeout_next:
            raise httpx.ReadTimeout("timed out")
        if self.rate_limit:
            return httpx.Response(429, json={"error": "rate_limited"})

        host = (request.url.host or "").lower()
        path = request.url.path

        # --- API ---
        if host == "api.modrinth.com":
            if path == "/v2/search":
                raw_facets = request.url.params.get("facets", "[]")
                self.last_facets = json.loads(raw_facets)
                return httpx.Response(
                    200,
                    json={
                        "offset": 0,
                        "limit": 20,
                        "total_hits": 2,
                        "hits": [
                            {
                                "project_id": "gvQqBUqZ",
                                "slug": "lithium",
                                "project_type": "mod",
                                "title": "Lithium",
                                "description": "Performance mod",
                                "author": "jellysquid3",
                                "downloads": 12000000,
                                "server_side": "optional",
                                "client_side": "optional",
                                "categories": ["fabric", "optimization"],
                                "versions": ["1.21.4"],
                            },
                            {
                                "project_id": "AANobbMI",
                                "slug": "sodium",
                                "project_type": "mod",
                                "title": "Sodium",
                                "description": "Client renderer",
                                "author": "jellysquid3",
                                "downloads": 50000000,
                                "server_side": "unsupported",
                                "client_side": "required",
                                "categories": ["fabric"],
                                "versions": ["1.21.4"],
                            },
                        ],
                    },
                )
            if path == "/v2/project/gvQqBUqZ":
                return httpx.Response(
                    200,
                    json={
                        "id": "gvQqBUqZ",
                        "slug": "lithium",
                        "project_type": "mod",
                        "title": "Lithium",
                        "description": "Performance mod",
                        "server_side": "optional",
                        "client_side": "optional",
                    },
                )
            if path == "/v2/project/AANobbMI":
                return httpx.Response(
                    200,
                    json={
                        "id": "AANobbMI",
                        "slug": "sodium",
                        "project_type": "mod",
                        "title": "Sodium",
                        "description": "Client renderer",
                        "server_side": "unsupported",
                        "client_side": "required",
                    },
                )
            if path == "/v2/project/gvQqBUqZ/version":
                return httpx.Response(
                    200,
                    json=[
                        {
                            "id": "verLithium1",
                            "project_id": "gvQqBUqZ",
                            "name": "Lithium 0.14.0",
                            "version_number": "0.14.0",
                            "version_type": "release",
                            "game_versions": ["1.21.4"],
                            "loaders": ["fabric"],
                            "dependencies": [],
                            "files": [
                                {
                                    "filename": "lithium-0.14.0.jar",
                                    "url": "https://cdn.modrinth.com/data/gvQqBUqZ/versions/verLithium1/lithium-0.14.0.jar",
                                    "size": len(SAMPLE_BYTES),
                                    "primary": True,
                                    "hashes": {"sha512": SAMPLE_SHA512, "sha1": SAMPLE_SHA1},
                                }
                            ],
                        }
                    ],
                )
            if path == "/v2/version/verSodium1":
                return httpx.Response(
                    200,
                    json={
                        "id": "verSodium1",
                        "project_id": "AANobbMI",
                        "name": "Sodium 0.6.0",
                        "version_number": "0.6.0",
                        "version_type": "release",
                        "game_versions": ["1.21.4"],
                        "loaders": ["fabric"],
                        "dependencies": [],
                        "files": [],
                    },
                )
            if path == "/v2/version_files" and request.method == "POST":
                body = json.loads(request.content)
                algo = body["algorithm"]
                out = {}
                for h in body["hashes"]:
                    if (algo == "sha512" and h == SAMPLE_SHA512) or (algo == "sha1" and h == SAMPLE_SHA1):
                        out[h] = {
                            "id": "verLithium1",
                            "project_id": "gvQqBUqZ",
                            "name": "Lithium 0.14.0",
                            "version_number": "0.14.0",
                            "game_versions": ["1.21.4"],
                            "loaders": ["fabric"],
                            "dependencies": [],
                            "files": [],
                        }
                return httpx.Response(200, json=out)

        # --- CDN ---
        if host == "cdn.modrinth.com":
            if path == "/ok.jar":
                return httpx.Response(200, content=SAMPLE_BYTES)
            if path == "/redirect-ok.jar":
                return httpx.Response(302, headers={"location": "https://cdn.modrinth.com/ok.jar"})
            if path == "/redirect-evil.jar":
                return httpx.Response(302, headers={"location": "https://evil.example/malicious.jar"})
            if path == "/redirect-http.jar":
                return httpx.Response(302, headers={"location": "http://cdn.modrinth.com/ok.jar"})
            if path == "/corrupt.jar":
                return httpx.Response(200, content=b"tampered-bytes")
            if path == "/huge.jar":
                return httpx.Response(200, content=b"x" * 2048)

        return httpx.Response(404, json={"error": "not_found"})


@pytest.mark.anyio
async def test_modrinth_search_versions_client_only_block_and_hash_lookup() -> None:
    fake = FakeModrinth()
    client = ModrinthClient(transport=httpx.MockTransport(fake.handler))

    res = await client.search_projects(
        "lithium",
        game_version="1.21.4",
        loader="fabric",
        project_type="mod",
        categories=["optimization"],
    )
    assert fake.last_user_agent == MODRINTH_USER_AGENT
    assert ["versions:1.21.4"] in fake.last_facets
    assert ["categories:fabric"] in fake.last_facets
    assert ["project_type:mod"] in fake.last_facets
    assert ["categories:optimization"] in fake.last_facets
    assert res["total_hits"] == 2
    assert res["hits"][0]["server_side"] == "optional" and res["hits"][0]["is_server_compatible"] is True
    assert res["hits"][1]["server_side"] == "unsupported" and res["hits"][1]["is_server_compatible"] is False

    # Projeto compativel -> retorna versoes
    vers = await client.get_project_versions("gvQqBUqZ", game_version="1.21.4", loader="fabric")
    assert vers["project"]["slug"] == "lithium"
    assert len(vers["versions"]) == 1 and vers["versions"][0]["version_number"] == "0.14.0"

    # Projeto client-only (server_side == unsupported) -> 422 CLIENT_ONLY_MOD
    with pytest.raises(ModrinthError) as ei:
        await client.get_project_versions("AANobbMI", game_version="1.21.4", loader="fabric")
    assert ei.value.status_code == 422 and ei.value.code == "CLIENT_ONLY_MOD"

    with pytest.raises(ModrinthError) as ei2:
        await client.get_version("verSodium1")
    assert ei2.value.status_code == 422 and ei2.value.code == "CLIENT_ONLY_MOD"

    # Identificacao por hash sha512 e fallback sha1
    by_512 = await client.lookup_version_files([SAMPLE_SHA512], algorithm="sha512")
    assert SAMPLE_SHA512 in by_512 and by_512[SAMPLE_SHA512]["project_id"] == "gvQqBUqZ"
    by_1 = await client.lookup_version_files([SAMPLE_SHA1], algorithm="sha1")
    assert SAMPLE_SHA1 in by_1

    # Rate limit 429 e timeout 503
    fake.rate_limit = True
    with pytest.raises(ModrinthError) as ei_429:
        await client.get_project("gvQqBUqZ")
    assert ei_429.value.status_code == 429 and ei_429.value.code == "MODRINTH_RATE_LIMITED"
    fake.rate_limit = False

    fake.timeout_next = True
    with pytest.raises(ModrinthError) as ei_503:
        await client.get_project("gvQqBUqZ")
    assert ei_503.value.status_code == 503 and ei_503.value.code == "MODRINTH_UNAVAILABLE"


@pytest.mark.anyio
async def test_download_verified_file_allowlist_redirects_size_and_sha512(tmp_path: Path) -> None:
    fake = FakeModrinth()
    client = ModrinthClient(transport=httpx.MockTransport(fake.handler))
    dl_dir = tmp_path / "downloads"

    # Dominios/esquemas proibidos
    for bad_url in (
        "http://cdn.modrinth.com/ok.jar",
        "https://evil.example/ok.jar",
        "https://cdn.modrinth.com.evil.example/ok.jar",
        "https://127.0.0.1/ok.jar",
        "https://user:pass@cdn.modrinth.com/ok.jar",
    ):
        with pytest.raises(ModrinthError) as ei:
            validate_modrinth_download_url(bad_url)
        assert ei.value.status_code == 400 and ei.value.code == "UNTRUSTED_DOWNLOAD_URL"

    # Download valido + redirect valido no mesmo allowlist
    ok = await client.download_verified_file(
        "https://cdn.modrinth.com/ok.jar",
        expected_sha512=SAMPLE_SHA512,
        dest_dir=dl_dir,
    )
    assert ok.temp_path.exists()
    assert ok.temp_path.read_bytes() == SAMPLE_BYTES
    assert ok.sha512 == SAMPLE_SHA512 and ok.sha1 == SAMPLE_SHA1
    ok.temp_path.unlink()

    redir_ok = await client.download_verified_file(
        "https://cdn.modrinth.com/redirect-ok.jar",
        expected_sha512=SAMPLE_SHA512,
        dest_dir=dl_dir,
    )
    assert redir_ok.temp_path.exists() and redir_ok.final_url == "https://cdn.modrinth.com/ok.jar"
    redir_ok.temp_path.unlink()

    # Redirect malicioso para dominio externo ou http:// -> bloqueado (400)
    for bad_redir in ("https://cdn.modrinth.com/redirect-evil.jar", "https://cdn.modrinth.com/redirect-http.jar"):
        with pytest.raises(ModrinthError) as ei:
            await client.download_verified_file(bad_redir, expected_sha512=SAMPLE_SHA512, dest_dir=dl_dir)
        assert ei.value.status_code == 400 and ei.value.code == "UNTRUSTED_DOWNLOAD_URL"

    # Hash divergente -> 502 HASH_MISMATCH e arquivo temporario descartado!
    with pytest.raises(ModrinthError) as ei_hash:
        await client.download_verified_file(
            "https://cdn.modrinth.com/corrupt.jar",
            expected_sha512=SAMPLE_SHA512,
            dest_dir=dl_dir,
        )
    assert ei_hash.value.status_code == 502 and ei_hash.value.code == "HASH_MISMATCH"
    assert list(dl_dir.iterdir()) == []

    # Excesso de tamanho em streaming -> 413 FILE_TOO_LARGE e arquivo temporario descartado!
    with pytest.raises(ModrinthError) as ei_size:
        await client.download_verified_file(
            "https://cdn.modrinth.com/huge.jar",
            expected_sha512=SAMPLE_SHA512,
            dest_dir=dl_dir,
            max_bytes=512,
        )
    assert ei_size.value.status_code == 413 and ei_size.value.code == "FILE_TOO_LARGE"
    assert list(dl_dir.iterdir()) == []


def test_mods_read_routes_auth_403_and_client_only_422(tmp_path: Path) -> None:
    def crafty_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path.rstrip("/")
        if path == "/api/v2/auth/login":
            return httpx.Response(200, json={"status": "ok", "data": {"token": TOKEN}})
        if request.headers.get("Authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401, json={"status": "error", "error": "INVALID_TOKEN"})
        if path == "/api/v2/users/@me":
            return httpx.Response(200, json={"status": "ok", "data": {"user_id": 1, "username": "admin"}})
        if path == f"/api/v2/servers/{SRV}":
            return httpx.Response(200, json={"status": "ok", "data": {"server_id": SRV, "server_name": "Fabric"}})
        if path == f"/api/v2/servers/{NOPERM}":
            return httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED"})
        return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})

    fake_mr = FakeModrinth()
    store = HubStore(tmp_path / "routes.sqlite3")
    app = create_app(
        crafty_client=CraftyClient("https://crafty.local", transport=httpx.MockTransport(crafty_handler)),
        hub_store=store,
        modrinth_client=ModrinthClient(transport=httpx.MockTransport(fake_mr.handler)),
    )
    tc = TestClient(app)

    try:
        # Anonimo -> 401
        assert tc.get(f"/api/servers/{SRV}/mods/search", params={"game_version": "1.21.4", "loader": "fabric"}).status_code == 401
        assert tc.get(f"/api/servers/{SRV}/mods/projects/gvQqBUqZ/versions").status_code == 401

        assert tc.post("/api/auth/login", json={"username": "admin", "password": "pw"}, headers=CSRF).status_code == 200

        # 403 do Crafty preservado sem derrubar sessao
        assert tc.get(f"/api/servers/{NOPERM}/mods/search", params={"game_version": "1.21.4", "loader": "fabric"}).status_code == 403
        assert tc.get(f"/api/servers/{NOPERM}/mods/projects/gvQqBUqZ/versions").status_code == 403
        assert tc.get("/api/auth/me").status_code == 200

        # Busca OK
        sr = tc.get(
            f"/api/servers/{SRV}/mods/search",
            params={"q": "lithium", "game_version": "1.21.4", "loader": "fabric", "project_type": "mod"},
        )
        assert sr.status_code == 200
        assert sr.json()["total_hits"] == 2
        assert sr.json()["hits"][0]["slug"] == "lithium"

        # Versoes OK para servidor
        vr = tc.get(f"/api/servers/{SRV}/mods/projects/gvQqBUqZ/versions", params={"game_version": "1.21.4", "loader": "fabric"})
        assert vr.status_code == 200 and vr.json()["versions"][0]["version_number"] == "0.14.0"

        # Client-only -> 422
        bad_vr = tc.get(f"/api/servers/{SRV}/mods/projects/AANobbMI/versions")
        assert bad_vr.status_code == 422
    finally:
        store.close()
