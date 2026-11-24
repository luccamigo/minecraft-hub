"""F2-05: criacao, importacao controlada por ZIP, clonagem e remocao de servidores (CP-04, RF-SRV-08).

Reproduz os contratos reais do Crafty Controller 4.9.0:
- GET /api/v2/crafty/JarCache -> catalogo de categorias/tipos/versoes (superuser);
- POST /api/v2/servers -> 201 {"status":"ok","data":{"new_server_id":...,"new_server_uuid":...}};
- POST /api/v2/servers/import/upload (header type=import) -> upload de .zip para import/upload;
- POST /api/v2/import/archive/select -> listagem interna do .zip;
- POST /api/v2/servers/{id}/action/clone_server -> 200 new_server_id | 409 Server Running! | 200 SERVER_LIMIT_REACHED;
- DELETE /api/v2/servers/{id}?files=true|false -> 200 {"status":"ok"}.
"""
import io
import json
import uuid
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from app.crafty_client import (
    CraftyClient,
    CraftyError,
    validate_import_jarfile,
    validate_import_zip_name,
)
from app.main import CSRF_HEADER_NAME, CSRF_HEADER_VALUE, create_app

SRV = "11111111-2222-4333-8444-555555555555"
NOPERM = "99999999-2222-4333-8444-555555555555"
MISSING = "22222222-2222-4333-8444-555555555555"
TOKEN = "crafty-secret-jwt-lifecycle"
CSRF = {CSRF_HEADER_NAME: CSRF_HEADER_VALUE, "Origin": "http://localhost:5173"}


class FakeCraftyLifecycle:
    def __init__(self) -> None:
        self.servers: dict[str, dict] = {
            SRV: {
                "server_id": SRV,
                "server_name": "Survival Principal",
                "path": f"/crafty/servers/{SRV}",
                "type": "minecraft-java",
            }
        }
        self.created: list[dict] = []
        self.uploads: dict[str, bytes] = {}
        self.deleted: list[tuple[str, str]] = []
        self.can_create = True
        self.running = False
        self.limit_reached = False
        self.create_error: httpx.Response | None = None
        self.delete_error: httpx.Response | None = None
        self.clone_error: httpx.Response | None = None
        self.swallow_delete = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method

        if path == "/api/v2/auth/login":
            return httpx.Response(200, json={"status": "ok", "data": {"token": TOKEN}})
        if request.headers.get("Authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401, json={"status": "error", "error": "INVALID_TOKEN"})
        if path == "/api/v2/users/@me":
            return httpx.Response(200, json={"status": "ok", "data": {"user_id": 1, "username": "admin"}})

        if path == "/api/v2/crafty/JarCache" and method == "GET":
            if not self.can_create:
                return httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED", "error_data": "NOT A SUPER USER"})
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": {
                        "mc_java_servers": {
                            "enabled": True,
                            "friendly_name": "Minecraft Servers",
                            "types": {
                                "paper": {"versions": {"1.21.4": {"url": ["https://example/paper.jar"]}}},
                                "vanilla": {"versions": {"1.21.4": {"url": ["https://example/v.jar"]}}},
                            },
                        },
                        "disabled_cat": {"enabled": False, "friendly_name": "Hidden", "types": {}},
                    },
                },
            )

        if path == "/api/v2/servers" and method == "GET":
            return httpx.Response(200, json={"status": "ok", "data": list(self.servers.values())})
        if path == "/api/v2/servers/status" and method == "GET":
            return httpx.Response(200, json={"status": "ok", "data": []})
        if path == "/api/v2/servers" and method == "POST":
            if not self.can_create:
                return httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED", "error_data": "insufficientPerms"})
            if self.create_error is not None:
                return self.create_error
            body = json.loads(request.content)
            self.created.append(body)
            new_id = str(uuid.uuid4())
            self.servers[new_id] = {"server_id": new_id, "server_name": body["name"], "path": f"/crafty/servers/{new_id}"}
            return httpx.Response(201, json={"status": "ok", "data": {"new_server_id": new_id, "new_server_uuid": new_id}})

        if path == "/api/v2/servers/import/upload" and method == "POST":
            if not self.can_create:
                return httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED"})
            assert request.headers.get("type") == "import"
            self.uploads[request.headers["filename"]] = request.read()
            return httpx.Response(200, json={"status": "ok"})

        if path == "/api/v2/import/archive/select" and method == "POST":
            if not self.can_create:
                return httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED"})
            body = json.loads(request.content)
            if body["file_name"] not in self.uploads:
                return httpx.Response(500, text="FileNotFoundError: /crafty/import/upload/missing.zip")
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": {
                        "top": body["local_path"] == "",
                        "request_path": body["local_path"],
                        "world": {"path": "/crafty/import/upload/srv.zip/world", "dir": True},
                        "paper.jar": {"path": "/crafty/import/upload/srv.zip/paper.jar", "dir": False},
                        "../evil.jar": {"path": "/etc/passwd", "dir": False},
                        "bad/name": {"path": "/etc/shadow", "dir": False},
                    },
                },
            )

        if path == f"/api/v2/servers/{NOPERM}" or path.startswith(f"/api/v2/servers/{NOPERM}/"):
            return httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED", "error_data": "insufficientPerms"})

        if path.startswith("/api/v2/servers/") and path.endswith("/action/clone_server") and method == "POST":
            sid = path.split("/")[4]
            if sid not in self.servers:
                return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})
            if self.clone_error is not None:
                return self.clone_error
            if self.running:
                return httpx.Response(409, json={"status": "error", "error": "Server Running!"})
            if self.limit_reached:
                return httpx.Response(200, json={"status": "error", "error": "SERVER_LIMIT_REACHED", "error_data": "LIMIT REACHED"})
            new_id = str(uuid.uuid4())
            self.servers[new_id] = {"server_id": new_id, "server_name": self.servers[sid]["server_name"] + " (Copy)"}
            return httpx.Response(200, json={"status": "ok", "data": {"new_server_id": new_id}})

        if path.startswith("/api/v2/servers/") and path.endswith("/stats") and method == "GET":
            return httpx.Response(200, json={"status": "ok", "data": {"running": self.running}})

        if path.startswith("/api/v2/servers/") and path.count("/") == 4:
            sid = path.rsplit("/", 1)[-1]
            if method == "GET":
                if sid not in self.servers:
                    return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})
                return httpx.Response(200, json={"status": "ok", "data": self.servers[sid]})
            if method == "DELETE":
                if sid not in self.servers:
                    return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})
                if self.delete_error is not None:
                    return self.delete_error
                self.deleted.append((sid, request.url.params.get("files", "false")))
                if not self.swallow_delete:
                    self.servers.pop(sid, None)
                return httpx.Response(200, json={"status": "ok"})

        return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})


@pytest.fixture()
def env():
    fake = FakeCraftyLifecycle()
    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(fake.handler))
    tc = TestClient(create_app(crafty_client=client))
    assert tc.post("/api/auth/login", json={"username": "admin", "password": "s"}, headers=CSRF).status_code == 200
    return tc, fake


# ---------- validadores ----------

def test_import_validators_block_traversal_and_bad_names() -> None:
    assert validate_import_zip_name("world-1.zip") == "world-1.zip"
    assert validate_import_jarfile("paper.jar") == "paper.jar"
    assert validate_import_jarfile("jars/paper-1.21.jar") == "jars/paper-1.21.jar"

    for bad in ("../a.zip", "/etc/a.zip", "a/b.zip", "a\\b.zip", "C:a.zip", "~a.zip", "a..b.zip"):
        with pytest.raises(CraftyError) as ei:
            validate_import_zip_name(bad)
        assert ei.value.status_code == 403
    for bad in ("", "srv.tar.gz", "a b.zip", "a.zip\n"):
        with pytest.raises(CraftyError) as ei:
            validate_import_zip_name(bad)
        assert ei.value.status_code == 400

    for bad in ("../server.jar", "/opt/server.jar", "a\\b.jar", "C:/a.jar"):
        with pytest.raises(CraftyError) as ei:
            validate_import_jarfile(bad)
        assert ei.value.status_code == 403
    for bad in ("run.sh", "a b.jar", "a..b.jar"):
        with pytest.raises(CraftyError) as ei:
            validate_import_jarfile(bad)
        assert ei.value.status_code == 400


# ---------- catalogo + criacao ----------

def test_catalog_and_create_java_and_bedrock(env) -> None:
    tc, fake = env
    cat = tc.get("/api/servers/catalog")
    assert cat.status_code == 200
    assert cat.json() == {
        "categories": [
            {
                "id": "mc_java_servers",
                "name": "Minecraft Servers",
                "types": [
                    {"id": "paper", "versions": ["1.21.4"]},
                    {"id": "vanilla", "versions": ["1.21.4"]},
                ],
            }
        ]
    }
    assert "https://example/" not in cat.text

    r = tc.post(
        "/api/servers",
        json={
            "name": "Lobby Paper",
            "server_type": "minecraft_java",
            "jar_type": "paper",
            "version": "1.21.4",
            "mem_min_gb": 1,
            "mem_max_gb": 3,
            "port": 25570,
            "agree_to_eula": True,
        },
        headers=CSRF,
    )
    assert r.status_code == 201
    assert r.json()["name"] == "Lobby Paper" and r.json()["server_id"] in fake.servers
    sent = fake.created[-1]
    assert sent["minecraft_java_monitoring_data"] == {"host": "127.0.0.1", "port": 25570}
    assert sent["minecraft_java_create_data"]["download_jar_create_data"]["type"] == "paper"

    # bedrock exige agree_to_eula=true
    assert tc.post("/api/servers", json={"name": "Bedrock 1", "server_type": "minecraft_bedrock", "port": 19132}, headers=CSRF).status_code == 400
    rb = tc.post(
        "/api/servers",
        json={"name": "Bedrock 1", "server_type": "minecraft_bedrock", "port": 19132, "agree_to_eula": True},
        headers=CSRF,
    )
    assert rb.status_code == 201 and rb.json()["server_type"] == "minecraft_bedrock"


def test_create_validation_and_forbidden_fields(env) -> None:
    tc, fake = env
    # extra="forbid" bloqueia custom/working_directory/command/log_location
    assert tc.post("/api/servers", json={"name": "Bad", "working_directory": "/etc"}, headers=CSRF).status_code == 422
    assert tc.post("/api/servers", json={"name": "Bad", "server_type": "custom"}, headers=CSRF).status_code == 422
    assert tc.post("/api/servers", json={"name": "Bad/Name", "jar_type": "paper", "version": "1.21.4"}, headers=CSRF).status_code == 422
    assert tc.post("/api/servers", json={"name": "Bad#Name", "jar_type": "paper", "version": "1.21.4"}, headers=CSRF).status_code == 422
    assert tc.post("/api/servers", json={"name": "Ok Name", "jar_type": "paper", "version": "1.21.4", "port": 70000}, headers=CSRF).status_code == 422
    assert tc.post("/api/servers", json={"name": "Ok Name", "jar_type": "paper", "version": "1.21.4", "mem_min_gb": 4, "mem_max_gb": 2}, headers=CSRF).status_code == 422
    assert tc.post("/api/servers", json={"name": "Ok Name"}, headers=CSRF).status_code == 422  # falta jar_type/version
    assert fake.created == []

    # erro upstream nunca vaza caminho do container
    fake.create_error = httpx.Response(503, json={"status": "error", "error": "Could not create server", "error_data": "/crafty/servers/secret"})
    err = tc.post("/api/servers", json={"name": "Falha", "jar_type": "paper", "version": "1.21.4"}, headers=CSRF)
    assert err.status_code == 502 and "/crafty/" not in err.text and TOKEN not in err.text


# ---------- importacao controlada por ZIP ----------

def _make_zip(entries: list[tuple[str, bytes, int | None]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data, mode in entries:
            zi = zipfile.ZipInfo(name)
            zi.compress_type = zipfile.ZIP_DEFLATED
            if mode is not None:
                zi.external_attr = mode << 16
            zf.writestr(zi, data)
    return buf.getvalue()


def test_import_upload_inspect_create_and_anti_traversal(env) -> None:
    tc, fake = env
    valid_zip = _make_zip([("paper.jar", b"jar-bytes", None), ("world/level.dat", b"ok", None)])
    up = tc.post("/api/servers/import/upload", params={"filename": "srv.zip"}, content=valid_zip, headers=CSRF)
    assert up.status_code == 200 and up.json() == {"status": "ok", "archive_name": "srv.zip", "size": len(valid_zip)}
    assert fake.uploads["srv.zip"] == valid_zip

    ins = tc.post("/api/servers/import/inspect", json={"archive_name": "srv.zip", "internal_path": ""}, headers=CSRF)
    assert ins.status_code == 200 and "/crafty/" not in ins.text
    assert ins.json()["entries"] == [
        {"name": "world", "path": "world", "is_dir": True},
        {"name": "paper.jar", "path": "paper.jar", "is_dir": False},
    ]

    imp = tc.post(
        "/api/servers/import",
        json={
            "name": "Importado 1",
            "archive_name": "srv.zip",
            "archive_internal_path": "",
            "jarfile": "paper.jar",
            "mem_min_gb": 1,
            "mem_max_gb": 2,
            "port": 25580,
            "agree_to_eula": True,
        },
        headers=CSRF,
    )
    assert imp.status_code == 201 and imp.json()["archive_name"] == "srv.zip"

    # anti path traversal e corpo vazio
    assert tc.post("/api/servers/import/upload", params={"filename": "../evil.zip"}, content=b"x", headers=CSRF).status_code == 403
    assert tc.post("/api/servers/import/upload", params={"filename": "vazio.zip"}, content=b"", headers=CSRF).status_code == 400
    assert tc.post("/api/servers/import/inspect", json={"archive_name": "srv.zip", "internal_path": "../x"}, headers=CSRF).status_code == 403
    assert tc.post(
        "/api/servers/import",
        json={"name": "Bad Imp", "archive_name": "../x.zip", "jarfile": "paper.jar"},
        headers=CSRF,
    ).status_code == 403
    assert tc.post(
        "/api/servers/import",
        json={"name": "Bad Imp", "archive_name": "srv.zip", "jarfile": "../paper.jar"},
        headers=CSRF,
    ).status_code == 403


# ---------- clonagem ----------

def test_clone_server_ok_running_limit_and_errors(env) -> None:
    tc, fake = env
    r = tc.post(f"/api/servers/{SRV}/clone", headers=CSRF)
    assert r.status_code == 201 and r.json()["source_server_id"] == SRV
    assert r.json()["new_server_id"] in fake.servers

    fake.running = True
    r_run = tc.post(f"/api/servers/{SRV}/clone", headers=CSRF)
    assert r_run.status_code == 409 and "Pare o servidor" in r_run.json()["detail"]
    fake.running = False

    fake.limit_reached = True
    r_lim = tc.post(f"/api/servers/{SRV}/clone", headers=CSRF)
    assert r_lim.status_code == 409 and "Limite" in r_lim.json()["detail"]
    fake.limit_reached = False

    assert tc.post(f"/api/servers/{MISSING}/clone", headers=CSRF).status_code == 404
    assert tc.post("/api/servers/not-a-uuid/clone", headers=CSRF).status_code == 400


# ---------- remocao com confirmacao reforcada ----------

def test_delete_server_requires_reinforced_confirmation_and_propagates_errors(env) -> None:
    tc, fake = env
    # sem confirm=true -> 400
    assert tc.request(
        "DELETE", f"/api/servers/{SRV}", json={"confirm": False, "confirm_server_name": "Survival Principal"}, headers=CSRF
    ).status_code == 400
    # nome errado -> 400
    assert tc.request(
        "DELETE", f"/api/servers/{SRV}", json={"confirm": True, "confirm_server_name": "Outro Nome"}, headers=CSRF
    ).status_code == 400
    assert SRV in fake.servers and fake.deleted == []

    # erro do Crafty nao vira sucesso (RNF-CON-02)
    fake.delete_error = httpx.Response(500, text="Traceback /crafty/servers/secret")
    fail = tc.request(
        "DELETE",
        f"/api/servers/{SRV}",
        json={"confirm": True, "confirm_server_name": "Survival Principal", "remove_files": True},
        headers=CSRF,
    )
    assert fail.status_code == 502 and "/crafty/" not in fail.text
    fake.delete_error = None

    # falso sucesso do Crafty (200 ok sem remover) -> 502 (RNF-CON-02)
    fake.swallow_delete = True
    ghost = tc.request(
        "DELETE",
        f"/api/servers/{SRV}",
        json={"confirm": True, "confirm_server_name": "Survival Principal", "remove_files": False},
        headers=CSRF,
    )
    assert ghost.status_code == 502 and SRV in fake.servers
    fake.swallow_delete = False
    fake.deleted.clear()

    # confirmacao correta -> 200 e propaga files=true
    ok = tc.request(
        "DELETE",
        f"/api/servers/{SRV}",
        json={"confirm": True, "confirm_server_name": "Survival Principal", "remove_files": True},
        headers=CSRF,
    )
    assert ok.status_code == 200 and ok.json() == {"status": "ok", "server_id": SRV, "removed_files": True}
    assert fake.deleted == [(SRV, "true")] and SRV not in fake.servers
    assert tc.request(
        "DELETE", f"/api/servers/{SRV}", json={"confirm": True, "confirm_server_name": "Survival Principal"}, headers=CSRF
    ).status_code == 404


# ---------- seguranca: 401, CSRF, 403 sem derrubar sessao ----------

def test_lifecycle_auth_csrf_and_403_keeps_session(env) -> None:
    tc, fake = env
    # 403 em servidor sem permissao nao derruba sessao
    assert tc.post(f"/api/servers/{NOPERM}/clone", headers=CSRF).status_code == 403
    assert tc.request(
        "DELETE", f"/api/servers/{NOPERM}", json={"confirm": True, "confirm_server_name": "x"}, headers=CSRF
    ).status_code == 403
    fake.can_create = False
    assert tc.get("/api/servers/catalog").status_code == 403
    assert tc.post("/api/servers", json={"name": "Sem Perm", "jar_type": "paper", "version": "1.21.4"}, headers=CSRF).status_code == 403
    assert tc.get("/api/auth/me").status_code == 200
    fake.can_create = True

    # CSRF obrigatorio em mutacoes
    bad_origin = {CSRF_HEADER_NAME: CSRF_HEADER_VALUE, "Origin": "https://evil.example"}
    for method, url, kwargs in (
        ("POST", "/api/servers", {"json": {"name": "No CSRF", "jar_type": "paper", "version": "1.21.4"}}),
        ("POST", "/api/servers/import/upload", {"params": {"filename": "a.zip"}, "content": b"x"}),
        ("POST", "/api/servers/import/inspect", {"json": {"archive_name": "a.zip"}}),
        ("POST", "/api/servers/import", {"json": {"name": "No CSRF", "archive_name": "a.zip", "jarfile": "a.jar"}}),
        ("POST", f"/api/servers/{SRV}/clone", {}),
        ("DELETE", f"/api/servers/{SRV}", {"json": {"confirm": True, "confirm_server_name": "Survival Principal"}}),
    ):
        assert tc.request(method, url, **kwargs).status_code == 403
        assert tc.request(method, url, headers=bad_origin, **kwargs).status_code == 403

    # sem sessao -> 401
    anon = TestClient(create_app(crafty_client=CraftyClient("https://crafty.local", transport=httpx.MockTransport(fake.handler))))
    assert anon.get("/api/servers/catalog").status_code == 401
    assert anon.post("/api/servers", json={"name": "Anon", "jar_type": "paper", "version": "1.21.4"}, headers=CSRF).status_code == 401
    assert anon.post(f"/api/servers/{SRV}/clone", headers=CSRF).status_code == 401
    assert anon.request("DELETE", f"/api/servers/{SRV}", json={"confirm": True, "confirm_server_name": "x"}, headers=CSRF).status_code == 401


def test_import_upload_rejects_bad_zip_slip_symlink_bomb_and_over_limit(env) -> None:
    tc, fake = env
    # M-F5-1: nao-ZIP (script disfarçado) -> 400, nao chama Crafty
    r_fake = tc.post("/api/servers/import/upload", params={"filename": "fake.zip"}, content=b"#!/bin/sh\nid\n", headers=CSRF)
    assert r_fake.status_code == 400 and "fake.zip" not in fake.uploads

    # M-F5-1: Zip Slip (../../evil.jar) -> 403
    slip_zip = _make_zip([("../../evil.jar", b"x", None)])
    r_slip = tc.post("/api/servers/import/upload", params={"filename": "slip.zip"}, content=slip_zip, headers=CSRF)
    assert r_slip.status_code == 403 and "slip.zip" not in fake.uploads

    # M-F5-1: symlink POSIX dentro do ZIP -> 403
    sym_zip = _make_zip([("link.jar", b"/etc/passwd", 0o120777)])
    r_sym = tc.post("/api/servers/import/upload", params={"filename": "sym.zip"}, content=sym_zip, headers=CSRF)
    assert r_sym.status_code == 403 and "sym.zip" not in fake.uploads

    # M-F5-1: zip-bomb (20 MiB de zeros comprimidos em poucos KB, razao > 100x) -> 413
    bomb_zip = _make_zip([("bomb.bin", b"\x00" * (20 * 1024 * 1024), None)])
    r_bomb = tc.post("/api/servers/import/upload", params={"filename": "bomb.zip"}, content=bomb_zip, headers=CSRF)
    assert r_bomb.status_code == 413 and "bomb.zip" not in fake.uploads

    # Duas-Caras: corte 413 > 100 MB (Content-Length declarado)
    r_big = tc.post(
        "/api/servers/import/upload",
        params={"filename": "big.zip"},
        content=b"x",
        headers={**CSRF, "Content-Length": str(100 * 1024 * 1024 + 1)},
    )
    assert r_big.status_code == 413 and "big.zip" not in fake.uploads
