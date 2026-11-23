import httpx
from fastapi.testclient import TestClient

from app.crafty_client import CraftyClient
from app.main import CSRF_HEADER_NAME, CSRF_HEADER_VALUE, create_app
from app.sessions import LoginRateLimiter, SessionStore

SRV_ID = "11111111-2222-4333-8444-555555555555"
FORBIDDEN_SRV_ID = "99999999-2222-4333-8444-555555555555"
CSRF_HEADERS = {CSRF_HEADER_NAME: CSRF_HEADER_VALUE, "Origin": "http://localhost:5173"}


def _make_mock_app(
    *,
    session_store: SessionStore | None = None,
    login_limiter: LoginRateLimiter | None = None,
    crafty_down: bool = False,
) -> TestClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if crafty_down:
            raise httpx.ConnectError("connection refused")
        path = request.url.path
        auth = request.headers.get("Authorization", "")

        if path == "/api/v2/crafty/check":
            return httpx.Response(200, json={"status": "ok"})
        if path == "/api/v2/auth/login":
            body = request.read().decode("utf-8")
            if '"bad"' in body:
                return httpx.Response(401, json={"status": "error", "error": "BAD_CREDS", "error_data": "Internal Crafty Hint"})
            return httpx.Response(200, json={"status": "ok", "data": {"token": "crafty-secret-jwt"}})
        if auth != "Bearer crafty-secret-jwt":
            return httpx.Response(401, json={"status": "error", "error": "INVALID_TOKEN"})
        if path == "/api/v2/users/@me":
            return httpx.Response(200, json={"status": "ok", "data": {"user_id": 1, "username": "admin", "superuser": True}})
        if path == "/api/v2/servers":
            return httpx.Response(
                200,
                json={"status": "ok", "data": [{"server_id": SRV_ID, "server_name": "Teste Survival"}]},
            )
        if path == "/api/v2/servers/status":
            return httpx.Response(200, json={"status": "ok", "data": {SRV_ID: {"running": True}}})
        if path == f"/api/v2/servers/{SRV_ID}":
            return httpx.Response(200, json={"status": "ok", "data": {"server_id": SRV_ID, "server_name": "Teste Survival"}})
        if path == f"/api/v2/servers/{SRV_ID}/stats":
            return httpx.Response(200, json={"status": "ok", "data": {"cpu": 12.5, "mem": "1.2 GB", "online": 2}})
        if path == f"/api/v2/servers/{SRV_ID}/action/start_server":
            return httpx.Response(200, json={"status": "ok"})
        if path == f"/api/v2/servers/{FORBIDDEN_SRV_ID}/action/stop_server":
            return httpx.Response(403, json={"status": "error", "error": "NOT_AUTHORIZED", "error_data": "Insufficient perms"})
        return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})

    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(handler))
    app = create_app(crafty_client=client, session_store=session_store, login_limiter=login_limiter)
    return TestClient(app)


def test_health_ok_and_unreachable() -> None:
    tc = _make_mock_app()
    resp = tc.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["crafty"]["reachable"] is True

    tc_down = _make_mock_app(crafty_down=True)
    resp_down = tc_down.get("/api/health")
    assert resp_down.status_code == 200
    assert resp_down.json()["crafty"]["reachable"] is False


def test_csrf_blocked_without_header_or_invalid_origin() -> None:
    tc = _make_mock_app()
    assert tc.post("/api/auth/login", json={"username": "admin", "password": "secret"}).status_code == 403
    assert tc.post(
        "/api/auth/login",
        json={"username": "admin", "password": "secret"},
        headers={CSRF_HEADER_NAME: CSRF_HEADER_VALUE, "Origin": "https://evil.example"},
    ).status_code == 403


def test_login_rate_limit_and_generic_error() -> None:
    limiter = LoginRateLimiter(max_attempts=2, window_seconds=60)
    tc = _make_mock_app(login_limiter=limiter)
    r1 = tc.post("/api/auth/login", json={"username": "admin", "password": "bad"}, headers=CSRF_HEADERS)
    assert r1.status_code == 401
    assert "Internal Crafty Hint" not in r1.text
    r2 = tc.post("/api/auth/login", json={"username": "admin", "password": "bad"}, headers=CSRF_HEADERS)
    assert r2.status_code == 401
    r3 = tc.post("/api/auth/login", json={"username": "admin", "password": "bad"}, headers=CSRF_HEADERS)
    assert r3.status_code == 429


def test_login_me_logout_and_session_expiry() -> None:
    store = SessionStore(ttl_seconds=60)
    tc = _make_mock_app(session_store=store)
    assert tc.get("/api/auth/me").status_code == 401

    login_resp = tc.post("/api/auth/login", json={"username": "admin", "password": "secret"}, headers=CSRF_HEADERS)
    assert login_resp.status_code == 200
    assert "crafty-secret-jwt" not in login_resp.text
    assert "httponly" in login_resp.headers.get("set-cookie", "").lower()

    me_resp = tc.get("/api/auth/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["user"]["user_id"] == 1

    logout_resp = tc.post("/api/auth/logout", headers=CSRF_HEADERS)
    assert logout_resp.status_code == 200
    assert tc.get("/api/auth/me").status_code == 401

    expired_store = SessionStore(ttl_seconds=0)
    tc_exp = _make_mock_app(session_store=expired_store)
    tc_exp.post("/api/auth/login", json={"username": "admin", "password": "secret"}, headers=CSRF_HEADERS)
    assert tc_exp.get("/api/servers").status_code == 401


def test_403_preserved_without_logging_out() -> None:
    tc = _make_mock_app()
    tc.post("/api/auth/login", json={"username": "admin", "password": "secret"}, headers=CSRF_HEADERS)
    resp = tc.post(f"/api/servers/{FORBIDDEN_SRV_ID}/action/stop_server", headers=CSRF_HEADERS)
    assert resp.status_code == 403
    assert tc.get("/api/auth/me").status_code == 200


def test_servers_detail_action_and_uuid_validation() -> None:
    tc = _make_mock_app()
    tc.post("/api/auth/login", json={"username": "admin", "password": "secret"}, headers=CSRF_HEADERS)

    servers_resp = tc.get("/api/servers")
    assert servers_resp.status_code == 200
    assert servers_resp.json()["servers"][0]["runtime"]["running"] is True

    detail = tc.get(f"/api/servers/{SRV_ID}")
    assert detail.status_code == 200
    assert detail.json()["stats"]["online"] == 2

    act = tc.post(f"/api/servers/{SRV_ID}/action/start_server", headers=CSRF_HEADERS)
    assert act.status_code == 200
    assert act.json()["action"] == "start_server"

    assert tc.post(f"/api/servers/{SRV_ID}/action/delete_everything", headers=CSRF_HEADERS).status_code == 400
    assert tc.get("/api/servers/not-a-uuid").status_code == 400
    assert tc.get("/api/servers/..%2Fetc").status_code in (400, 404)


def test_crafty_unreachable_returns_503() -> None:
    tc = _make_mock_app(crafty_down=True)
    resp = tc.post("/api/auth/login", json={"username": "admin", "password": "secret"}, headers=CSRF_HEADERS)
    assert resp.status_code == 503


def test_servers_status_list_format_crafty_49() -> None:
    srv_online = SRV_ID
    srv_offline = "22222222-2222-4333-8444-555555555555"
    srv_by_server_id = "33333333-2222-4333-8444-555555555555"
    srv_missing = "44444444-2222-4333-8444-555555555555"

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v2/auth/login":
            return httpx.Response(200, json={"status": "ok", "data": {"token": "crafty-secret-jwt"}})
        if path == "/api/v2/servers":
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": [
                        {"server_id": srv_online, "server_name": "Survival", "type": "minecraft-java"},
                        {"server_id": srv_offline, "server_name": "Creative", "type": "minecraft-java"},
                        {"server_id": srv_by_server_id, "server_name": "Lobby", "type": "minecraft-java"},
                        {"server_id": srv_missing, "server_name": "Sem Status", "type": "minecraft-java"},
                    ],
                },
            )
        if path == "/api/v2/servers/status":
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": [
                        {
                            "id": srv_online,
                            "world_name": "Survival",
                            "running": True,
                            "online": 3,
                            "max": 20,
                            "version": "1.21.4",
                            "desc": "Servidor Survival",
                            "icon": None,
                        },
                        {
                            "id": srv_offline,
                            "world_name": "Creative",
                            "running": False,
                            "online": 0,
                            "max": 0,
                            "version": "False",
                            "desc": "False",
                            "icon": None,
                        },
                        {
                            "server_id": srv_by_server_id,
                            "running": True,
                            "online": 1,
                            "max": 10,
                        },
                        "ignored-non-dict",
                        {"world_name": "sem-id", "running": True},
                    ],
                },
            )
        return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})

    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(handler))
    app = create_app(crafty_client=client)
    tc = TestClient(app)
    tc.post("/api/auth/login", json={"username": "admin", "password": "secret"}, headers=CSRF_HEADERS)

    resp = tc.get("/api/servers")
    assert resp.status_code == 200
    by_id = {srv["server_id"]: srv for srv in resp.json()["servers"]}

    assert by_id[srv_online]["runtime"]["running"] is True
    assert by_id[srv_online]["runtime"]["online"] == 3
    assert by_id[srv_offline]["runtime"]["running"] is False
    assert by_id[srv_by_server_id]["runtime"]["running"] is True
    assert by_id[srv_missing]["runtime"] == {}
