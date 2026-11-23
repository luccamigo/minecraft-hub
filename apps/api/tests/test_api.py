import httpx
from fastapi.testclient import TestClient

from app.crafty_client import CraftyClient
from app.main import create_app


def _make_mock_app() -> TestClient:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        auth = request.headers.get("Authorization", "")

        if path == "/api/v2/crafty/check":
            return httpx.Response(200, json={"status": "ok"})
        if path == "/api/v2/auth/login":
            return httpx.Response(200, json={"status": "ok", "data": {"token": "crafty-secret-jwt"}})
        if auth != "Bearer crafty-secret-jwt":
            return httpx.Response(401, json={"status": "error", "error": "NOT_AUTHORIZED"})
        if path == "/api/v2/users/@me":
            return httpx.Response(200, json={"status": "ok", "data": {"user_id": 1, "username": "admin"}})
        if path == "/api/v2/servers":
            return httpx.Response(
                200,
                json={"status": "ok", "data": [{"server_id": "srv-1", "server_name": "Teste Survival"}]},
            )
        if path == "/api/v2/servers/status":
            return httpx.Response(200, json={"status": "ok", "data": {"srv-1": {"running": True}}})
        if path == "/api/v2/servers/srv-1":
            return httpx.Response(200, json={"status": "ok", "data": {"server_id": "srv-1", "server_name": "Teste Survival"}})
        if path == "/api/v2/servers/srv-1/stats":
            return httpx.Response(200, json={"status": "ok", "data": {"cpu": 12.5, "mem": "1.2 GB", "online": 2}})
        if path == "/api/v2/servers/srv-1/action/start_server":
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})

    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(handler))
    app = create_app(crafty_client=client)
    return TestClient(app)


def test_health_ok() -> None:
    tc = _make_mock_app()
    resp = tc.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["crafty"]["reachable"] is True


def test_unauthenticated_blocked() -> None:
    tc = _make_mock_app()
    assert tc.get("/api/servers").status_code == 401
    assert tc.post("/api/servers/srv-1/action/start_server").status_code == 401


def test_login_cookie_does_not_expose_crafty_token_and_lists_servers() -> None:
    tc = _make_mock_app()
    login_resp = tc.post("/api/auth/login", json={"username": "admin", "password": "secret"})
    assert login_resp.status_code == 200
    assert "crafty-secret-jwt" not in login_resp.text
    set_cookie = login_resp.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie
    assert "crafty-secret-jwt" not in set_cookie

    servers_resp = tc.get("/api/servers")
    assert servers_resp.status_code == 200
    servers = servers_resp.json()["servers"]
    assert len(servers) == 1
    assert servers[0]["server_id"] == "srv-1"
    assert servers[0]["runtime"]["running"] is True


def test_server_detail_and_allowed_action() -> None:
    tc = _make_mock_app()
    tc.post("/api/auth/login", json={"username": "admin", "password": "secret"})

    detail = tc.get("/api/servers/srv-1")
    assert detail.status_code == 200
    assert detail.json()["stats"]["online"] == 2

    act = tc.post("/api/servers/srv-1/action/start_server")
    assert act.status_code == 200
    assert act.json()["action"] == "start_server"


def test_disallowed_action_and_invalid_server_id_rejected() -> None:
    tc = _make_mock_app()
    tc.post("/api/auth/login", json={"username": "admin", "password": "secret"})

    assert tc.post("/api/servers/srv-1/action/delete_everything").status_code == 400
    assert tc.get("/api/servers/..%2Fetc").status_code in (400, 404)
