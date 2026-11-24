"""F2-03: gerenciador de arquivos, configuracoes e sanitizacao de logs (BUG-F2-01).

O Crafty falso imita os formatos observados no Crafty 4.9.0 real:
- listagem/leitura: POST /files com {"page","path"};
- sem permissao de arquivos: HTTP 400 + error NOT_AUTHORIZED;
- item ja existente: HTTP 400 + error "FILE EXISTS";
- caminho inexistente: HTTP 500 (traceback) -> o BFF checa antes e devolve 404;
- salvar com modified_epoch velho e overwrite=false: HTTP 409 sem corpo.
"""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.crafty_client import CraftyClient, CraftyError, normalize_relative_path, sanitize_log_line, validate_entry_name
from app.main import (
    CSRF_HEADER_NAME,
    CSRF_HEADER_VALUE,
    MAX_TEXT_FILE_BYTES,
    MAX_UPLOAD_BYTES,
    _translate_crafty_ws_message,
    create_app,
)

SRV = "11111111-2222-4333-8444-555555555555"
NOPERM = "99999999-2222-4333-8444-555555555555"
TOKEN = "crafty-secret-jwt"
CSRF = {CSRF_HEADER_NAME: CSRF_HEADER_VALUE, "Origin": "http://localhost:5173"}


class FakeCrafty:
    def __init__(self) -> None:
        self.files: dict[str, str] = {"server.properties": "motd=ola\n", "config/a.yml": "x: 1\n"}
        self.dirs: set[str] = {"config"}
        self.uploads: dict[str, bytes] = {}
        self.file_calls: list[tuple[str, str, str]] = []
        self.config_patches: list[dict] = []
        self.epoch = 1000.0
        self.absolute_paths = False
        self.download_override: tuple[bytes, str] | None = None
        self.logs = [
            '<span class="x">[INFO]</span> disse &quot;oi&quot; &#x27;ok&#x27;<br />',
            "linha &lt;limpa&gt; &amp; simples",
        ]

    def _children(self, base: str) -> dict:
        prefix = f"{base}/" if base else ""
        out: dict[str, dict] = {}
        for d in sorted(self.dirs):
            if d.startswith(prefix) and "/" not in d[len(prefix):] and d != base:
                out[d[len(prefix):]] = {"path": d, "dir": True, "modified": "2026/11/23 10:00"}
        for f, c in sorted(self.files.items()):
            if f.startswith(prefix) and "/" not in f[len(prefix):]:
                out[f[len(prefix):]] = {
                    "path": f"/crafty/servers/{SRV}/{f}" if self.absolute_paths else f, "dir": False, "size": f"{len(c)}.0B", "modified": "2026/11/23 10:00",
                    "can_open": True, "mime": "text/plain",
                }
        out["root_path"] = {"path": "/crafty/servers/x"}
        return out

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        if path == "/api/v2/auth/login":
            return httpx.Response(200, json={"status": "ok", "data": {"token": TOKEN}})
        if request.headers.get("Authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401, json={"status": "error", "error": "INVALID_TOKEN"})
        if path == "/api/v2/users/@me":
            return httpx.Response(200, json={"status": "ok", "data": {"user_id": 1, "username": "admin"}})

        if path == f"/api/v2/servers/{NOPERM}" or path.startswith(f"/api/v2/servers/{NOPERM}/"):
            return httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED", "error_data": "perm"})

        base = f"/api/v2/servers/{SRV}"
        if path == f"{base}/logs":
            assert request.url.params["html"] == "false"
            return httpx.Response(200, json={"status": "ok", "data": self.logs})
        if path == base and method == "PATCH":
            self.config_patches.append(json.loads(request.content))
            return httpx.Response(200, json={"status": "ok"})

        if not path.startswith(f"{base}/files"):
            return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})

        body = json.loads(request.content) if request.content and "json" in request.headers.get("content-type", "") else {}
        self.file_calls.append((method, path, json.dumps(body)))
        sub = path[len(f"{base}/files"):]

        if sub == "" and method == "POST":
            p = body["path"]
            if p in self.files:
                return httpx.Response(200, json={"status": "ok", "data": {
                    "content": self.files[p],
                    "attributes": {"mime": "text/plain", "size": "1.0B", "modified_epoch": self.epoch},
                }})
            if p == "" or p in self.dirs:
                return httpx.Response(200, json={"status": "ok", "data": self._children(p)})
            return httpx.Response(500, text="Traceback ...")
        if sub == "" and method == "PATCH":
            p = body["path"]
            if "modified_epoch" in body and body.get("overwrite") is False and body["modified_epoch"] != self.epoch:
                return httpx.Response(409)
            self.files[p] = body["contents"]
            self.epoch += 1
            return httpx.Response(200, json={"status": "ok", "data": {"attributes": {"size": "1.0B", "modified_epoch": self.epoch}}})
        if sub == "" and method == "DELETE":
            for obj in body["file_system_objects"]:
                f = obj["filename"]
                self.files.pop(f, None)
                self.dirs.discard(f)
            return httpx.Response(200, json={"status": "ok"})
        if sub == "/create" and method == "PUT":
            full = f"{body['parent']}/{body['name']}" if body["parent"] else body["name"]
            if full in self.files or full in self.dirs:
                return httpx.Response(400, json={"status": "error", "error": "FILE EXISTS", "error_data": "Item already exists in file tree"})
            if body.get("directory"):
                self.dirs.add(full)
            else:
                self.files[full] = ""
            return httpx.Response(200, json={"status": "ok"})
        if sub == "/create" and method == "PATCH":
            parent = body["path"].rpartition("/")[0]
            new = f"{parent}/{body['new_name']}" if parent else body["new_name"]
            self.files[new] = self.files.pop(body["path"])
            return httpx.Response(200, json={"status": "ok"})
        if sub == "/upload" and method == "POST":
            h = request.headers
            self.uploads[f"{h['location']}/{h['filename']}".lstrip("/")] = request.content
            return httpx.Response(200, json={"status": "ok"})
        if sub.endswith("/download") and method == "GET":
            rel = sub[1:-len("/download")]
            if self.download_override is not None:
                data, ctype = self.download_override
                return httpx.Response(200, content=data, headers={"content-type": ctype})
            if rel not in self.files:
                return httpx.Response(404, json={"status": "error", "error": "File not found", "error_data": "x"})
            return httpx.Response(200, content=self.files[rel].encode(), headers={"content-type": "application/octet-stream"})
        return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})


@pytest.fixture()
def env():
    fake = FakeCrafty()
    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(fake.handler))
    tc = TestClient(create_app(crafty_client=client))
    assert tc.post("/api/auth/login", json={"username": "admin", "password": "s"}, headers=CSRF).status_code == 200
    return tc, fake


def F(sid: str = SRV, tail: str = "") -> str:
    return f"/api/servers/{sid}/files{tail}"


# ---------- CRUD ----------

def test_list_read_save_roundtrip(env) -> None:
    tc, fake = env
    r = tc.get(F())
    assert r.status_code == 200
    names = [e["name"] for e in r.json()["entries"]]
    assert names == ["config", "server.properties"]  # pastas primeiro, sem root_path
    assert r.json()["entries"][0]["is_dir"] is True and r.json()["entries"][0]["size"] is None

    r = tc.get(F(tail="/content"), params={"path": "config/a.yml"})
    assert r.status_code == 200 and r.json()["content"] == "x: 1\n"
    assert r.json()["attributes"]["modified_epoch"] == 1000.0

    r = tc.put(F(tail="/content"), json={"path": "server.properties", "content": "motd=novo\n"}, headers=CSRF)
    assert r.status_code == 200
    assert fake.files["server.properties"] == "motd=novo\n"

    r = tc.get(F(), params={"path": "config"})
    assert [e["path"] for e in r.json()["entries"]] == ["config/a.yml"]


def test_save_conflict_returns_409(env) -> None:
    tc, _ = env
    r = tc.put(
        F(tail="/content"),
        json={"path": "server.properties", "content": "x", "modified_epoch": 1.0, "overwrite": False},
        headers=CSRF,
    )
    assert r.status_code == 409
    assert "modificado" in r.json()["detail"]


def test_create_rename_delete_and_conflicts(env) -> None:
    tc, fake = env
    assert tc.post(F(tail="/create"), json={"parent": "", "name": "novo.txt"}, headers=CSRF).json()["path"] == "novo.txt"
    dup = tc.post(F(tail="/create"), json={"parent": "", "name": "novo.txt"}, headers=CSRF)
    assert dup.status_code == 409 and "Já existe" in dup.json()["detail"]
    d = tc.post(F(tail="/create"), json={"parent": "config", "name": "sub", "is_dir": True}, headers=CSRF)
    assert d.status_code == 200 and "config/sub" in fake.dirs

    r = tc.patch(F(tail="/rename"), json={"path": "novo.txt", "new_name": "outro.txt"}, headers=CSRF)
    assert r.status_code == 200 and r.json()["new_path"] == "outro.txt"
    assert "outro.txt" in fake.files and "novo.txt" not in fake.files

    assert tc.delete(F(), params={"path": "outro.txt"}, headers=CSRF).status_code == 200
    assert "outro.txt" not in fake.files


def test_missing_paths_become_404_without_calling_crafty_mutation(env) -> None:
    tc, fake = env
    assert tc.get(F(tail="/content"), params={"path": "nada.txt"}).status_code == 404
    assert tc.delete(F(), params={"path": "nada.txt"}, headers=CSRF).status_code == 404
    assert tc.patch(F(tail="/rename"), json={"path": "nada.txt", "new_name": "x"}, headers=CSRF).status_code == 404
    assert not any(c[0] in ("DELETE",) for c in fake.file_calls)


def test_read_directory_as_file_is_400(env) -> None:
    tc, _ = env
    r = tc.get(F(tail="/content"), params={"path": "config"})
    assert r.status_code == 400


def test_upload_and_download(env) -> None:
    tc, fake = env
    r = tc.post(F(tail="/upload"), params={"filename": "up.bin", "path": "config"}, content=b"\x00\x01dados", headers=CSRF)
    assert r.status_code == 200 and r.json() == {
        "status": "ok", "server_id": SRV, "path": "config/up.bin", "size": 7,
    }
    assert fake.uploads["config/up.bin"] == b"\x00\x01dados"

    r = tc.get(F(tail="/download"), params={"path": "server.properties"})
    assert r.status_code == 200 and r.content == b"motd=ola\n"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert 'filename="server.properties"' in r.headers["content-disposition"]

    assert tc.get(F(tail="/download"), params={"path": "nada.bin"}).status_code == 404


def test_download_unicode_filename_header_is_safe(env) -> None:
    tc, fake = env
    fake.files["日本.txt"] = "a"
    r = tc.get(F(tail="/download"), params={"path": "日本.txt"})
    assert r.status_code == 200
    assert "filename*=UTF-8''%E6%97%A5%E6%9C%AC.txt" in r.headers["content-disposition"]


# ---------- limites ----------

def test_size_limits(env) -> None:
    tc, fake = env
    big = "a" * (MAX_TEXT_FILE_BYTES + 1)
    assert tc.put(F(tail="/content"), json={"path": "x.txt", "content": big}, headers=CSRF).status_code == 413
    assert tc.post(
        F(tail="/upload"), params={"filename": "g.bin"}, content=b"0" * (MAX_UPLOAD_BYTES + 1), headers=CSRF
    ).status_code == 413
    assert not fake.uploads
    fake.files["grande.txt"] = big
    assert tc.get(F(tail="/content"), params={"path": "grande.txt"}).status_code == 413


# ---------- path traversal ----------

BAD_PATHS = [
    ("../etc/passwd", 403),
    ("config/../../x", 403),
    ("/etc/passwd", 403),
    ("C:/Windows/win.ini", 403),
    ("C:\\Windows", 403),
    ("config\\a.yml", 403),
    ("~/x", 403),
    ("a\x00b", 400),
    ("a//b", 400),
    ("./a", 400),
]


@pytest.mark.parametrize("bad,expected", BAD_PATHS)
def test_traversal_rejected_on_every_route_before_reaching_crafty(env, bad: str, expected: int) -> None:
    tc, fake = env
    before = len(fake.file_calls)
    results = [
        tc.get(F(), params={"path": bad}),
        tc.get(F(tail="/content"), params={"path": bad}),
        tc.get(F(tail="/download"), params={"path": bad}),
        tc.delete(F(), params={"path": bad}, headers=CSRF),
        tc.put(F(tail="/content"), json={"path": bad, "content": "x"}, headers=CSRF),
        tc.post(F(tail="/create"), json={"parent": bad, "name": "n"}, headers=CSRF),
        tc.patch(F(tail="/rename"), json={"path": bad, "new_name": "n"}, headers=CSRF),
        tc.post(F(tail="/upload"), params={"filename": "n", "path": bad}, content=b"x", headers=CSRF),
    ]
    # listagem aceita "" mas nao valores invalidos
    assert [r.status_code for r in results] == [expected] * len(results), [r.text for r in results]
    assert len(fake.file_calls) == before, "nenhuma chamada deve chegar ao Crafty"


@pytest.mark.parametrize("name", ["../x", "a/b", "a\\b", "..", ".", "C:x", "", "  ", "a\x00b"])
def test_invalid_entry_names_rejected(env, name: str) -> None:
    tc, fake = env
    before = len(fake.file_calls)
    r1 = tc.post(F(tail="/create"), json={"parent": "", "name": name}, headers=CSRF)
    r2 = tc.patch(F(tail="/rename"), json={"path": "server.properties", "new_name": name}, headers=CSRF)
    r3 = tc.post(F(tail="/upload"), params={"filename": name}, content=b"x", headers=CSRF)
    for r in (r1, r2, r3):
        assert r.status_code in (400, 403, 422), r.text
    assert len(fake.file_calls) == before


def test_normalize_helpers() -> None:
    assert normalize_relative_path("a/b/", allow_empty=False) == "a/b"
    assert normalize_relative_path("", allow_empty=True) == ""
    with pytest.raises(CraftyError):
        normalize_relative_path("", allow_empty=False)
    assert validate_entry_name("  ok.txt ") == "ok.txt"


# ---------- seguranca: sessao, CSRF, UUID, permissao ----------

MUTATING = [
    ("put", "/content", {"json": {"path": "a", "content": "b"}}),
    ("post", "/create", {"json": {"parent": "", "name": "n"}}),
    ("patch", "/rename", {"json": {"path": "server.properties", "new_name": "n"}}),
    ("delete", "", {"params": {"path": "server.properties"}}),
    ("post", "/upload", {"params": {"filename": "n"}, "content": b"x"}),
]


@pytest.mark.parametrize("method,tail,kw", MUTATING)
def test_mutations_need_csrf_header_and_origin(env, method: str, tail: str, kw: dict) -> None:
    tc, fake = env
    before = len(fake.file_calls)
    fn = getattr(tc, method)
    assert fn(F(tail=tail), **kw).status_code == 403
    assert fn(F(tail=tail), headers={CSRF_HEADER_NAME: CSRF_HEADER_VALUE, "Origin": "https://evil.example"}, **kw).status_code == 403
    assert fn(F(tail=tail), headers={"Origin": "http://localhost:5173"}, **kw).status_code == 403
    assert len(fake.file_calls) == before


def test_config_patch_needs_csrf(env) -> None:
    tc, fake = env
    assert tc.patch(f"/api/servers/{SRV}/config", json={"auto_start": True}).status_code == 403
    assert fake.config_patches == []


def test_requires_session_and_valid_uuid(env) -> None:
    tc, _ = env
    assert tc.get(F("not-a-uuid")).status_code == 400
    tc.cookies.clear()
    assert tc.get(F()).status_code == 401
    assert tc.get(F(tail="/download"), params={"path": "a"}).status_code == 401
    assert tc.put(F(tail="/content"), json={"path": "a", "content": "b"}, headers=CSRF).status_code == 401
    assert tc.patch(f"/api/servers/{SRV}/config", json={"auto_start": True}, headers=CSRF).status_code == 401


def test_crafty_permission_error_is_403_and_session_survives(env) -> None:
    tc, _ = env
    assert tc.get(F(NOPERM)).status_code == 403
    assert tc.get(F(NOPERM, "/content"), params={"path": "a"}).status_code == 403
    assert tc.put(F(NOPERM, "/content"), json={"path": "a", "content": "b"}, headers=CSRF).status_code == 403
    assert tc.post(F(NOPERM, "/create"), json={"parent": "", "name": "n"}, headers=CSRF).status_code == 403
    assert tc.delete(F(NOPERM), params={"path": "a"}, headers=CSRF).status_code == 403
    assert tc.patch(f"/api/servers/{NOPERM}/config", json={"auto_start": True}, headers=CSRF).status_code == 403
    assert tc.get("/api/auth/me").status_code == 200


def test_crafty_token_never_leaks(env) -> None:
    tc, _ = env
    for r in (tc.get(F()), tc.get(F(tail="/content"), params={"path": "server.properties"}), tc.get(F(NOPERM))):
        assert TOKEN not in r.text and TOKEN not in json.dumps(dict(r.headers))


# ---------- configuracao do servidor ----------

def test_config_patch(env) -> None:
    tc, fake = env
    r = tc.patch(f"/api/servers/{SRV}/config", json={"auto_start": True, "shutdown_timeout": 30}, headers=CSRF)
    assert r.status_code == 200 and r.json()["updated"] == ["auto_start", "shutdown_timeout"]
    assert fake.config_patches == [{"auto_start": True, "shutdown_timeout": 30}]
    assert tc.patch(f"/api/servers/{SRV}/config", json={}, headers=CSRF).status_code == 400
    assert tc.patch(f"/api/servers/{SRV}/config", json={"foo": 1}, headers=CSRF).status_code == 422
    assert tc.patch(f"/api/servers/{SRV}/config", json={"server_port": 70000}, headers=CSRF).status_code == 422
    assert len(fake.config_patches) == 1


# ---------- BUG-F2-01: logs sem HTML ----------

def test_sanitize_log_line() -> None:
    assert sanitize_log_line('<span class="a">[INFO]</span> disse &quot;oi&quot; &#x27;k&#x27;<br />') == "[INFO] disse \"oi\" 'k'"
    assert sanitize_log_line(None) == ""
    assert sanitize_log_line("&lt;script&gt;") == "<script>"  # texto puro; o frontend nao pode usar innerHTML


def test_logs_endpoint_returns_plain_text(env) -> None:
    tc, _ = env
    r = tc.get(f"/api/servers/{SRV}/logs")
    assert r.status_code == 200
    assert r.json()["logs"] == ["[INFO] disse \"oi\" 'ok'", "linha <limpa> & simples"]
    assert tc.get(f"/api/servers/{SRV}/logs", params={"html": "true"}).status_code == 400


def test_ws_log_event_is_sanitized() -> None:
    raw = json.dumps({"event": "vterm_new_line", "data": '<span class="x">oi</span> &quot;a&quot;<br />'})
    msg = _translate_crafty_ws_message(raw, SRV)
    assert msg == {"type": "log", "server_id": SRV, "line": 'oi "a"'}
    raw2 = json.dumps({"event": "vterm_new_line", "data": {"line": "<b>x</b> &#x27;y&#x27;"}})
    assert _translate_crafty_ws_message(raw2, SRV)["line"] == "x 'y'"


def test_client_forces_html_false_even_if_requested() -> None:
    import asyncio

    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(request.url.params)
        return httpx.Response(200, json={"status": "ok", "data": ["<b>x</b>"]})

    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(handler))
    lines = asyncio.run(client.get_server_logs("t", SRV, html=True))
    assert seen["html"] == "false" and lines == ["x"]


# ---------- correcoes da auditoria (8b45de8) ----------

def test_config_removes_execution_fields_and_validates_executable(env) -> None:
    tc, fake = env
    url = f"/api/servers/{SRV}/config"
    for body in ({"execution_command": "cmd /c calc"}, {"log_path": "logs/latest.log"}):
        assert tc.patch(url, json=body, headers=CSRF).status_code == 422
    bad = ["../x.jar", "a/b.jar", "a\\b.jar", "x.sh", "a b.jar", "a..b.jar", "x.jar\n", "C:x.jar", ".jar", "-x.jar", "x.jar;rm"]
    for name in bad:
        assert tc.patch(url, json={"executable": name}, headers=CSRF).status_code == 422, name
    assert fake.config_patches == []
    assert tc.patch(url, json={"executable": "paper-1.21.jar"}, headers=CSRF).status_code == 200
    assert fake.config_patches == [{"executable": "paper-1.21.jar"}]


def test_upload_chunked_without_content_length_aborts_at_limit(env) -> None:
    tc, fake = env
    sent = {"n": 0}

    def gen():
        for _ in range(MAX_UPLOAD_BYTES // (1024 * 1024) + 3):
            sent["n"] += 1
            yield b"0" * (1024 * 1024)

    r = tc.post(F(tail="/upload"), params={"filename": "g.bin"}, content=gen(), headers=CSRF)
    assert r.status_code == 413
    assert not fake.uploads


def test_upload_chunked_within_limit_ok(env) -> None:
    tc, fake = env
    r = tc.post(F(tail="/upload"), params={"filename": "ok.bin"}, content=iter([b"ab", b"cd"]), headers=CSRF)
    assert r.status_code == 200 and r.json()["size"] == 4 and fake.uploads["ok.bin"] == b"abcd"


def test_download_always_octet_stream(env) -> None:
    tc, fake = env
    fake.download_override = (b"<script>alert(1)</script>", "text/html")
    r = tc.get(F(tail="/download"), params={"path": "server.properties"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/octet-stream"
    assert r.headers["x-content-type-options"] == "nosniff"


def test_download_and_read_are_bounded_while_streaming(env) -> None:
    tc, fake = env
    # download maior que 50 MB, sem content-length confiavel: aborta com 413
    fake.download_override = (b"0" * (50 * 1024 * 1024 + 1), "application/octet-stream")
    assert tc.get(F(tail="/download"), params={"path": "server.properties"}).status_code == 413
    # leitura de texto: resposta JSON gigante do Crafty tambem e cortada
    fake.files["gigante.txt"] = "a" * (13 * 1024 * 1024)
    assert tc.get(F(tail="/content"), params={"path": "gigante.txt"}).status_code == 413


def test_list_never_exposes_host_absolute_path(env) -> None:
    tc, fake = env
    fake.absolute_paths = True
    r = tc.get(F())
    assert r.status_code == 200
    assert [e["path"] for e in r.json()["entries"]] == ["config", "server.properties"]
    r = tc.get(F(), params={"path": "config"})
    assert [e["path"] for e in r.json()["entries"]] == ["config/a.yml"]
    assert "/crafty/" not in tc.get(F()).text and "/crafty/" not in r.text


def test_missing_parent_is_404_not_500(env) -> None:
    tc, fake = env
    r = tc.post(F(tail="/create"), json={"parent": "nao/existe", "name": "x.txt"}, headers=CSRF)
    assert r.status_code == 404
    r = tc.post(F(tail="/create"), json={"parent": "nao", "name": "x.txt"}, headers=CSRF)
    assert r.status_code == 404
    # pai que e arquivo, nao pasta
    assert tc.post(F(tail="/create"), json={"parent": "server.properties", "name": "x"}, headers=CSRF).status_code == 404
    assert tc.post(F(tail="/upload"), params={"filename": "x", "path": "nao/existe"}, content=b"x", headers=CSRF).status_code == 404
    assert tc.get(F(tail="/content"), params={"path": "nao/existe/a.txt"}).status_code == 404
    assert tc.delete(F(), params={"path": "nao/existe/a.txt"}, headers=CSRF).status_code == 404
    assert not any(c[0] == "PUT" for c in fake.file_calls)
    assert tc.post(F(tail="/create"), json={"parent": "config", "name": "ok.txt"}, headers=CSRF).status_code == 200
