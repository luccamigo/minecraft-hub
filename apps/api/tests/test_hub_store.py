"""F3-01: testes de persistencia SQLite do Hub, locks por server_id e historico."""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.crafty_client import CraftyClient
from app.hub_store import HubStore, ServerLockError
from app.main import CSRF_HEADER_NAME, CSRF_HEADER_VALUE, create_app
from app.modrinth_client import ModrinthClient

SRV_A = "11111111-2222-4333-8444-555555555555"
SRV_B = "22222222-2222-4333-8444-555555555555"
NOPERM = "99999999-2222-4333-8444-555555555555"
TOKEN = "crafty-token-f301"
CSRF = {CSRF_HEADER_NAME: CSRF_HEADER_VALUE, "Origin": "http://localhost:5173"}


def test_sqlite_persistence_wal_and_reopen(tmp_path: Path) -> None:
    db_path = tmp_path / "hub" / "hub.sqlite3"
    store = HubStore(db_path)

    # Verifica WAL e foreign_keys ligados
    conn = sqlite3.connect(db_path)
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert str(mode).lower() == "wal"
    finally:
        conn.close()

    item = store.upsert_installed_item(
        server_id=SRV_A,
        kind="mod",
        filename="lithium-fabric-0.14.jar",
        sha512="a" * 128,
        sha1="b" * 40,
        source="modrinth",
        project_id="gvQqBUqZ",
        version_id="ver12345",
        version_number="0.14.0",
        project_slug="lithium",
        project_title="Lithium",
    )
    assert item["project_slug"] == "lithium"

    op_id = store.record_operation_start(
        server_id=SRV_A,
        actor_user_id=1,
        actor_username="admin",
        op_type="install",
        summary="Instalar Lithium 0.14.0",
        details={"filename": "lithium-fabric-0.14.jar"},
    )
    assert store.finish_operation(op_id, status="completed", details={"filename": "lithium-fabric-0.14.jar", "ok": True})
    store.close()

    # Reabre nova conexao no mesmo arquivo (migracao idempotente + dados preservados)
    reopened = HubStore(db_path)
    try:
        items = reopened.list_installed_items(SRV_A, kind="mod")
        assert len(items) == 1
        assert items[0]["filename"] == "lithium-fabric-0.14.jar"
        assert items[0]["sha512"] == "a" * 128
        assert reopened.list_installed_items(SRV_B) == []

        hist = reopened.list_operation_history(SRV_A)
        assert len(hist) == 1
        assert hist[0]["op_id"] == op_id
        assert hist[0]["status"] == "completed"
        assert hist[0]["actor_username"] == "admin"
        assert hist[0]["details"]["ok"] is True
        assert hist[0]["finished_at"] is not None
        assert reopened.list_operation_history(SRV_B) == []

        assert reopened.delete_installed_item(SRV_A, "mod", "lithium-fabric-0.14.jar") is True
        assert reopened.list_installed_items(SRV_A) == []
    finally:
        reopened.close()


def test_server_lock_409_same_server_and_free_on_other_server(tmp_path: Path) -> None:
    store = HubStore(tmp_path / "locks.sqlite3")
    try:
        with store.server_lock(SRV_A, "install") as lease_a:
            # Concorrencia no mesmo server_id -> ServerLockError (409)
            with pytest.raises(ServerLockError) as ei:
                store.acquire_lock(SRV_A, "remove")
            assert ei.value.status_code == 409
            assert ei.value.code == "SERVER_OPERATION_IN_PROGRESS"
            assert ei.value.op_id == lease_a.op_id

            # Outro server_id segue 100% livre (RNF-ISO-01)
            with store.server_lock(SRV_B, "update") as lease_b:
                assert lease_b.server_id == SRV_B
                assert store.get_active_lock(SRV_A) is not None
                assert store.get_active_lock(SRV_B) is not None

            assert store.get_active_lock(SRV_B) is None

        # Apos liberar, SRV_A volta a aceitar lock
        assert store.get_active_lock(SRV_A) is None
        with store.server_lock(SRV_A, "remove"):
            assert store.get_active_lock(SRV_A) is not None
    finally:
        store.close()


def test_server_lock_multithreaded_contention(tmp_path: Path) -> None:
    store = HubStore(tmp_path / "threads.sqlite3")
    barrier = threading.Barrier(4)
    acquired: list[str] = []
    conflicts: list[int] = []
    guard = threading.Lock()

    def worker() -> None:
        barrier.wait()
        try:
            lease = store.acquire_lock(SRV_A, "install", ttl_seconds=30)
            with guard:
                acquired.append(lease.op_id)
        except ServerLockError as exc:
            with guard:
                conflicts.append(exc.status_code)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    try:
        assert len(acquired) == 1
        assert conflicts == [409, 409, 409]
    finally:
        store.close()


def test_orphan_lock_expires_and_old_owner_cannot_release_new_lock(tmp_path: Path) -> None:
    now = [datetime(2026, 11, 24, 12, 0, 0, tzinfo=timezone.utc)]
    store = HubStore(tmp_path / "orphan.sqlite3", clock=lambda: now[0])
    try:
        old_lease = store.acquire_lock(SRV_A, "install", ttl_seconds=60)
        # Antes de expirar, segue bloqueado
        now[0] += timedelta(seconds=30)
        with pytest.raises(ServerLockError):
            store.acquire_lock(SRV_A, "update", ttl_seconds=60)

        # Apos expirar (crash simulado), novo lock e concedido
        now[0] += timedelta(seconds=31)
        assert store.get_active_lock(SRV_A) is None
        new_lease = store.acquire_lock(SRV_A, "update", ttl_seconds=60)
        assert new_lease.op_id != old_lease.op_id

        # Tentativa tardia do dono antigo nao derruba o novo lock
        assert store.release_lock(SRV_A, old_lease.op_id) is False
        assert store.get_active_lock(SRV_A)["op_id"] == new_lease.op_id
        assert store.release_lock(SRV_A, new_lease.op_id) is True
    finally:
        store.close()


def test_history_route_auth_403_and_active_lock(tmp_path: Path) -> None:
    def crafty_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path.rstrip("/")
        if path == "/api/v2/auth/login":
            return httpx.Response(200, json={"status": "ok", "data": {"token": TOKEN}})
        if request.headers.get("Authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401, json={"status": "error", "error": "INVALID_TOKEN"})
        if path == "/api/v2/users/@me":
            return httpx.Response(200, json={"status": "ok", "data": {"user_id": 1, "username": "admin"}})
        if path == f"/api/v2/servers/{SRV_A}":
            return httpx.Response(200, json={"status": "ok", "data": {"server_id": SRV_A, "server_name": "Survival"}})
        if path == f"/api/v2/servers/{NOPERM}":
            return httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED"})
        return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})

    store = HubStore(tmp_path / "route.sqlite3")
    op_id = store.record_operation_start(
        server_id=SRV_A,
        actor_user_id=1,
        actor_username="admin",
        op_type="install",
        summary="Instalar Fabric API",
    )
    store.finish_operation(op_id, status="completed")
    lease = store.acquire_lock(SRV_A, "update")

    app = create_app(
        crafty_client=CraftyClient("https://crafty.local", transport=httpx.MockTransport(crafty_handler)),
        hub_store=store,
        modrinth_client=ModrinthClient(),
    )
    tc = TestClient(app)

    try:
        # Anonimo -> 401
        assert tc.get(f"/api/servers/{SRV_A}/mods/history").status_code == 401

        assert tc.post("/api/auth/login", json={"username": "admin", "password": "pw"}, headers=CSRF).status_code == 200

        # 403 do Crafty preservado sem derrubar sessao
        assert tc.get(f"/api/servers/{NOPERM}/mods/history").status_code == 403
        assert tc.get("/api/auth/me").status_code == 200

        res = tc.get(f"/api/servers/{SRV_A}/mods/history")
        assert res.status_code == 200
        body = res.json()
        assert body["server_id"] == SRV_A
        assert body["active_lock"]["op_id"] == lease.op_id
        assert len(body["entries"]) == 1
        assert body["entries"][0]["op_id"] == op_id
    finally:
        store.close()
