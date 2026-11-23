import uuid
from urllib.parse import urlparse
from fastapi import Cookie, Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.config import Settings, load_settings
from app.crafty_client import CraftyClient, CraftyError
from app.sessions import LoginRateLimiter, SessionRecord, SessionStore

SESSION_COOKIE = "mchub_session"
CSRF_HEADER_NAME = "X-Requested-With"
CSRF_HEADER_VALUE = "MinecraftHub"
ALLOWED_ACTIONS = frozenset({"start_server", "stop_server", "restart_server"})


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


def create_app(
    settings: Settings | None = None,
    crafty_client: CraftyClient | None = None,
    session_store: SessionStore | None = None,
    login_limiter: LoginRateLimiter | None = None,
) -> FastAPI:
    cfg = settings or load_settings()
    crafty = crafty_client or CraftyClient(cfg.crafty_base_url, verify_tls=cfg.crafty_verify_tls)
    sessions = session_store or SessionStore(ttl_seconds=cfg.session_ttl_seconds)
    limiter = login_limiter or LoginRateLimiter(max_attempts=5, window_seconds=60)
    allowed_origins = set(cfg.cors_origins)

    app = FastAPI(title="Minecraft Hub BFF", version="0.1.0")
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

    return app


app = create_app()