"""Conta restrita do MCP (HUB_RESTRICTED_USERS): so a allowlist de rotas passa; usuarios normais nao mudam."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.crafty_client import CraftyClient
from app.main import CSRF_HEADER_NAME, CSRF_HEADER_VALUE, create_app

SID = "11111111-2222-4333-8444-555555555555"
BID = "aaaa1111-2222-4333-8444-555555555555"
CSRF = {CSRF_HEADER_NAME: CSRF_HEADER_VALUE, "Origin": "http://localhost:5173"}


def _app(restricted):
    upstream = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, json={"status": "ok", "data": {"token": "tok"}})
        upstream.append((request.method, request.url.path))
        return httpx.Response(200, json={"status": "ok", "data": {}})

    settings = Settings("https://crafty.local", False, False, 3600, ("http://localhost:5173",), restricted_users=restricted)
    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(handler))
    tc = TestClient(create_app(settings=settings, crafty_client=client))
    return tc, upstream


def _login(tc, user):
    assert tc.post("/api/auth/login", json={"username": user, "password": "x"}, headers=CSRF).status_code == 200


DENIED = [
    ("DELETE", f"/api/servers/{SID}"),
    ("POST", f"/api/servers/{SID}/clone"),
    ("POST", f"/api/servers/{SID}/backups"),
    ("PATCH", f"/api/servers/{SID}/backups/{BID}"),
    ("DELETE", f"/api/servers/{SID}/backups/{BID}"),
    ("DELETE", f"/api/servers/{SID}/backups/{BID}/files"),
    ("POST", f"/api/servers/{SID}/backups/{BID}/restore"),
    ("GET", f"/api/servers/{SID}/backups/{BID}/download"),
    ("PUT", f"/api/servers/{SID}/files/content"),
    ("DELETE", f"/api/servers/{SID}/files"),
    ("PATCH", f"/api/servers/{SID}/config"),
    ("GET", "/api/admin/users"),
    ("POST", "/api/admin/users"),
    ("DELETE", "/api/admin/roles/1"),
    ("POST", f"/api/servers/{SID}/action/delete_server"),
]


@pytest.mark.parametrize("method,path", DENIED)
def test_restricted_user_denied_without_touching_crafty(method, path):
    tc, upstream = _app(("mcp-bot",))
    _login(tc, "MCP-Bot")  # case-insensitive
    upstream.clear()
    r = tc.request(method, path, headers=CSRF, json={})
    assert r.status_code == 403, (method, path, r.status_code)
    assert upstream == []
    assert tc.get("/api/auth/me").status_code != 401  # 403 nao derruba a sessao


@pytest.mark.parametrize("method,path", DENIED)
def test_normal_user_is_unaffected(method, path):
    tc, upstream = _app(("mcp-bot",))
    _login(tc, "admin")
    r = tc.request(method, path, headers=CSRF, json={})
    assert r.status_code != 403 or upstream  # nao barrado pela allowlist (pode falhar por validacao propria)


def test_restricted_user_allowed_routes_reach_bff():
    tc, upstream = _app(("mcp-bot",))
    _login(tc, "mcp-bot")
    for method, path in [
        ("GET", "/api/servers"),
        ("GET", f"/api/servers/{SID}"),
        ("GET", f"/api/servers/{SID}/stats"),
        ("GET", f"/api/servers/{SID}/logs"),
        ("GET", f"/api/servers/{SID}/backups"),
        ("POST", f"/api/servers/{SID}/stdin"),
        ("POST", f"/api/servers/{SID}/action/restart_server"),
        ("POST", f"/api/servers/{SID}/backups/{BID}/run"),
    ]:
        body = {"command": "list"} if path.endswith("stdin") else None
        r = tc.request(method, path, headers=CSRF, json=body)
        assert r.status_code != 403, (method, path, r.text)

def test_restricted_user_websocket_denied_before_crafty():
    tc, upstream = _app(("mcp-bot",))
    _login(tc, "mcp-bot")
    upstream.clear()
    with pytest.raises(Exception):  # WebSocketDisconnect (1008)
        with tc.websocket_connect(f"/api/ws/servers/{SID}/console", headers={"Origin": "http://localhost:5173"}) as ws:
            ws.receive_text()
    assert upstream == []


def test_normal_user_websocket_still_reaches_crafty():
    tc, upstream = _app(("mcp-bot",))
    _login(tc, "admin")
    upstream.clear()
    try:
        with tc.websocket_connect(f"/api/ws/servers/{SID}/console", headers={"Origin": "http://localhost:5173"}):
            pass
    except Exception:
        pass  # sem upstream WS real; o que importa e a pre-checagem de LOGS ter ido ao Crafty
    assert any("logs" in p for _, p in upstream)