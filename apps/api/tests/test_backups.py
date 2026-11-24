"""F2-04: gestao de backups (CP-09, RF-SRV-07, RNF-CON-02).

O Crafty falso reproduz os contratos reais do Crafty Controller 4.9.0:
- GET /api/v2/servers/{id}/backups/ devolve dict {backup_id: config} sem envelope status/data;
- POST /api/v2/servers/{id}/backups/ cria configuracao e retorna {"status": "ok"};
- PATCH/DELETE /api/v2/servers/{id}/backups/backup/{bid}/ atualiza/remove configuracao (default -> 405);
- POST /api/v2/servers/{id}/action/backup_server/{bid} enfileira backup manual;
- GET /panel/edit_backup?id={sid}&backup_id={bid} lista arquivos na tabela #backup_table;
- GET /api/v2/servers/{id}/backups/backup/{bid}/download/{file} faz download em stream;
- POST /api/v2/servers/{id}/backups/backup/{bid}/ dispara restauracao;
- DELETE /api/v2/servers/{id}/backups/backup/{bid}/files/ remove arquivo de backup.
"""
import json
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from app.crafty_client import (
    CraftyClient,
    CraftyError,
    normalize_backup_config,
    parse_backup_files_page,
    validate_backup_filename,
)
from app.main import CSRF_HEADER_NAME, CSRF_HEADER_VALUE, create_app

SRV = "11111111-2222-4333-8444-555555555555"
NOPERM = "99999999-2222-4333-8444-555555555555"
BK_DEFAULT = "aaaa1111-2222-4333-8444-555555555555"
BK_SNAP = "bbbb2222-2222-4333-8444-555555555555"
BK_MISSING = "cccc3333-2222-4333-8444-555555555555"
TOKEN = "crafty-secret-jwt-backup"
CSRF = {CSRF_HEADER_NAME: CSRF_HEADER_VALUE, "Origin": "http://localhost:5173"}
ZIP_NAME = "2026-11-24_00-15-00.zip"
SNAP_NAME = "2026-11-24-00-20-00.manifest"


def _render_panel(files: list[tuple[str, str]]) -> str:
    rows = "".join(
        f"<tr><td><button data-file=\"{name}\">dl</button></td><td>{name}</td><td>{size}</td></tr>"
        for name, size in files
    )
    return f"<html><body><table id=\"backup_table\"><tbody>{rows}</tbody></table></body></html>"


class FakeCraftyBackups:
    def __init__(self) -> None:
        self.superuser = True
        self.server_root = f"/crafty/servers/{SRV}"
        self.backups: dict[str, dict] = {
            BK_DEFAULT: {
                "backup_id": BK_DEFAULT,
                "backup_name": "Default Backup",
                "backup_location": f"/crafty/backups/{SRV}",
                "excluded_dirs": f"/crafty/servers/{SRV}/cache,/outside/secret",
                "max_backups": 5,
                "server_id": SRV,
                "compress": True,
                "shutdown": False,
                "before": "save-off",
                "after": "save-on",
                "default": True,
                "enabled": True,
                "backup_type": "zip_vault",
            },
            BK_SNAP: {
                "backup_id": BK_SNAP,
                "backup_name": "Snapshot Daily",
                "backup_location": f"/crafty/backups/{SRV}",
                "excluded_dirs": "",
                "max_backups": 3,
                "server_id": SRV,
                "compress": False,
                "shutdown": True,
                "before": "",
                "after": "",
                "default": False,
                "enabled": True,
                "backup_type": "snapshot",
            },
        }
        self.files: dict[str, dict[str, bytes]] = {
            BK_DEFAULT: {ZIP_NAME: b"PK\x03\x04fake-zip-payload"},
            BK_SNAP: {SNAP_NAME: b"manifest-data"},
        }
        self.created_payloads: list[dict] = []
        self.patched_payloads: list[tuple[str, dict]] = []
        self.run_calls: list[str] = []
        self.restore_calls: list[tuple[str, dict]] = []
        self.delete_file_calls: list[tuple[str, dict]] = []
        self.panel_override: httpx.Response | None = None
        self.download_override: httpx.Response | None = None
        self.restore_error: httpx.Response | None = None
        self.run_error: httpx.Response | None = None
        self.swallow_create = False
        self.swallow_delete_config = False
        self.swallow_delete_file = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method

        if path == "/api/v2/auth/login":
            return httpx.Response(200, json={"status": "ok", "data": {"token": TOKEN}})

        if path == "/panel/edit_backup" and method == "GET":
            if request.headers.get("Cookie") != f"token={TOKEN}":
                return httpx.Response(302, headers={"location": "/login"})
            if self.panel_override is not None:
                return self.panel_override
            sid = request.url.params.get("id")
            bid = request.url.params.get("backup_id")
            if sid == NOPERM:
                return httpx.Response(403, text="Forbidden")
            if sid != SRV or bid not in self.backups:
                return httpx.Response(404, text="Not Found")
            entries = [(n, f"{len(b)} B") for n, b in self.files.get(bid, {}).items()]
            return httpx.Response(200, text=_render_panel(entries), headers={"content-type": "text/html"})

        if request.headers.get("Authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401, json={"status": "error", "error": "INVALID_TOKEN"})
        if path == "/api/v2/users/@me":
            return httpx.Response(200, json={"status": "ok", "data": {"user_id": 1, "username": "admin", "superuser": self.superuser}})

        if path == f"/api/v2/servers/{NOPERM}" or path.startswith(f"/api/v2/servers/{NOPERM}/"):
            return httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED", "error_data": "insufficientPerms"})

        base = f"/api/v2/servers/{SRV}"
        if path == base and method == "GET":
            return httpx.Response(200, json={"status": "ok", "data": {"server_id": SRV, "path": self.server_root}})

        if path == f"{base}/backups/" and method == "GET":
            return httpx.Response(200, json=self.backups)

        if path == f"{base}/backups/" and method == "POST":
            body = json.loads(request.content)
            self.created_payloads.append(body)
            if not self.swallow_create:
                new_id = str(uuid.uuid4())
                self.backups[new_id] = {
                    "backup_id": new_id,
                    "backup_name": body["backup_name"],
                    "backup_location": body.get("backup_location", f"/crafty/backups/{SRV}"),
                    "excluded_dirs": ",".join(body.get("excluded_dirs", [])),
                    "max_backups": body.get("max_backups", 0),
                    "server_id": SRV,
                    "compress": body.get("compress", False),
                    "shutdown": body.get("shutdown", False),
                    "before": body.get("before", ""),
                    "after": body.get("after", ""),
                    "default": False,
                    "enabled": True,
                    "backup_type": body.get("backup_type", "zip_vault"),
                }
                self.files[new_id] = {}
            return httpx.Response(200, json={"status": "ok"})

        if path.startswith(f"{base}/action/backup_server/") and method == "POST":
            bid = path.rsplit("/", 1)[-1]
            self.run_calls.append(bid)
            if self.run_error is not None:
                return self.run_error
            return httpx.Response(200, json={"status": "ok"})

        prefix = f"{base}/backups/backup/"
        if path.startswith(prefix):
            rest = path[len(prefix) :]
            parts = rest.split("/")
            bid = parts[0]
            tail = "/".join(parts[1:]).rstrip("/")

            if tail == "" and method == "PATCH":
                body = json.loads(request.content)
                self.patched_payloads.append((bid, body))
                cfg = self.backups[bid]
                for k, v in body.items():
                    cfg[k] = ",".join(v) if k == "excluded_dirs" else v
                return httpx.Response(200, json={"status": "ok"})

            if tail == "" and method == "DELETE":
                if self.backups[bid].get("default"):
                    return httpx.Response(405, json={"status": "error", "error": "NOT_ALLOWED", "error_data": "Cannot delete default backup"})
                if not self.swallow_delete_config:
                    self.backups.pop(bid, None)
                    self.files.pop(bid, None)
                return httpx.Response(200, json={"status": "ok"})

            if tail == "" and method == "POST":
                body = json.loads(request.content)
                self.restore_calls.append((bid, body))
                if self.restore_error is not None:
                    return self.restore_error
                return httpx.Response(200, json={"status": "ok"})

            if tail == "files" and method == "DELETE":
                body = json.loads(request.content)
                self.delete_file_calls.append((bid, body))
                if not self.swallow_delete_file:
                    self.files.get(bid, {}).pop(body["filename"], None)
                return httpx.Response(200, json={"status": "ok"})

            if tail.startswith("download/") and method == "GET":
                fname = tail[len("download/") :]
                if self.download_override is not None:
                    return self.download_override
                data = self.files.get(bid, {}).get(fname)
                if data is None:
                    return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND", "error_data": "File does not exist"})
                return httpx.Response(
                    200,
                    content=data,
                    headers={"content-type": "application/zip", "content-length": str(len(data))},
                )

        return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})


@pytest.fixture()
def env():
    fake = FakeCraftyBackups()
    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(fake.handler))
    tc = TestClient(create_app(crafty_client=client))
    assert tc.post("/api/auth/login", json={"username": "admin", "password": "s"}, headers=CSRF).status_code == 200
    return tc, fake


def B(sid: str = SRV, tail: str = "") -> str:
    return f"/api/servers/{sid}/backups{tail}"


# ---------- validadores e parser ----------

def test_validate_backup_filename_strict_and_traversal() -> None:
    assert validate_backup_filename(ZIP_NAME, "zip_vault") == ZIP_NAME
    assert validate_backup_filename(SNAP_NAME, "snapshot") == SNAP_NAME

    for bad in ("../2026-11-24_00-15-00.zip", "a/b.zip", "a\\b.zip", "C:a.zip", "~a.zip", "2026..zip"):
        with pytest.raises(CraftyError) as ei:
            validate_backup_filename(bad, "zip_vault")
        assert ei.value.status_code == 403

    for bad in ("", "outro.zip", SNAP_NAME, "2026-11-24_00-15-00.zip\n", "2026-11-24_00-15-00.zip\x00"):
        with pytest.raises(CraftyError) as ei:
            validate_backup_filename(bad, "zip_vault")
        assert ei.value.status_code == 400


def test_parse_backup_files_page_filters_invalid_rows() -> None:
    html = _render_panel([(ZIP_NAME, "12.5 MB"), ("../evil.zip", "1 B"), ("random.txt", "2 B")])
    assert parse_backup_files_page(html, "zip_vault") == [{"name": ZIP_NAME, "size": "12.5 MB"}]
    assert parse_backup_files_page("<html><body>no table</body></html>", "zip_vault") is None


def test_normalize_backup_config_hides_location_and_relativizes_exclusions() -> None:
    out = normalize_backup_config(
        {
            "backup_id": BK_DEFAULT,
            "backup_name": "Default",
            "backup_location": "/crafty/backups/secret",
            "excluded_dirs": "/crafty/servers/s1/logs,/crafty/servers/s1/a/b,/other/path",
            "max_backups": 4,
            "compress": True,
            "shutdown": False,
            "before": "say hi",
            "after": "",
            "default": True,
            "enabled": True,
            "backup_type": "zip_vault",
        },
        "/crafty/servers/s1",
    )
    assert "backup_location" not in out
    assert out["excluded_dirs"] == ["logs", "a/b"]


# ---------- CRUD de configuracoes ----------

def test_list_and_get_backup_configs(env) -> None:
    tc, _ = env
    r = tc.get(B())
    assert r.status_code == 200
    body = r.json()
    assert body["server_id"] == SRV and len(body["backups"]) == 2
    assert "/crafty/" not in r.text
    default_cfg = next(b for b in body["backups"] if b["backup_id"] == BK_DEFAULT)
    assert default_cfg["excluded_dirs"] == ["cache"]
    assert "backup_location" not in default_cfg

    g = tc.get(B(tail=f"/{BK_DEFAULT}"))
    assert g.status_code == 200 and g.json()["backup"]["backup_name"] == "Default Backup"
    assert tc.get(B(tail=f"/{BK_MISSING}")).status_code == 404
    assert tc.get(B(tail="/not-a-uuid")).status_code == 400


def test_create_update_delete_backup_config(env) -> None:
    tc, fake = env
    # superuser: BFF reutiliza backup_location da configuracao padrao
    r = tc.post(
        B(),
        json={
            "backup_name": "Semanal",
            "backup_type": "zip_vault",
            "max_backups": 7,
            "compress": True,
            "excluded_dirs": ["logs", "world/cache"],
        },
        headers=CSRF,
    )
    assert r.status_code == 201
    created = r.json()["backup"]
    bid = created["backup_id"]
    assert created["backup_name"] == "Semanal"
    assert created["excluded_dirs"] == ["logs", "world/cache"]
    assert fake.created_payloads[-1]["backup_location"] == f"/crafty/backups/{SRV}"
    assert fake.created_payloads[-1]["excluded_dirs"] == [
        f"/crafty/servers/{SRV}/logs",
        f"/crafty/servers/{SRV}/world/cache",
    ]

    # nao-superuser: BFF nao envia backup_location
    fake.superuser = False
    r2 = tc.post(B(), json={"backup_name": "Usuario Comum", "max_backups": 2}, headers=CSRF)
    assert r2.status_code == 201
    assert "backup_location" not in fake.created_payloads[-1]

    # patch
    p = tc.patch(
        B(tail=f"/{bid}"),
        json={"backup_name": "Semanal Editado", "max_backups": 10, "excluded_dirs": ["tmp"]},
        headers=CSRF,
    )
    assert p.status_code == 200
    assert p.json()["backup"]["backup_name"] == "Semanal Editado"
    assert p.json()["backup"]["excluded_dirs"] == ["tmp"]
    assert tc.patch(B(tail=f"/{bid}"), json={}, headers=CSRF).status_code == 400

    # delete nao-padrao ok; delete padrao bloqueado com 409
    assert tc.delete(B(tail=f"/{bid}"), headers=CSRF).status_code == 200
    assert tc.get(B(tail=f"/{bid}")).status_code == 404
    assert tc.delete(B(tail=f"/{BK_DEFAULT}"), headers=CSRF).status_code == 409


def test_create_and_patch_reject_forbidden_and_traversal_fields(env) -> None:
    tc, _ = env
    assert tc.post(B(), json={"backup_name": "Bad", "backup_location": "/tmp/x"}, headers=CSRF).status_code == 422
    assert tc.post(B(), json={"backup_name": "Bad", "backup_type": "tar"}, headers=CSRF).status_code == 422
    assert tc.post(B(), json={"backup_name": "ab"}, headers=CSRF).status_code == 422
    assert tc.post(B(), json={"backup_name": "Bad", "before": "say oi\nstop"}, headers=CSRF).status_code == 422
    assert tc.post(B(), json={"backup_name": "Bad", "excluded_dirs": ["../etc"]}, headers=CSRF).status_code == 403
    assert tc.post(B(), json={"backup_name": "Bad", "excluded_dirs": ["a,b"]}, headers=CSRF).status_code == 400
    assert tc.post(B(), json={"backup_name": "Bad", "excluded_dirs": ["a" * 257]}, headers=CSRF).status_code == 400
    assert tc.patch(B(tail=f"/{BK_DEFAULT}"), json={"backup_location": "/tmp"}, headers=CSRF).status_code == 422
    assert tc.patch(B(tail=f"/{BK_DEFAULT}"), json={"backup_type": "snapshot"}, headers=CSRF).status_code == 422


def test_silent_upstream_noops_fail_loudly_rnf_con_02(env) -> None:
    tc, fake = env
    fake.swallow_create = True
    assert tc.post(B(), json={"backup_name": "Fantasma"}, headers=CSRF).status_code == 502
    fake.swallow_create = False

    fake.swallow_delete_config = True
    assert tc.delete(B(tail=f"/{BK_SNAP}"), headers=CSRF).status_code == 502
    fake.swallow_delete_config = False

    fake.swallow_delete_file = True
    assert tc.delete(B(tail=f"/{BK_DEFAULT}/files"), params={"file": ZIP_NAME}, headers=CSRF).status_code == 502


# ---------- arquivos, execucao manual, download e restauracao ----------

def test_list_files_run_download_restore_and_delete_file(env) -> None:
    tc, fake = env
    lf = tc.get(B(tail=f"/{BK_DEFAULT}/files"))
    assert lf.status_code == 200
    assert lf.json()["files"] == [{"name": ZIP_NAME, "size": f"{len(fake.files[BK_DEFAULT][ZIP_NAME])} B"}]

    # disparo manual -> 202 accepted
    run = tc.post(B(tail=f"/{BK_DEFAULT}/run"), headers=CSRF)
    assert run.status_code == 202 and run.json()["status"] == "accepted"
    assert fake.run_calls == [BK_DEFAULT]

    # download seguro em stream + headers obrigatorios
    dl = tc.get(B(tail=f"/{BK_DEFAULT}/download"), params={"file": ZIP_NAME})
    assert dl.status_code == 200
    assert dl.content == fake.files[BK_DEFAULT][ZIP_NAME]
    assert dl.headers["content-type"] == "application/octet-stream"
    assert dl.headers["content-disposition"] == f'attachment; filename="{ZIP_NAME}"'
    assert dl.headers["x-content-type-options"] == "nosniff"
    assert dl.headers["cache-control"] == "no-store"
    assert dl.headers["content-length"] == str(len(fake.files[BK_DEFAULT][ZIP_NAME]))

    # snapshot nao suporta download
    assert tc.get(B(tail=f"/{BK_SNAP}/download"), params={"file": SNAP_NAME}).status_code == 400

    # restore exige confirm=true e propaga in_place
    assert tc.post(B(tail=f"/{BK_DEFAULT}/restore"), json={"filename": ZIP_NAME}, headers=CSRF).status_code == 400
    res = tc.post(
        B(tail=f"/{BK_DEFAULT}/restore"),
        json={"filename": ZIP_NAME, "in_place": True, "confirm": True},
        headers=CSRF,
    )
    assert res.status_code == 202 and res.json()["status"] == "accepted" and res.json()["in_place"] is True
    assert fake.restore_calls == [(BK_DEFAULT, {"filename": ZIP_NAME, "inPlace": True})]

    # delete arquivo de backup
    d = tc.delete(B(tail=f"/{BK_DEFAULT}/files"), params={"file": ZIP_NAME}, headers=CSRF)
    assert d.status_code == 200 and d.json()["file"] == ZIP_NAME
    assert tc.delete(B(tail=f"/{BK_DEFAULT}/files"), params={"file": ZIP_NAME}, headers=CSRF).status_code == 404


def test_download_forces_octet_stream_and_handles_upstream_errors(env) -> None:
    tc, fake = env
    # B-F4-1: resposta text/html ou redirect 302 do Crafty e rejeitada
    fake.download_override = httpx.Response(200, content=b"<script>x</script>", headers={"content-type": "text/html"})
    assert tc.get(B(tail=f"/{BK_DEFAULT}/download"), params={"file": ZIP_NAME}).status_code == 502

    fake.download_override = httpx.Response(302, headers={"location": "/login"})
    assert tc.get(B(tail=f"/{BK_DEFAULT}/download"), params={"file": ZIP_NAME}).status_code == 401

    fake.download_override = httpx.Response(302, headers={"location": "/panel/dashboard"})
    assert tc.get(B(tail=f"/{BK_DEFAULT}/download"), params={"file": ZIP_NAME}).status_code == 403

    fake.download_override = httpx.Response(200, content=b"PK\x03\x04ok", headers={"content-type": "application/zip"})
    r = tc.get(B(tail=f"/{BK_DEFAULT}/download"), params={"file": ZIP_NAME})
    assert r.status_code == 200 and r.headers["content-type"] == "application/octet-stream"

    fake.download_override = httpx.Response(404, json={"status": "error", "error": "NOT_FOUND", "error_data": "missing"})
    assert tc.get(B(tail=f"/{BK_DEFAULT}/download"), params={"file": ZIP_NAME}).status_code == 404

    fake.download_override = httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED", "error_data": "perm"})
    assert tc.get(B(tail=f"/{BK_DEFAULT}/download"), params={"file": ZIP_NAME}).status_code == 403


def test_restore_and_run_propagate_crafty_failures(env) -> None:
    tc, fake = env
    fake.restore_error = httpx.Response(500, text="Internal Server Error")
    r = tc.post(B(tail=f"/{BK_DEFAULT}/restore"), json={"filename": ZIP_NAME, "confirm": True}, headers=CSRF)
    assert r.status_code == 502 and TOKEN not in r.text

    fake.run_error = httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED", "error_data": "no cmd perm"})
    r2 = tc.post(B(tail=f"/{BK_DEFAULT}/run"), headers=CSRF)
    assert r2.status_code == 403
    assert tc.get("/api/auth/me").status_code == 200  # 403 nao derruba sessao


def test_path_traversal_and_panel_errors(env) -> None:
    tc, fake = env
    assert tc.get(B(tail=f"/{BK_DEFAULT}/download"), params={"file": "../secret.zip"}).status_code == 403
    assert tc.delete(B(tail=f"/{BK_DEFAULT}/files"), params={"file": "../secret.zip"}, headers=CSRF).status_code == 403
    assert tc.post(
        B(tail=f"/{BK_DEFAULT}/restore"),
        json={"filename": "../secret.zip", "confirm": True},
        headers=CSRF,
    ).status_code == 403
    assert fake.delete_file_calls == [] and fake.restore_calls == []

    fake.panel_override = httpx.Response(302, headers={"location": "/login"})
    assert tc.get(B(tail=f"/{BK_DEFAULT}/files")).status_code == 401
    fake.panel_override = httpx.Response(302, headers={"location": "/panel/dashboard"})
    assert tc.get(B(tail=f"/{BK_DEFAULT}/files")).status_code == 403
    fake.panel_override = httpx.Response(200, text="<html>sem tabela</html>")
    assert tc.get(B(tail=f"/{BK_DEFAULT}/files")).status_code == 502


# ---------- seguranca: 401, CSRF, 403 sem derrubar sessao, UUID ----------

def test_auth_csrf_permissions_and_uuid_validation(env) -> None:
    tc, fake = env
    # 403 do Crafty sem derrubar sessao
    assert tc.get(B(sid=NOPERM)).status_code == 403
    assert tc.post(B(sid=NOPERM), json={"backup_name": "Sem Perm"}, headers=CSRF).status_code == 403
    assert tc.get("/api/auth/me").status_code == 200

    # UUID invalido
    assert tc.get(B(sid="bad-uuid")).status_code == 400
    assert tc.post(B(tail="/bad-uuid/run"), headers=CSRF).status_code == 400

    # CSRF obrigatorio em mutacoes
    bad_origin = {CSRF_HEADER_NAME: CSRF_HEADER_VALUE, "Origin": "https://evil.example"}
    for method, url, kwargs in (
        ("post", B(), {"json": {"backup_name": "Sem CSRF"}}),
        ("patch", B(tail=f"/{BK_DEFAULT}"), {"json": {"max_backups": 2}}),
        ("delete", B(tail=f"/{BK_SNAP}"), {}),
        ("post", B(tail=f"/{BK_DEFAULT}/run"), {}),
        ("post", B(tail=f"/{BK_DEFAULT}/restore"), {"json": {"filename": ZIP_NAME, "confirm": True}}),
        ("delete", B(tail=f"/{BK_DEFAULT}/files"), {"params": {"file": ZIP_NAME}}),
    ):
        assert getattr(tc, method)(url, **kwargs).status_code == 403
        assert getattr(tc, method)(url, headers=bad_origin, **kwargs).status_code == 403

    # sem sessao -> 401
    anon = TestClient(create_app(crafty_client=CraftyClient("https://crafty.local", transport=httpx.MockTransport(fake.handler))))
    assert anon.get(B()).status_code == 401
    assert anon.get(B(tail=f"/{BK_DEFAULT}/files")).status_code == 401
    assert anon.get(B(tail=f"/{BK_DEFAULT}/download"), params={"file": ZIP_NAME}).status_code == 401
    assert anon.post(B(), json={"backup_name": "Anon"}, headers=CSRF).status_code == 401
    assert anon.post(B(tail=f"/{BK_DEFAULT}/run"), headers=CSRF).status_code == 401
