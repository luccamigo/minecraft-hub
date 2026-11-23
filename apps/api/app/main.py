import re
from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.config import Settings, load_settings
from app.crafty_client import CraftyClient, CraftyError
from app.sessions import SessionRecord, SessionStore

SESSION_COOKIE = "mchub_session"
SERVER_ID_RE = re.compile(r"^[a-zA-Z0-9-]{1,64}$")
ALLOWED_ACTIONS = frozenset({"start_server", "stop_server", "restart_server"})


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


def create_app(
    settings: Settings | None = None,
    crafty_client: CraftyClient | None = None,
    session_store: SessionStore | None = None,
) -> FastAPI:
    cfg = settings or load_settings()
    crafty = crafty_client or CraftyClient(cfg.crafty_base_url, verify_tls=cfg.crafty_verify_tls)
    sessions = session_store or SessionStore(ttl_seconds=cfg.session_ttl_seconds)

    app = FastAPI(title="Minecraft Hub BFF", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    def require_session(mchub_session: str | None = Cookie(default=None, alias=SESSION_COOKIE)) -> SessionRecord:
        record = sessions.get(mchub_session)
        if not record:
            raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
        return record

    def validate_server_id(server_id: str) -> str:
        if not SERVER_ID_RE.match(server_id):
            raise HTTPException(status_code=400, detail="Identificador de servidor inválido.")
        return server_id

    @app.get("/api/health")
    async def health() -> dict:
        crafty_health = await crafty.check_health()
        return {"status": "ok", "crafty": crafty_health}

    @app.post("/api/auth/login")
    async def login(payload: LoginRequest, response: Response) -> dict:
        try:
            token = await crafty.login(payload.username, payload.password)
        except CraftyError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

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

    @app.post("/api/auth/logout")
    async def logout(
        response: Response,
        mchub_session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict:
        sessions.delete(mchub_session)
        response.delete_cookie(key=SESSION_COOKIE)
        return {"status": "ok"}

    @app.get("/api/auth/me")
    async def me(session: SessionRecord = Depends(require_session)) -> dict:
        try:
            profile = await crafty.get_me(session.crafty_token)
        except CraftyError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return {"status": "ok", "user": profile}

    @app.get("/api/servers")
    async def list_servers(session: SessionRecord = Depends(require_session)) -> dict:
        try:
            servers = await crafty.list_servers(session.crafty_token)
        except CraftyError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return {"status": "ok", "servers": servers}

    @app.get("/api/servers/{server_id}")
    async def get_server(server_id: str, session: SessionRecord = Depends(require_session)) -> dict:
        sid = validate_server_id(server_id)
        try:
            detail = await crafty.get_server(session.crafty_token, sid)
        except CraftyError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return {"status": "ok", **detail}

    @app.post("/api/servers/{server_id}/action/{action}")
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
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return {"status": "ok", "server_id": sid, "action": action}

    return app


app = create_app()
