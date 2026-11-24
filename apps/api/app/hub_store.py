"""F3-01: Persistencia SQLite do Minecraft Hub e trava logica por server_id.

Armazena inventario verificado de mods/plugins, historico auditavel de operacoes
e travas logicas por server_id com expiracao (evitando lock orfao apos crash).
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ALLOWED_ITEM_KINDS = frozenset({"mod", "plugin"})
ALLOWED_ITEM_SOURCES = frozenset({"modrinth", "manual"})
ALLOWED_OP_STATUSES = frozenset({"running", "completed", "failed", "partial"})
DEFAULT_LOCK_TTL_SECONDS = 300


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")


class ServerLockError(Exception):
    """Conflito de concorrencia no mesmo server_id (traduzido para HTTP 409)."""

    def __init__(
        self,
        server_id: str,
        *,
        op_id: str,
        op_type: str,
        expires_at: str,
        detail: str | None = None,
    ) -> None:
        self.status_code = 409
        self.code = "SERVER_OPERATION_IN_PROGRESS"
        self.server_id = server_id
        self.op_id = op_id
        self.op_type = op_type
        self.expires_at = expires_at
        self.detail = (
            detail
            or "Uma operação de mods/plugins já está em andamento neste servidor. Aguarde a conclusão."
        )
        super().__init__(self.detail)


@dataclass(frozen=True)
class LockLease:
    server_id: str
    op_id: str
    op_type: str
    acquired_at: str
    expires_at: str


_MIGRATION_V1_SQL = """
CREATE TABLE IF NOT EXISTS installed_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('mod', 'plugin')),
    filename TEXT NOT NULL,
    sha512 TEXT NOT NULL,
    sha1 TEXT,
    source TEXT NOT NULL CHECK (source IN ('modrinth', 'manual')),
    project_id TEXT,
    version_id TEXT,
    version_number TEXT,
    project_slug TEXT,
    project_title TEXT,
    installed_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (server_id, kind, filename)
);

CREATE INDEX IF NOT EXISTS idx_installed_items_server
    ON installed_items (server_id, kind);

CREATE INDEX IF NOT EXISTS idx_installed_items_sha512
    ON installed_items (sha512);

CREATE TABLE IF NOT EXISTS operation_history (
    op_id TEXT PRIMARY KEY,
    server_id TEXT NOT NULL,
    actor_user_id TEXT,
    actor_username TEXT NOT NULL,
    op_type TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'completed', 'failed', 'partial')),
    summary TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    started_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_operation_history_server_started
    ON operation_history (server_id, started_at DESC);

CREATE TABLE IF NOT EXISTS server_locks (
    server_id TEXT PRIMARY KEY,
    op_id TEXT NOT NULL,
    op_type TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
"""


class HubStore:
    """Camada SQLite thread-safe do Minecraft Hub (WAL + foreign_keys + locks por servidor)."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._raw_path = str(db_path)
        self._is_memory = self._raw_path == ":memory:"
        self._clock = clock or _utc_now
        self._lock = threading.RLock()

        if not self._is_memory:
            path_obj = Path(self._raw_path)
            path_obj.parent.mkdir(parents=True, exist_ok=True)

        self._conn = sqlite3.connect(
            self._raw_path,
            check_same_thread=False,
            isolation_level=None,  # controle explicito de transacoes (BEGIN IMMEDIATE)
        )
        self._conn.row_factory = sqlite3.Row
        self._configure_and_migrate()

    @property
    def db_path(self) -> str:
        return self._raw_path

    def _configure_and_migrate(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA busy_timeout = 5000")
            if not self._is_memory:
                self._conn.execute("PRAGMA journal_mode = WAL")
                self._conn.execute("PRAGMA synchronous = NORMAL")

            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        version INTEGER PRIMARY KEY,
                        applied_at TEXT NOT NULL
                    )
                    """
                )
                row = self._conn.execute(
                    "SELECT 1 FROM schema_migrations WHERE version = 1"
                ).fetchone()
                if row is None:
                    for stmt in _MIGRATION_V1_SQL.strip().split(";"):
                        cleaned = stmt.strip()
                        if cleaned:
                            self._conn.execute(cleaned)
                    self._conn.execute(
                        "INSERT INTO schema_migrations (version, applied_at) VALUES (1, ?)",
                        (_iso(self._clock()),),
                    )
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------ server_locks (RNF-ISO-01)
    def acquire_lock(
        self,
        server_id: str,
        op_type: str,
        *,
        ttl_seconds: int = DEFAULT_LOCK_TTL_SECONDS,
        op_id: str | None = None,
    ) -> LockLease:
        if ttl_seconds < 1:
            raise ValueError("ttl_seconds deve ser >= 1.")
        lease_op_id = op_id or str(uuid.uuid4())
        now = self._clock()
        now_iso = _iso(now)
        expires_iso = _iso(now + timedelta(seconds=ttl_seconds))

        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                # Limpa trava orfa expirada apenas deste server_id
                self._conn.execute(
                    "DELETE FROM server_locks WHERE server_id = ? AND expires_at <= ?",
                    (server_id, now_iso),
                )
                existing = self._conn.execute(
                    "SELECT server_id, op_id, op_type, acquired_at, expires_at FROM server_locks WHERE server_id = ?",
                    (server_id,),
                ).fetchone()
                if existing is not None:
                    self._conn.execute("ROLLBACK")
                    raise ServerLockError(
                        server_id,
                        op_id=str(existing["op_id"]),
                        op_type=str(existing["op_type"]),
                        expires_at=str(existing["expires_at"]),
                    )
                self._conn.execute(
                    """
                    INSERT INTO server_locks (server_id, op_id, op_type, acquired_at, expires_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (server_id, lease_op_id, op_type, now_iso, expires_iso),
                )
                self._conn.execute("COMMIT")
            except ServerLockError:
                raise
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

        return LockLease(
            server_id=server_id,
            op_id=lease_op_id,
            op_type=op_type,
            acquired_at=now_iso,
            expires_at=expires_iso,
        )

    def release_lock(self, server_id: str, op_id: str) -> bool:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                cur = self._conn.execute(
                    "DELETE FROM server_locks WHERE server_id = ? AND op_id = ?",
                    (server_id, op_id),
                )
                self._conn.execute("COMMIT")
                return cur.rowcount > 0
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def get_active_lock(self, server_id: str) -> dict[str, Any] | None:
        now_iso = _iso(self._clock())
        with self._lock:
            row = self._conn.execute(
                """
                SELECT server_id, op_id, op_type, acquired_at, expires_at
                FROM server_locks
                WHERE server_id = ? AND expires_at > ?
                """,
                (server_id, now_iso),
            ).fetchone()
            return dict(row) if row is not None else None

    @contextmanager
    def server_lock(
        self,
        server_id: str,
        op_type: str,
        *,
        ttl_seconds: int = DEFAULT_LOCK_TTL_SECONDS,
        op_id: str | None = None,
    ) -> Iterator[LockLease]:
        lease = self.acquire_lock(server_id, op_type, ttl_seconds=ttl_seconds, op_id=op_id)
        try:
            yield lease
        finally:
            self.release_lock(server_id, lease.op_id)

    # ------------------------------------------------------------ installed_items
    def upsert_installed_item(
        self,
        *,
        server_id: str,
        kind: str,
        filename: str,
        sha512: str,
        source: str,
        sha1: str | None = None,
        project_id: str | None = None,
        version_id: str | None = None,
        version_number: str | None = None,
        project_slug: str | None = None,
        project_title: str | None = None,
    ) -> dict[str, Any]:
        if kind not in ALLOWED_ITEM_KINDS:
            raise ValueError(f"kind inválido: {kind}")
        if source not in ALLOWED_ITEM_SOURCES:
            raise ValueError(f"source inválido: {source}")
        now_iso = _iso(self._clock())

        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._conn.execute(
                    """
                    INSERT INTO installed_items (
                        server_id, kind, filename, sha512, sha1, source,
                        project_id, version_id, version_number, project_slug, project_title,
                        installed_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(server_id, kind, filename) DO UPDATE SET
                        sha512 = excluded.sha512,
                        sha1 = excluded.sha1,
                        source = excluded.source,
                        project_id = excluded.project_id,
                        version_id = excluded.version_id,
                        version_number = excluded.version_number,
                        project_slug = excluded.project_slug,
                        project_title = excluded.project_title,
                        updated_at = excluded.updated_at
                    """,
                    (
                        server_id,
                        kind,
                        filename,
                        sha512.lower(),
                        sha1.lower() if sha1 else None,
                        source,
                        project_id,
                        version_id,
                        version_number,
                        project_slug,
                        project_title,
                        now_iso,
                        now_iso,
                    ),
                )
                row = self._conn.execute(
                    """
                    SELECT * FROM installed_items
                    WHERE server_id = ? AND kind = ? AND filename = ?
                    """,
                    (server_id, kind, filename),
                ).fetchone()
                self._conn.execute("COMMIT")
                return dict(row)
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def list_installed_items(
        self,
        server_id: str,
        *,
        kind: str | None = None,
    ) -> list[dict[str, Any]]:
        if kind is not None and kind not in ALLOWED_ITEM_KINDS:
            raise ValueError(f"kind inválido: {kind}")
        with self._lock:
            if kind is None:
                rows = self._conn.execute(
                    "SELECT * FROM installed_items WHERE server_id = ? ORDER BY filename COLLATE NOCASE ASC",
                    (server_id,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM installed_items WHERE server_id = ? AND kind = ? ORDER BY filename COLLATE NOCASE ASC",
                    (server_id, kind),
                ).fetchall()
            return [dict(r) for r in rows]

    def delete_installed_item(self, server_id: str, kind: str, filename: str) -> bool:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                cur = self._conn.execute(
                    "DELETE FROM installed_items WHERE server_id = ? AND kind = ? AND filename = ?",
                    (server_id, kind, filename),
                )
                self._conn.execute("COMMIT")
                return cur.rowcount > 0
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    # ------------------------------------------------------------ operation_history
    def record_operation_start(
        self,
        *,
        server_id: str,
        actor_user_id: str | int | None,
        actor_username: str,
        op_type: str,
        summary: str,
        details: dict[str, Any] | None = None,
        op_id: str | None = None,
    ) -> str:
        eid = op_id or str(uuid.uuid4())
        now_iso = _iso(self._clock())
        details_json = json.dumps(details or {}, ensure_ascii=False)
        uid_str = str(actor_user_id) if actor_user_id is not None else None

        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._conn.execute(
                    """
                    INSERT INTO operation_history (
                        op_id, server_id, actor_user_id, actor_username,
                        op_type, status, summary, details_json, started_at, finished_at
                    ) VALUES (?, ?, ?, ?, ?, 'running', ?, ?, ?, NULL)
                    """,
                    (eid, server_id, uid_str, actor_username, op_type, summary, details_json, now_iso),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise
        return eid

    def finish_operation(
        self,
        op_id: str,
        *,
        status: str,
        summary: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> bool:
        if status not in ALLOWED_OP_STATUSES:
            raise ValueError(f"status inválido: {status}")
        now_iso = _iso(self._clock())

        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                row = self._conn.execute(
                    "SELECT summary, details_json FROM operation_history WHERE op_id = ?",
                    (op_id,),
                ).fetchone()
                if row is None:
                    self._conn.execute("ROLLBACK")
                    return False
                final_summary = summary if summary is not None else str(row["summary"])
                final_details = (
                    json.dumps(details, ensure_ascii=False)
                    if details is not None
                    else str(row["details_json"])
                )
                self._conn.execute(
                    """
                    UPDATE operation_history
                    SET status = ?, summary = ?, details_json = ?, finished_at = ?
                    WHERE op_id = ?
                    """,
                    (status, final_summary, final_details, now_iso, op_id),
                )
                self._conn.execute("COMMIT")
                return True
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def list_operation_history(
        self,
        server_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 200))
        safe_offset = max(0, int(offset))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT op_id, server_id, actor_user_id, actor_username,
                       op_type, status, summary, details_json, started_at, finished_at
                FROM operation_history
                WHERE server_id = ?
                ORDER BY started_at DESC
                LIMIT ? OFFSET ?
                """,
                (server_id, safe_limit, safe_offset),
            ).fetchall()

        entries: list[dict[str, Any]] = []
        for r in rows:
            try:
                details = json.loads(r["details_json"] or "{}")
            except ValueError:
                details = {}
            entries.append(
                {
                    "op_id": r["op_id"],
                    "server_id": r["server_id"],
                    "actor_user_id": r["actor_user_id"],
                    "actor_username": r["actor_username"],
                    "op_type": r["op_type"],
                    "status": r["status"],
                    "summary": r["summary"],
                    "details": details,
                    "started_at": r["started_at"],
                    "finished_at": r["finished_at"],
                }
            )
        return entries
