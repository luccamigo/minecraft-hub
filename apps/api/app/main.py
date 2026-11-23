import asyncio
import json
import ssl
import uuid
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Callable
from urllib.parse import urlparse

import websockets
from fastapi import Cookie, Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.config import Settings, load_settings
from app.crafty_client import CraftyClient, CraftyError, normalize_stats
from app.sessions import LoginRateLimiter, SessionRecord, SessionStore

SESSION_COOKIE = "mchub_session"
CSRF_HEADER_NAME = "X-Requested-With"
CSRF_HEADER_VALUE = "MinecraftHub"
ALLOWED_ACTIONS = frozenset({"start_server", "stop_server", "restart_server"})

WsConnector = Callable[[str, dict[str, str], ssl.SSLContext | None], Any]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


class StdinRequest(BaseModel):
    command: str = Field(min_length=1, max_length=2048)


@asynccontextmanager
async def _default_ws_connector(
    url: str,
    headers: dict[str, str],
    ssl_ctx: ssl.SSLContext | None,
) -> AsyncIterator[Any]:
    async with websockets.connect(
        url,
        additional_headers=headers,
        ssl=ssl_ctx,
        open_timeout=10,
        ping_interval=20,
        ping_timeout=20,
    ) as upstream:
        yield upstream


def _translate_crafty_ws_message(raw_message: str, server_id: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(raw_message)
    except (ValueError, TypeError):
        return None
    if not isinstance(parsed, dict):
        return None

    event_name = parsed.get("event")
    data = parsed.get("data")
    if not isinstance(event_name, str) or not event_name:
        return None

    # Isolate strictly to the requested server_id whenever payload identifies a server
    if isinstance(data, dict):
        payload_sid = data.get("server_id")
        if isinstance(payload_sid, dict):
            payload_sid = payload_sid.get("server_id") or payload_sid.get("id")
        if not payload_sid:
            payload_sid = data.get("id")
        if payload_sid is not None and str(payload_sid) and str(payload_sid).lower() != server_id:
            return None

    if event_name == "vterm_new_line":
        if isinstance(data, dict):
            line = data.get("line", "")
        else:
            line = "" if data is None else str(data)
        return {"type": "log", "server_id": server_id, "line": str(line)}

    if event_name == "update_server_details":
        stats = normalize_stats(data if isinstance(data, dict) else {}, server_id=server_id)
        return {"type": "stats", "server_id": server_id, "stats": stats}

    if event_name in ("update_button_status", "send_start_reload"):
        return {"type": "event", "server_id": server_id, "event": event_name, "data": data}

    return None


def create_app(
    settings: Settings | None = None,
    crafty_client: CraftyClient | None = None,
    session_store: SessionStore | None = None,
    login_limiter: LoginRateLimiter | None = None,
    ws_connector: WsConnector | None = None,
    ws_session_check_interval: float = 5.0,
) -> FastAPI:
    cfg = settings or load_settings()
    crafty = crafty_client or CraftyClient(cfg.crafty_base_url, verify_tls=cfg.crafty_verify_tls)
    sessions = session_store or SessionStore(ttl_seconds=cfg.session_ttl_seconds)
    limiter = login_limiter or LoginRateLimiter(max_attempts=5, window_seconds=60)
    connector = ws_connector or _default_ws_connector
    allowed_origins = set(cfg.cors_origins)
    active_ws_by_session: dict[str, set[WebSocket]] = {}

    app = FastAPI(title="Minecraft Hub BFF", version="0.2.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", CSRF_HEADER_NAME],
    )

    def verify_csrf(request: Request) -> None:
        if request.headers.get(CSRF_HEADER_NAME) != CSRF_HEADER_VALUE:
            raise HTTPException(status_code=403, detail="Cabeçalho anti-CSRF ausente ou inválido.")
        origin = request.headers.get("origin")
        referer = request.headers.get("referer")
        if origin:
            if origin not in allowed_origins:
                raise HTTPException(status_code=403, detail="Origem não autorizada.")
        elif referer:
            parsed = urlparse(referer)
            ref_origin = f"{parsed.scheme}://{parsed.netloc}"
            if ref_origin not in allowed_origins:
                raise HTTPException(status_code=403, detail="Origem não autorizada.")

    def require_session(mchub_session: str | None = Cookie(default=None, alias=SESSION_COOKIE)) -> SessionRecord:
        record = sessions.get(mchub_session)
        if not record:
            raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
        return record

    def validate_server_id(server_id: str) -> str:
        try:
            parsed = uuid.UUID(server_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Identificador de servidor inválido (esperado UUID).") from exc
        if str(parsed) != server_id.lower():
            raise HTTPException(status_code=400, detail="Identificador de servidor inválido (esperado UUID).")
        return server_id.lower()

    async def _close_session_websockets(session_id: str | None) -> None:
        if not session_id:
            return
        sockets = list(active_ws_by_session.pop(session_id, set()))
        for ws in sockets:
            try:
                await ws.close(code=4001, reason="Sessão encerrada.")
            except Exception:
                pass

    @app.get("/api/health")
    async def health() -> dict:
        crafty_health = await crafty.check_health()
        return {"status": "ok", "crafty": crafty_health}

    @app.post("/api/auth/login", dependencies=[Depends(verify_csrf)])
    async def login(
        payload: LoginRequest,
        request: Request,
        response: Response,
        mchub_session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict:
        client_ip = request.client.host if request.client else "unknown"
        ip_key = f"ip:{client_ip}"
        user_key = f"user:{payload.username.strip().lower()}"
        if not limiter.check_and_record(ip_key) or not limiter.check_and_record(user_key):
            raise HTTPException(status_code=429, detail="Muitas tentativas de login. Aguarde antes de tentar novamente.")

        try:
            token = await crafty.login(payload.username, payload.password)
        except CraftyError as exc:
            if exc.status_code == 503:
                raise HTTPException(status_code=503, detail="Serviço Crafty indisponível no momento.") from exc
            raise HTTPException(status_code=401, detail="Credenciais inválidas.") from exc

        limiter.reset(ip_key)
        limiter.reset(user_key)
        sessions.delete(mchub_session)
        await _close_session_websockets(mchub_session)
        session_id = sessions.create(crafty_token=token, username=payload.username)
        response.set_cookie(
            key=SESSION_COOKIE,
            value=session_id,
            httponly=True,
            samesite="lax",
            secure=cfg.cookie_secure,
            max_age=cfg.session_ttl_seconds,
        )
        return {"status": "ok", "username": payload.username}

    @app.post("/api/auth/logout", dependencies=[Depends(verify_csrf)])
    async def logout(
        response: Response,
        mchub_session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict:
        sessions.delete(mchub_session)
        await _close_session_websockets(mchub_session)
        response.delete_cookie(
            key=SESSION_COOKIE,
            httponly=True,
            samesite="lax",
            secure=cfg.cookie_secure,
        )
        return {"status": "ok"}

    @app.get("/api/auth/me")
    async def me(session: SessionRecord = Depends(require_session)) -> dict:
        try:
            profile = await crafty.get_me(session.crafty_token)
        except CraftyError as exc:
            raise HTTPException(status_code=exc.status_code, detail="Não foi possível carregar o perfil.") from exc
        return {"status": "ok", "user": profile}

    @app.get("/api/servers")
    async def list_servers(session: SessionRecord = Depends(require_session)) -> dict:
        try:
            servers = await crafty.list_servers(session.crafty_token)
        except CraftyError as exc:
            raise HTTPException(status_code=exc.status_code, detail="Não foi possível listar servidores.") from exc
        return {"status": "ok", "servers": servers}

    @app.get("/api/servers/{server_id}")
    async def get_server(server_id: str, session: SessionRecord = Depends(require_session)) -> dict:
        sid = validate_server_id(server_id)
        try:
            detail = await crafty.get_server(session.crafty_token, sid)
        except CraftyError as exc:
            raise HTTPException(status_code=exc.status_code, detail="Não foi possível carregar o servidor.") from exc
        return {"status": "ok", **detail}

    @app.get("/api/servers/{server_id}/stats")
    async def get_server_stats(server_id: str, session: SessionRecord = Depends(require_session)) -> dict:
        sid = validate_server_id(server_id)
        try:
            stats = await crafty.get_server_stats(session.crafty_token, sid)
        except CraftyError as exc:
            msg = "Sem permissão para visualizar métricas deste servidor." if exc.status_code == 403 else "Não foi possível carregar as métricas do servidor."
            raise HTTPException(status_code=exc.status_code, detail=msg) from exc
        return {"status": "ok", "server_id": sid, "stats": stats}

    @app.get("/api/servers/{server_id}/history")
    async def get_server_history(
        server_id: str,
        limit: int = Query(default=120, ge=1, le=500),
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        try:
            history = await crafty.get_server_history(session.crafty_token, sid)
        except CraftyError as exc:
            msg = "Sem permissão para visualizar o histórico deste servidor." if exc.status_code == 403 else "Não foi possível carregar o histórico do servidor."
            raise HTTPException(status_code=exc.status_code, detail=msg) from exc
        return {"status": "ok", "server_id": sid, "history": history[-limit:]}

    @app.get("/api/servers/{server_id}/logs")
    async def get_server_logs(
        server_id: str,
        file: bool = Query(default=False),
        colors: bool = Query(default=False),
        raw: bool = Query(default=False),
        html: bool = Query(default=False),
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        if html:
            raise HTTPException(status_code=400, detail="Formato HTML de logs não é permitido.")
        try:
            logs = await crafty.get_server_logs(
                session.crafty_token,
                sid,
                file=file,
                colors=colors,
                raw=raw,
                html=False,
            )
        except CraftyError as exc:
            msg = "Sem permissão para visualizar os logs deste servidor." if exc.status_code == 403 else "Não foi possível carregar os logs do servidor."
            raise HTTPException(status_code=exc.status_code, detail=msg) from exc
        return {"status": "ok", "server_id": sid, "logs": logs}

    @app.post("/api/servers/{server_id}/action/{action}", dependencies=[Depends(verify_csrf)])
    async def server_action(
        server_id: str,
        action: str,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        if action not in ALLOWED_ACTIONS:
            raise HTTPException(status_code=400, detail="Ação não permitida na Fase 1.")
        try:
            await crafty.send_action(session.crafty_token, sid, action)
        except CraftyError as exc:
            msg = "Sem permissão para executar esta ação." if exc.status_code == 403 else "Falha ao executar ação no servidor."
            raise HTTPException(status_code=exc.status_code, detail=msg) from exc
        return {"status": "ok", "server_id": sid, "action": action}

    @app.post("/api/servers/{server_id}/stdin", dependencies=[Depends(verify_csrf)])
    async def server_stdin(
        server_id: str,
        payload: StdinRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        raw_command = payload.command
        if any(
            ch in ("\r", "\n", "\u2028", "\u2029") or ord(ch) < 32 or ord(ch) == 0x7F
            for ch in raw_command
        ):
            raise HTTPException(status_code=400, detail="Comando contém caracteres de controle não permitidos.")
        command = raw_command.strip()
        if not command:
            raise HTTPException(status_code=400, detail="Comando inválido.")
        try:
            await crafty.send_stdin(session.crafty_token, sid, command)
        except CraftyError as exc:
            if exc.status_code == 403:
                msg = "Sem permissão para enviar comandos ao console."
            elif exc.status_code == 409:
                msg = "Servidor não está em execução."
            else:
                msg = "Falha ao enviar comando ao console."
            raise HTTPException(status_code=exc.status_code, detail=msg) from exc
        return {"status": "ok", "server_id": sid, "command": command}

    @app.websocket("/api/ws/servers/{server_id}/console")
    async def server_console_ws(websocket: WebSocket, server_id: str) -> None:
        origin = websocket.headers.get("origin")
        if not origin or origin not in allowed_origins:
            await websocket.close(code=1008, reason="Origem não autorizada.")
            return

        session_id = websocket.cookies.get(SESSION_COOKIE)
        session = sessions.get(session_id)
        if not session or not session_id:
            await websocket.close(code=1008, reason="Sessão inválida ou expirada.")
            return

        try:
            sid = validate_server_id(server_id)
        except HTTPException:
            await websocket.close(code=1008, reason="Identificador de servidor inválido.")
            return

        # Pre-authorize server access and LOGS permission before opening upstream WS (T-04)
        try:
            await crafty.get_server_logs(session.crafty_token, sid)
        except CraftyError:
            await websocket.close(code=1008, reason="Sem permissão para acessar o console deste servidor.")
            return

        # Revalidate session after async pre-check to close TOCTOU window (B-F2-1)
        session = sessions.get(session_id)
        if not session:
            await websocket.close(code=1008, reason="Sessão inválida ou expirada.")
            return

        await websocket.accept()
        active_ws_by_session.setdefault(session_id, set()).add(websocket)

        upstream_url = crafty.build_ws_url(sid)
        upstream_headers = {"Cookie": f"token={session.crafty_token}"}
        ssl_ctx = crafty.ws_ssl_context()

        try:
            async with connector(upstream_url, upstream_headers, ssl_ctx) as upstream:
                if not sessions.get(session_id):
                    await websocket.close(code=4001, reason="Sessão expirada.")
                    return
                await websocket.send_json({"type": "connected", "server_id": sid})

                async def pump_upstream() -> None:
                    try:
                        async for raw_msg in upstream:
                            if not sessions.get(session_id):
                                await websocket.close(code=4001, reason="Sessão expirada.")
                                return
                            if isinstance(raw_msg, bytes):
                                raw_msg = raw_msg.decode("utf-8", errors="replace")
                            translated = _translate_crafty_ws_message(raw_msg, sid)
                            if translated is not None:
                                await websocket.send_json(translated)
                    except (WebSocketDisconnect, asyncio.CancelledError):
                        return

                async def pump_client() -> None:
                    try:
                        while True:
                            try:
                                raw_client = await asyncio.wait_for(
                                    websocket.receive_text(),
                                    timeout=ws_session_check_interval,
                                )
                            except asyncio.TimeoutError:
                                if not sessions.get(session_id):
                                    await websocket.close(code=4001, reason="Sessão expirada.")
                                    return
                                continue
                            if not sessions.get(session_id):
                                await websocket.close(code=4001, reason="Sessão expirada.")
                                return
                            try:
                                msg = json.loads(raw_client)
                            except ValueError:
                                continue
                            if isinstance(msg, dict) and msg.get("type") == "ping":
                                await websocket.send_json({"type": "pong"})
                    except (WebSocketDisconnect, asyncio.CancelledError):
                        return

                t_up = asyncio.create_task(pump_upstream())
                t_cl = asyncio.create_task(pump_client())
                try:
                    done, pending = await asyncio.wait({t_up, t_cl}, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for task in (t_up, t_cl):
                        if not task.done():
                            task.cancel()
                    await asyncio.gather(t_up, t_cl, return_exceptions=True)

                for task in done:
                    if task.cancelled():
                        continue
                    exc = task.exception()
                    if exc is not None and not isinstance(exc, (WebSocketDisconnect, asyncio.CancelledError)):
                        raise exc
        except (WebSocketDisconnect, asyncio.CancelledError):
            pass
        except Exception:
            try:
                await websocket.send_json(
                    {
                        "type": "error",
                        "code": "CRAFTY_WS_UNAVAILABLE",
                        "detail": "Conexão em tempo real com o Crafty indisponível.",
                    }
                )
            except Exception:
                pass
            try:
                await websocket.close(code=1011, reason="Erro na conexão upstream.")
            except Exception:
                pass
        finally:
            bucket = active_ws_by_session.get(session_id)
            if bucket is not None:
                bucket.discard(websocket)
                if not bucket:
                    active_ws_by_session.pop(session_id, None)

    return app


app = create_app()
