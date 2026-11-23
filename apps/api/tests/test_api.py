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


def test_server_stats_history_and_logs_normalization() -> None:
    stopped_id = "22222222-2222-4333-8444-555555555555"

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v2/auth/login":
            return httpx.Response(200, json={"status": "ok", "data": {"token": "crafty-secret-jwt"}})
        if path == f"/api/v2/servers/{SRV_ID}/stats":
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": {
                        "stats_id": 22,
                        "created": "2026-11-23T17:38:18.439793",
                        "server_id": {"server_id": SRV_ID, "server_name": "Survival"},
                        "started": "2026-11-23 20:37:18",
                        "running": True,
                        "cpu": 12.5,
                        "mem": "1.4GB",
                        "mem_percent": 18.0,
                        "world_name": "Survival",
                        "world_size": "222.6MB",
                        "server_port": 25565,
                        "online": 2,
                        "max": 20,
                        "players": "['Steve', 'Alex']",
                        "desc": "A Minecraft Server",
                        "icon": "",
                        "version": "Paper 26.3",
                        "updating": False,
                        "waiting_start": False,
                        "crashed": False,
                        "importing": False,
                    },
                },
            )
        if path == f"/api/v2/servers/{stopped_id}/stats":
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": {
                        "stats_id": 83,
                        "created": "2026-11-23T18:10:17.928925",
                        "server_id": {"server_id": stopped_id, "server_name": "Parado"},
                        "started": "False",
                        "running": False,
                        "cpu": 0.0,
                        "mem": 0.0,
                        "mem_percent": 0.0,
                        "world_name": "Parado",
                        "world_size": "222.7MB",
                        "server_port": 25565,
                        "online": 0,
                        "max": 0,
                        "players": "False",
                        "desc": "False",
                        "icon": None,
                        "version": "False",
                    },
                },
            )
        if path == f"/api/v2/servers/{SRV_ID}/history":
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": [
                        {
                            "created": "2026-11-23T17:30:00",
                            "server_id": {"server_id": SRV_ID},
                            "running": False,
                            "cpu": 0.0,
                            "mem": 0.0,
                            "mem_percent": 0.0,
                            "online": 0,
                            "max": 0,
                            "players": "False",
                        },
                        {
                            "created": "2026-11-23T17:35:00",
                            "server_id": {"server_id": SRV_ID},
                            "running": True,
                            "cpu": 15.2,
                            "mem": "512MB",
                            "mem_percent": 6.4,
                            "online": 1,
                            "max": 20,
                            "players": '["Steve"]',
                        },
                        {
                            "created": "2026-11-23T17:40:00",
                            "server_id": {"server_id": SRV_ID},
                            "running": True,
                            "cpu": 21.0,
                            "mem": "1.0GB",
                            "mem_percent": 12.8,
                            "online": 2,
                            "max": 20,
                            "players": '["Steve", "Alex"]',
                        },
                    ],
                },
            )
        if path == f"/api/v2/servers/{SRV_ID}/logs":
            assert request.url.params.get("file") == "true"
            assert request.url.params.get("colors") == "false"
            return httpx.Response(
                200,
                json={"status": "ok", "data": ["[INFO] Starting server", "[INFO] Done!"]},
            )
        if path == f"/api/v2/servers/{FORBIDDEN_SRV_ID}/logs":
            return httpx.Response(403, json={"status": "error", "error": "NOT_AUTHORIZED"})
        return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})

    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(handler))
    tc = TestClient(create_app(crafty_client=client))

    assert tc.get(f"/api/servers/{SRV_ID}/stats").status_code == 401
    tc.post("/api/auth/login", json={"username": "admin", "password": "secret"}, headers=CSRF_HEADERS)

    online_resp = tc.get(f"/api/servers/{SRV_ID}/stats")
    assert online_resp.status_code == 200
    st = online_resp.json()["stats"]
    assert st["server_id"] == SRV_ID
    assert st["running"] is True
    assert st["cpu"] == 12.5
    assert st["mem"] == "1.4GB"
    assert st["mem_mb"] == 1433.6
    assert st["players"] == ["Steve", "Alex"]
    assert st["version"] == "Paper 26.3"
    assert st["started"] == "2026-11-23 20:37:18"
    assert st["icon"] is None

    stopped_resp = tc.get(f"/api/servers/{stopped_id}/stats")
    assert stopped_resp.status_code == 200
    st_off = stopped_resp.json()["stats"]
    assert st_off["running"] is False
    assert st_off["started"] is None
    assert st_off["version"] is None
    assert st_off["desc"] is None
    assert st_off["players"] == []
    assert st_off["mem"] == "0 MB"
    assert st_off["mem_mb"] == 0.0

    hist_resp = tc.get(f"/api/servers/{SRV_ID}/history?limit=2")
    assert hist_resp.status_code == 200
    pts = hist_resp.json()["history"]
    assert len(pts) == 2
    assert pts[0]["mem_mb"] == 512.0
    assert pts[0]["players"] == ["Steve"]
    assert pts[1]["mem_mb"] == 1024.0
    assert pts[1]["players"] == ["Steve", "Alex"]
    assert "server_id" not in pts[0]

    logs_resp = tc.get(f"/api/servers/{SRV_ID}/logs?file=true&colors=false")
    assert logs_resp.status_code == 200
    assert logs_resp.json()["logs"] == ["[INFO] Starting server", "[INFO] Done!"]

    assert tc.get(f"/api/servers/{FORBIDDEN_SRV_ID}/logs").status_code == 403
    assert tc.get("/api/servers/invalid-id/stats").status_code == 400


def test_server_stdin_success_403_409_csrf_and_validation() -> None:
    stopped_id = "22222222-2222-4333-8444-555555555555"
    captured_stdin: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v2/auth/login":
            return httpx.Response(200, json={"status": "ok", "data": {"token": "crafty-secret-jwt"}})
        if path == "/api/v2/users/@me":
            return httpx.Response(200, json={"status": "ok", "data": {"user_id": 2, "username": "viewer"}})
        if path == f"/api/v2/servers/{SRV_ID}/stdin":
            captured_stdin.append((request.headers.get("content-type", ""), request.read().decode("utf-8")))
            return httpx.Response(200, json={"status": "ok"})
        if path == f"/api/v2/servers/{FORBIDDEN_SRV_ID}/stdin":
            # Crafty 4.9.0 returns HTTP 400 with error=NOT_AUTHORIZED for missing COMMANDS perm
            return httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED", "error_data": "Insufficient perms"})
        if path == f"/api/v2/servers/{stopped_id}/stdin":
            # Crafty 4.9.0 returns HTTP 200 with status=error and error=SERVER_NOT_RUNNING
            return httpx.Response(200, json={"status": "error", "error": "SERVER_NOT_RUNNING", "error_data": "SERVER NOT RUNNING"})
        return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})

    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(handler))
    tc = TestClient(create_app(crafty_client=client))
    tc.post("/api/auth/login", json={"username": "viewer", "password": "secret"}, headers=CSRF_HEADERS)

    # CSRF missing / invalid origin
    assert tc.post(f"/api/servers/{SRV_ID}/stdin", json={"command": "list"}).status_code == 403
    assert tc.post(
        f"/api/servers/{SRV_ID}/stdin",
        json={"command": "list"},
        headers={CSRF_HEADER_NAME: CSRF_HEADER_VALUE, "Origin": "https://evil.example"},
    ).status_code == 403

    # Invalid UUID & invalid command
    assert tc.post("/api/servers/not-a-uuid/stdin", json={"command": "list"}, headers=CSRF_HEADERS).status_code == 400
    assert tc.post(f"/api/servers/{SRV_ID}/stdin", json={"command": "   "}, headers=CSRF_HEADERS).status_code == 400
    assert tc.post(f"/api/servers/{SRV_ID}/stdin", json={"command": "list\nstop"}, headers=CSRF_HEADERS).status_code == 400

    # Success sends text/plain raw command
    ok = tc.post(f"/api/servers/{SRV_ID}/stdin", json={"command": "say hello"}, headers=CSRF_HEADERS)
    assert ok.status_code == 200
    assert ok.json() == {"status": "ok", "server_id": SRV_ID, "command": "say hello"}
    assert captured_stdin == [("text/plain; charset=utf-8", "say hello")]

    # 403 preserved without logging out
    forb = tc.post(f"/api/servers/{FORBIDDEN_SRV_ID}/stdin", json={"command": "stop"}, headers=CSRF_HEADERS)
    assert forb.status_code == 403
    assert tc.get("/api/auth/me").status_code == 200

    # 409 when server is stopped
    stopped = tc.post(f"/api/servers/{stopped_id}/stdin", json={"command": "list"}, headers=CSRF_HEADERS)
    assert stopped.status_code == 409


def test_ws_console_auth_origin_isolation_relay_and_clean_close() -> None:
    import asyncio
    import json
    from contextlib import asynccontextmanager
    import pytest
    from starlette.websockets import WebSocketDisconnect

    other_srv = "55555555-2222-4333-8444-555555555555"
    state = {"opened": 0, "closed": 0, "url": "", "headers": {}}

    class FakeUpstreamWS:
        def __init__(self, messages: list[str]) -> None:
            self._messages = list(messages)

        def __aiter__(self):
            return self

        async def __anext__(self) -> str:
            if self._messages:
                return self._messages.pop(0)
            await asyncio.sleep(30)
            raise StopAsyncIteration

    @asynccontextmanager
    async def fake_connector(url: str, headers: dict[str, str], ssl_ctx):
        state["opened"] += 1
        state["url"] = url
        state["headers"] = dict(headers)
        upstream = FakeUpstreamWS(
            [
                json.dumps({"event": "vterm_new_line", "data": {"line": "[INFO] Player joined"}}),
                json.dumps({"event": "vterm_new_line", "data": {"id": other_srv, "line": "SHOULD NOT LEAK"}}),
                json.dumps(
                    {
                        "event": "update_server_details",
                        "data": {
                            "id": SRV_ID,
                            "running": True,
                            "cpu": 7.5,
                            "mem": "256MB",
                            "mem_percent": 3.2,
                            "online": 1,
                            "max": 20,
                            "players": '["Steve"]',
                            "version": "Paper 26.3",
                            "started": "False",
                        },
                    }
                ),
            ]
        )
        try:
            yield upstream
        finally:
            state["closed"] += 1

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v2/auth/login":
            return httpx.Response(200, json={"status": "ok", "data": {"token": "crafty-secret-jwt"}})
        if path == f"/api/v2/servers/{SRV_ID}/logs":
            return httpx.Response(200, json={"status": "ok", "data": []})
        if path == f"/api/v2/servers/{FORBIDDEN_SRV_ID}/logs":
            return httpx.Response(403, json={"status": "error", "error": "NOT_AUTHORIZED"})
        return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})

    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(handler))
    tc = TestClient(create_app(crafty_client=client, ws_connector=fake_connector))

    # 1. Without session -> rejected before opening upstream
    with pytest.raises((WebSocketDisconnect, Exception)):
        with tc.websocket_connect(f"/api/ws/servers/{SRV_ID}/console", headers={"Origin": "http://localhost:5173"}):
            pass
    assert state["opened"] == 0

    # Login
    tc.post("/api/auth/login", json={"username": "admin", "password": "secret"}, headers=CSRF_HEADERS)

    # 2. Invalid or missing Origin -> rejected before opening upstream
    with pytest.raises((WebSocketDisconnect, Exception)):
        with tc.websocket_connect(f"/api/ws/servers/{SRV_ID}/console", headers={"Origin": "https://evil.example"}):
            pass
    with pytest.raises((WebSocketDisconnect, Exception)):
        with tc.websocket_connect(f"/api/ws/servers/{SRV_ID}/console"):
            pass
    assert state["opened"] == 0

    # 3. Forbidden server (no LOGS permission) -> rejected before opening upstream
    with pytest.raises((WebSocketDisconnect, Exception)):
        with tc.websocket_connect(f"/api/ws/servers/{FORBIDDEN_SRV_ID}/console", headers={"Origin": "http://localhost:5173"}):
            pass
    assert state["opened"] == 0

    # 4. Authorized connection: relays filtered events, answers ping, never leaks token, closes cleanly
    with tc.websocket_connect(f"/api/ws/servers/{SRV_ID}/console", headers={"Origin": "http://localhost:5173"}) as ws:
        m0 = ws.receive_json()
        assert m0 == {"type": "connected", "server_id": SRV_ID}
        assert "crafty-secret-jwt" not in json.dumps(m0)

        m1 = ws.receive_json()
        assert m1 == {"type": "log", "server_id": SRV_ID, "line": "[INFO] Player joined"}

        m2 = ws.receive_json()
        assert m2["type"] == "stats"
        assert m2["server_id"] == SRV_ID
        assert m2["stats"]["running"] is True
        assert m2["stats"]["mem_mb"] == 256.0
        assert m2["stats"]["players"] == ["Steve"]
        assert m2["stats"]["started"] is None

        ws.send_json({"type": "ping"})
        m3 = ws.receive_json()
        assert m3 == {"type": "pong"}

    assert state["opened"] == 1
    assert state["closed"] == 1
    assert state["headers"] == {"Cookie": "token=crafty-secret-jwt"}
    assert f"id={SRV_ID}" in state["url"]


def test_stdin_rejects_control_chars_and_line_separators_before_strip() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, json={"status": "ok", "data": {"token": "crafty-secret-jwt"}})
        if request.url.path == f"/api/v2/servers/{SRV_ID}/stdin":
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})

    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(handler))
    tc = TestClient(create_app(crafty_client=client))
    tc.post("/api/auth/login", json={"username": "admin", "password": "secret"}, headers=CSRF_HEADERS)

    for bad_cmd in ("list\n", "list\r", "list\r\n", "list\u2028stop", "list\u2029stop", "list\x00", "list\x1b[31m", "list\x7f", "\tlist"):
        resp = tc.post(f"/api/servers/{SRV_ID}/stdin", json={"command": bad_cmd}, headers=CSRF_HEADERS)
        assert resp.status_code == 400, f"Expected 400 for {bad_cmd!r}, got {resp.status_code}"


def test_logs_rejects_html_true_and_forces_html_false() -> None:
    seen_html_params: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, json={"status": "ok", "data": {"token": "crafty-secret-jwt"}})
        if request.url.path == f"/api/v2/servers/{SRV_ID}/logs":
            seen_html_params.append(request.url.params.get("html"))
            return httpx.Response(200, json={"status": "ok", "data": ["[INFO] ok"]})
        return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})

    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(handler))
    tc = TestClient(create_app(crafty_client=client))
    tc.post("/api/auth/login", json={"username": "admin", "password": "secret"}, headers=CSRF_HEADERS)

    assert tc.get(f"/api/servers/{SRV_ID}/logs?html=true").status_code == 400
    assert seen_html_params == []

    ok = tc.get(f"/api/servers/{SRV_ID}/logs")
    assert ok.status_code == 200
    assert seen_html_params == ["false"]


def test_ws_handshake_toctou_and_idle_session_expiry() -> None:
    import asyncio
    from contextlib import asynccontextmanager
    import pytest
    from starlette.websockets import WebSocketDisconnect

    store = SessionStore(ttl_seconds=60)
    opened = {"count": 0}
    revoke_on_logs = {"enabled": True}

    class IdleUpstreamWS:
        def __aiter__(self):
            return self

        async def __anext__(self) -> str:
            await asyncio.sleep(30)
            raise StopAsyncIteration

    @asynccontextmanager
    async def idle_connector(url: str, headers: dict[str, str], ssl_ctx):
        opened["count"] += 1
        yield IdleUpstreamWS()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, json={"status": "ok", "data": {"token": "crafty-secret-jwt"}})
        if request.url.path == f"/api/v2/servers/{SRV_ID}/logs":
            if revoke_on_logs["enabled"]:
                # Simulate logout happening concurrently during pre-auth check (B-F2-1 TOCTOU)
                for sid in list(store._sessions.keys()):
                    store.delete(sid)
            return httpx.Response(200, json={"status": "ok", "data": []})
        return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})

    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(handler))
    tc = TestClient(
        create_app(
            crafty_client=client,
            session_store=store,
            ws_connector=idle_connector,
            ws_session_check_interval=0.05,
        )
    )

    # 1. TOCTOU: session revoked during pre-auth logs check -> handshake rejected, upstream never opened
    tc.post("/api/auth/login", json={"username": "admin", "password": "secret"}, headers=CSRF_HEADERS)
    with pytest.raises((WebSocketDisconnect, Exception)):
        with tc.websocket_connect(f"/api/ws/servers/{SRV_ID}/console", headers={"Origin": "http://localhost:5173"}):
            pass
    assert opened["count"] == 0

    # 2. Idle WS closes with 4001 when session expires/is deleted (B-F2-2)
    revoke_on_logs["enabled"] = False
    tc.post("/api/auth/login", json={"username": "admin", "password": "secret"}, headers=CSRF_HEADERS)
    with tc.websocket_connect(f"/api/ws/servers/{SRV_ID}/console", headers={"Origin": "http://localhost:5173"}) as ws:
        assert ws.receive_json() == {"type": "connected", "server_id": SRV_ID}
        for sid in list(store._sessions.keys()):
            store.delete(sid)
        with pytest.raises(WebSocketDisconnect) as exc_info:
            ws.receive_text()
        assert exc_info.value.code == 4001
    assert opened["count"] == 1
