import asyncio
import json
import re

import httpx
import pytest
from mcp.server.fastmcp.exceptions import ToolError
from starlette.testclient import TestClient

from app.config import ConfigError, Settings, load_settings
from app.hub_client import HubClient
from app.main import create_app
from app.tools import build_server

SID = "11111111-2222-3333-4444-555555555555"
BID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
TOKEN = "t" * 32
PASSWORD = "senha-super-secreta"


class FakeHub:
    """BFF simulado: exige cookie + header CSRF, como o real."""

    def __init__(self):
        self.calls = []  # (method, path, body)
        self.logins = 0
        self.valid_session = None
        self.fail_next_401 = False
        self.backups = [{"backup_id": BID, "default": True}]

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body = json.loads(request.content) if request.content else None
        if path == "/api/auth/login":
            assert request.headers["x-requested-with"] == "MinecraftHub"
            assert body == {"username": "mcp-bot", "password": PASSWORD}
            self.logins += 1
            self.valid_session = f"sess{self.logins}"
            return httpx.Response(200, json={"status": "ok"}, headers={"set-cookie": f"mchub_session=sess{self.logins}; HttpOnly; Path=/"})
        assert request.headers["x-requested-with"] == "MinecraftHub"
        if self.fail_next_401 or request.headers.get("cookie") != f"mchub_session={self.valid_session}":
            self.fail_next_401 = False
            return httpx.Response(401, json={"detail": "Sessão inválida."})
        self.calls.append((request.method, path, body))
        if path == "/api/servers":
            return httpx.Response(200, json={"status": "ok", "servers": [{"server_id": SID}]})
        if path == f"/api/servers/{SID}":
            return httpx.Response(200, json={"status": "ok", "server_id": SID, "name": "Survival"})
        if path == f"/api/servers/{SID}/stats":
            return httpx.Response(200, json={"status": "ok", "stats": {"running": True}})
        if path == f"/api/servers/{SID}/logs":
            return httpx.Response(200, json={"status": "ok", "logs": [f"linha {i}" for i in range(1, 11)]})
        if path == f"/api/servers/{SID}/stdin":
            return httpx.Response(200, json={"status": "ok"})
        if path.startswith(f"/api/servers/{SID}/action/"):
            return httpx.Response(200, json={"status": "ok", "action": path.rsplit("/", 1)[1]})
        if path == f"/api/servers/{SID}/backups" and request.method == "GET":
            return httpx.Response(200, json={"server_id": SID, "backups": self.backups})
        if path == f"/api/servers/{SID}/backups/{BID}/run":
            return httpx.Response(202, json={"status": "accepted"})
        return httpx.Response(403, json={"detail": "Sem permissão."})


@pytest.fixture
def fake():
    return FakeHub()


@pytest.fixture
def hub(fake):
    return HubClient("http://api:8080", "mcp-bot", PASSWORD, transport=httpx.MockTransport(fake.handler))


@pytest.fixture
def mcp(hub):
    return build_server(hub)


def call(mcp, name, args=None):
    async def run():
        out = await mcp.call_tool(name, args or {})
        return out

    return asyncio.run(run())


def structured(result):
    # FastMCP devolve (content, structured) ou lista de conteúdos conforme a versão
    if isinstance(result, tuple):
        return result[1]
    return json.loads(result[0].text)


# ---------- ferramentas ----------

def test_tool_list_exact_and_no_destructive(mcp):
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert names == {
        "list_servers", "get_server", "get_logs", "send_command",
        "start_server", "stop_server", "restart_server", "list_backups", "create_backup",
    }
    for banned in ("delete", "restore", "remove", "file", "user", "config", "update", "write"):
        assert not any(banned in n for n in names)


def test_list_servers(mcp, fake):
    out = structured(call(mcp, "list_servers"))
    assert out["servers"][0]["server_id"] == SID
    assert fake.calls == [("GET", "/api/servers", None)]


def test_get_server_merges_stats(mcp):
    out = structured(call(mcp, "get_server", {"server_id": SID}))
    assert out["server"]["name"] == "Survival"
    assert out["stats"] == {"running": True}


def test_get_logs_tail(mcp):
    out = structured(call(mcp, "get_logs", {"server_id": SID, "lines": 3}))
    assert out["lines"] == ["linha 8", "linha 9", "linha 10"]


def test_send_command(mcp, fake):
    call(mcp, "send_command", {"server_id": SID, "command": "say oi"})
    assert fake.calls[-1] == ("POST", f"/api/servers/{SID}/stdin", {"command": "say oi"})


@pytest.mark.parametrize("bad", ["", "   ", "say a\nstop", "x" * 2049])
def test_send_command_rejects_bad(mcp, bad):
    with pytest.raises(ToolError):
        call(mcp, "send_command", {"server_id": SID, "command": bad})


@pytest.mark.parametrize("tool", ["start_server", "stop_server", "restart_server"])
def test_power_actions(mcp, fake, tool):
    call(mcp, tool, {"server_id": SID})
    assert fake.calls[-1][:2] == ("POST", f"/api/servers/{SID}/action/{tool}")


def test_list_backups(mcp):
    out = structured(call(mcp, "list_backups", {"server_id": SID}))
    assert out["backups"][0]["backup_id"] == BID


def test_create_backup_uses_default_then_explicit(mcp, fake):
    call(mcp, "create_backup", {"server_id": SID})
    assert fake.calls[-1][:2] == ("POST", f"/api/servers/{SID}/backups/{BID}/run")
    call(mcp, "create_backup", {"server_id": SID, "backup_id": BID})
    assert fake.calls[-1][:2] == ("POST", f"/api/servers/{SID}/backups/{BID}/run")


def test_create_backup_ambiguous(mcp, fake):
    fake.backups = [{"backup_id": BID}, {"backup_id": "bbbbbbbb-bbbb-cccc-dddd-eeeeeeeeeeee"}]
    with pytest.raises(ToolError):
        call(mcp, "create_backup", {"server_id": SID})


def test_invalid_uuid_never_reaches_bff(mcp, fake):
    with pytest.raises(ToolError):
        call(mcp, "get_server", {"server_id": "../admin/users"})
    assert fake.calls == [] and fake.logins == 0


def test_bff_error_is_clean_and_has_no_secrets(mcp):
    # backup de outro servidor cai no 403 do fake
    with pytest.raises(ToolError) as e:
        call(mcp, "list_backups", {"server_id": "99999999-2222-3333-4444-555555555555"})
    assert "403" in str(e.value) and PASSWORD not in str(e.value) and "sess" not in str(e.value)


# ---------- sessão do BFF ----------

def test_login_once_and_reused(mcp, fake):
    call(mcp, "list_servers")
    call(mcp, "list_servers")
    assert fake.logins == 1


def test_relogin_on_401(mcp, fake):
    call(mcp, "list_servers")
    fake.valid_session = "expirada-no-servidor"
    out = structured(call(mcp, "list_servers"))
    assert out["status"] == "ok"
    assert fake.logins == 2


def test_login_failure_is_reported_without_password():
    def deny(request):
        return httpx.Response(401, json={"detail": "Credenciais inválidas."})

    hub = HubClient("http://api:8080", "mcp-bot", PASSWORD, transport=httpx.MockTransport(deny))
    with pytest.raises(ToolError) as e:
        call(build_server(hub), "list_servers")
    assert PASSWORD not in str(e.value)


# ---------- bearer de entrada ----------

@pytest.fixture
def client(fake):
    app = create_app(Settings(token=TOKEN, username="mcp-bot", password=PASSWORD), transport=httpx.MockTransport(fake.handler))
    with TestClient(app) as c:
        yield c


INIT = {
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
}
HDRS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def test_bearer_missing(client):
    r = client.post("/mcp", json=INIT, headers=HDRS)
    assert r.status_code == 401


def test_bearer_wrong(client):
    r = client.post("/mcp", json=INIT, headers={**HDRS, "Authorization": "Bearer errado"})
    assert r.status_code == 401
    r = client.post("/mcp", json=INIT, headers={**HDRS, "Authorization": TOKEN})  # sem esquema
    assert r.status_code == 401


def test_bearer_ok_initialize_and_tool_call(client, fake):
    h = {**HDRS, "Authorization": f"Bearer {TOKEN}"}
    r = client.post("/mcp", json=INIT, headers=h)
    assert r.status_code == 200
    assert r.json()["result"]["serverInfo"]["name"] == "minecraft-hub"
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "list_servers", "arguments": {}}}, headers=h)
    assert r.status_code == 200
    assert SID in r.text
    assert TOKEN not in r.text and PASSWORD not in r.text


# ---------- configuração ----------

def test_config_requires_token():
    base = {"HUB_MCP_USERNAME": "u", "HUB_MCP_PASSWORD": "p"}
    for env in ({}, {**base, "HUB_MCP_TOKEN": ""}, {**base, "HUB_MCP_TOKEN": "curto"}, {"HUB_MCP_TOKEN": TOKEN}):
        with pytest.raises(ConfigError):
            load_settings(env)
    s = load_settings({**base, "HUB_MCP_TOKEN": TOKEN})
    assert TOKEN not in repr(s) and "p'" not in repr(s)
    assert s.hub_url == "http://api:8080"



def test_bearer_rejects_empty_token():
    from app.auth import BearerAuth

    with pytest.raises(ValueError):
        BearerAuth(lambda *a: None, "")


def test_hub_client_closed_on_shutdown(fake):
    hub_holder = {}
    import app.main as m

    orig = m.HubClient

    class Spy(orig):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            hub_holder["hub"] = self

    m.HubClient = Spy
    try:
        app = create_app(Settings(token=TOKEN, username="mcp-bot", password=PASSWORD), transport=httpx.MockTransport(fake.handler))
        with TestClient(app):
            assert not hub_holder["hub"]._http.is_closed
        assert hub_holder["hub"]._http.is_closed
    finally:
        m.HubClient = orig