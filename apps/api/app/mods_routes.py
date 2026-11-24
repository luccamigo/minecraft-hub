"""Rotas de leitura da Fase 3 (F3-01 / F3-02): busca Modrinth, versoes e historico por servidor."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from app.crafty_client import CraftyClient, CraftyError
from app.hub_store import HubStore, ServerLockError
from app.modrinth_client import ModrinthClient, ModrinthError
from app.sessions import SessionRecord


def _raise_crafty_access_error(exc: CraftyError) -> None:
    if exc.status_code == 401:
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.") from exc
    if exc.status_code == 403:
        raise HTTPException(
            status_code=403,
            detail="Você não tem permissão para gerenciar mods/plugins neste servidor.",
        ) from exc
    if exc.status_code == 404:
        raise HTTPException(status_code=404, detail="Servidor não encontrado.") from exc
    if exc.status_code == 503 and exc.code == "CRAFTY_UNREACHABLE":
        raise HTTPException(status_code=503, detail="Não foi possível conectar ao Crafty.") from exc
    raise HTTPException(status_code=502, detail="Não foi possível validar acesso ao servidor.") from exc


def _raise_modrinth_error(exc: ModrinthError) -> None:
    raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


def build_mods_router(
    *,
    crafty: CraftyClient,
    hub_store: HubStore,
    modrinth: ModrinthClient,
    require_session: Callable[..., SessionRecord],
    validate_server_id: Callable[[str], str],
) -> APIRouter:
    router = APIRouter(tags=["mods"])

    async def _ensure_server_access(session: SessionRecord, server_id: str) -> str:
        sid = validate_server_id(server_id)
        try:
            await crafty.get_server(session.crafty_token, sid)
        except CraftyError as exc:
            _raise_crafty_access_error(exc)
        return sid

    @router.get("/api/servers/{server_id}/mods/search")
    async def search_server_mods(
        server_id: str,
        q: str = Query(default="", max_length=120),
        game_version: str = Query(min_length=1, max_length=48),
        loader: str = Query(min_length=1, max_length=32),
        project_type: Literal["mod", "plugin"] = Query(default="mod"),
        category: str | None = Query(default=None, max_length=48),
        index: Literal["relevance", "downloads", "follows", "newest", "updated"] = Query(default="relevance"),
        limit: int = Query(default=20, ge=1, le=50),
        offset: int = Query(default=0, ge=0, le=5000),
        session: SessionRecord = Depends(require_session),
    ) -> dict[str, Any]:
        sid = await _ensure_server_access(session, server_id)
        categories = [category] if category else None
        try:
            res = await modrinth.search_projects(
                q,
                game_version=game_version,
                loader=loader,
                project_type=project_type,
                categories=categories,
                index=index,
                limit=limit,
                offset=offset,
            )
        except ModrinthError as exc:
            _raise_modrinth_error(exc)
        return {
            "server_id": sid,
            "query": q.strip(),
            "filters": {
                "game_version": game_version.strip(),
                "loader": loader.strip().lower(),
                "project_type": project_type,
                "category": category.strip().lower() if category else None,
                "index": index,
            },
            **res,
        }

    @router.get("/api/servers/{server_id}/mods/projects/{project_id}/versions")
    async def get_server_mod_project_versions(
        server_id: str,
        project_id: str,
        game_version: str | None = Query(default=None, max_length=48),
        loader: str | None = Query(default=None, max_length=32),
        session: SessionRecord = Depends(require_session),
    ) -> dict[str, Any]:
        sid = await _ensure_server_access(session, server_id)
        try:
            res = await modrinth.get_project_versions(
                project_id,
                game_version=game_version,
                loader=loader,
            )
        except ModrinthError as exc:
            _raise_modrinth_error(exc)
        return {
            "server_id": sid,
            "project": res["project"],
            "versions": res["versions"],
        }

    @router.get("/api/servers/{server_id}/mods/history")
    async def get_server_mod_history(
        server_id: str,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=10000),
        session: SessionRecord = Depends(require_session),
    ) -> dict[str, Any]:
        sid = await _ensure_server_access(session, server_id)
        entries = hub_store.list_operation_history(sid, limit=limit, offset=offset)
        active_lock = hub_store.get_active_lock(sid)
        return {
            "server_id": sid,
            "active_lock": active_lock,
            "entries": entries,
        }

    return router


def raise_lock_conflict(exc: ServerLockError) -> None:
    """Helper reutilizavel (F3-03/F3-04) para traduzir ServerLockError em HTTP 409."""
    raise HTTPException(
        status_code=409,
        detail={
            "code": exc.code,
            "detail": exc.detail,
            "server_id": exc.server_id,
            "op_id": exc.op_id,
            "op_type": exc.op_type,
            "expires_at": exc.expires_at,
        },
    ) from exc
