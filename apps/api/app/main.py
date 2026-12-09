import asyncio
import re
import json
import ssl
import tempfile
import uuid
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Callable, Literal
from urllib.parse import quote, urlparse

import websockets
from fastapi import Cookie, Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import Settings, load_settings
from app.crafty_client import (
    CraftyClient,
    CraftyError,
    excluded_to_absolute,
    normalize_backup_config,
    normalize_relative_path,
    normalize_stats,
    sanitize_log_line,
    validate_backup_filename,
    validate_entry_name,
    CRAFTY_PERMISSIONS_ORDER,
    SERVER_PERMISSIONS_ORDER,
    WEBHOOK_PROVIDERS,
    WEBHOOK_TRIGGERS,
    validate_import_jarfile,
    validate_import_zip_file,
    validate_import_zip_name,
    validate_webhook_url,
)
from app.hub_store import HubStore
from app.modrinth_client import ModrinthClient
from app.mods_routes import build_mods_router
from app.sessions import LoginRateLimiter, SessionRecord, SessionStore

SESSION_COOKIE = "mchub_session"
CSRF_HEADER_NAME = "X-Requested-With"
CSRF_HEADER_VALUE = "MinecraftHub"
_U = r"[0-9a-fA-F-]{36}"
# Allowlist das contas restritas (HUB_RESTRICTED_USERS): leitura, console, energia e executar backup.
# Nada de apagar/restaurar backup, arquivos, usuarios, config, clonar/criar/apagar servidor.
RESTRICTED_ALLOWED = (
    ("GET", re.compile(r"/api/auth/me")),
    ("GET", re.compile(r"/api/servers")),
    ("GET", re.compile(rf"/api/servers/{_U}")),
    ("GET", re.compile(rf"/api/servers/{_U}/(stats|logs|backups)")),
    ("POST", re.compile(rf"/api/servers/{_U}/stdin")),
    ("POST", re.compile(rf"/api/servers/{_U}/action/(start|stop|restart)_server")),
    ("POST", re.compile(rf"/api/servers/{_U}/backups/{_U}/run")),
)


def restricted_allows(method: str, path: str) -> bool:
    return any(method == m and rx.fullmatch(path) for m, rx in RESTRICTED_ALLOWED)


ALLOWED_ACTIONS = frozenset({"start_server", "stop_server", "restart_server"})
_JAR_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,120}\.jar")
MAX_TEXT_FILE_BYTES = 2 * 1024 * 1024  # 2 MiB
MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MiB
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024  # 50 MiB
MAX_IMPORT_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MiB
_SERVER_NAME_FORBIDDEN = frozenset({'/', '\\', '#'})
_SAFE_TOKEN_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,63}')

WsConnector = Callable[[str, dict[str, str], ssl.SSLContext | None], Any]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


class StdinRequest(BaseModel):
    command: str = Field(min_length=1, max_length=2048)


class FileSaveRequest(BaseModel):
    path: str = Field(min_length=1, max_length=1024)
    content: str
    modified_epoch: float | None = None
    overwrite: bool = True


class FileCreateRequest(BaseModel):
    parent: str = Field(default="", max_length=1024)
    name: str = Field(min_length=1, max_length=255)
    is_dir: bool = False


class FileRenameRequest(BaseModel):
    path: str = Field(min_length=1, max_length=1024)
    new_name: str = Field(min_length=1, max_length=255)


class ServerConfigUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    server_name: str | None = Field(default=None, min_length=2, max_length=128)
    executable: str | None = Field(default=None, min_length=1, max_length=128)
    stop_command: str | None = Field(default=None, min_length=1, max_length=256)
    auto_start: bool | None = None
    auto_start_delay: int | None = Field(default=None, ge=0, le=3600)
    crash_detection: bool | None = None
    shutdown_timeout: int | None = Field(default=None, ge=1, le=600)
    server_port: int | None = Field(default=None, ge=1, le=65535)
    count_players: bool | None = None
    show_status: bool | None = None

    @field_validator("executable")
    @classmethod
    def _executable_is_plain_jar(cls, value: str | None) -> str | None:
        if value is not None and (".." in value or not _JAR_NAME_RE.fullmatch(value)):
            raise ValueError("executable deve ser um nome de arquivo .jar simples.")
        return value


def _no_control_chars(value: str) -> str:
    if any(ord(ch) < 32 or ord(ch) == 0x7F or ch in ("\u2028", "\u2029") for ch in value):
        raise ValueError("Texto contém caracteres de controle não permitidos.")
    return value


def _validate_server_name(value: str) -> str:
    value = _no_control_chars(value).strip()
    if len(value) < 2 or any(ch in _SERVER_NAME_FORBIDDEN for ch in value):
        raise ValueError("Nome do servidor deve ter ao menos 2 caracteres e não pode conter '/', '\\' ou '#'.")
    return value


_TIME_HHMM_RE = re.compile(r"^(?:[01]?[0-9]|2[0-3]):[0-5][0-9]$")
_COLOR_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_USERNAME_RE = re.compile(r"^[a-z0-9_]{3,20}$")
_ROLE_NAME_RE = re.compile(r"^[^,\[\]]{1,64}$")
_PERM_MASK_RE = re.compile(r"^[01]{8}$")


class TaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=64)
    action: Literal["start_server", "stop_server", "restart_server", "backup_server", "command"]
    interval_type: Literal["minutes", "hours", "days", "reaction", ""]
    interval: int = Field(default=1, ge=0, le=100000)
    start_time: str = Field(default="00:00", max_length=5)
    cron_string: str = Field(default="", max_length=64)
    command: str | None = Field(default=None, max_length=1024)
    action_id: str | None = Field(default=None, max_length=64)
    parent: int | None = Field(default=None, ge=1)
    delay: int = Field(default=0, ge=0, le=86400)
    enabled: bool = True
    one_time: bool = False

    @field_validator("name", "cron_string")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        return _no_control_chars(value).strip()

    @field_validator("command")
    @classmethod
    def _clean_cmd(cls, value: str | None) -> str | None:
        return None if value is None else _no_control_chars(value).strip()

    @field_validator("start_time")
    @classmethod
    def _time_ok(cls, value: str) -> str:
        if not _TIME_HHMM_RE.fullmatch(value):
            raise ValueError("start_time deve estar no formato HH:MM.")
        return value


class TaskUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=64)
    action: Literal["start_server", "stop_server", "restart_server", "backup_server", "command"] | None = None
    interval_type: Literal["minutes", "hours", "days", "reaction", ""] | None = None
    interval: int | None = Field(default=None, ge=0, le=100000)
    start_time: str | None = Field(default=None, max_length=5)
    cron_string: str | None = Field(default=None, max_length=64)
    command: str | None = Field(default=None, max_length=1024)
    action_id: str | None = Field(default=None, max_length=64)
    parent: int | None = Field(default=None, ge=1)
    delay: int | None = Field(default=None, ge=0, le=86400)
    enabled: bool | None = None
    one_time: bool | None = None

    @field_validator("name", "cron_string", "command")
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return None if value is None else _no_control_chars(value).strip()

    @field_validator("start_time")
    @classmethod
    def _time_opt(cls, value: str | None) -> str | None:
        if value is not None and not _TIME_HHMM_RE.fullmatch(value):
            raise ValueError("start_time deve estar no formato HH:MM.")
        return value


class WebhookCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    webhook_type: Literal["Discord", "Mattermost", "Slack", "Teams"]
    name: str = Field(min_length=1, max_length=64)
    url: str = Field(min_length=8, max_length=2048)
    bot_name: str = Field(default="Minecraft Hub", min_length=1, max_length=64)
    trigger: list[Literal["start_server", "stop_server", "crash_detected", "backup_server", "jar_update", "send_command", "kill"]] = Field(min_length=1)
    body: str = Field(default="", max_length=2000)
    color: str = Field(default="#005cd1", max_length=7)
    enabled: bool = True

    @field_validator("name", "bot_name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        val = _no_control_chars(value).strip()
        if not val:
            raise ValueError("Campo obrigatório.")
        return val

    @field_validator("color")
    @classmethod
    def _color_ok(cls, value: str) -> str:
        if not _COLOR_HEX_RE.fullmatch(value):
            raise ValueError("Cor deve estar no formato hexadecimal #RRGGBB.")
        return value


class WebhookUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    webhook_type: Literal["Discord", "Mattermost", "Slack", "Teams"] | None = None
    name: str | None = Field(default=None, min_length=1, max_length=64)
    url: str | None = Field(default=None, max_length=2048)
    bot_name: str | None = Field(default=None, min_length=1, max_length=64)
    trigger: list[Literal["start_server", "stop_server", "crash_detected", "backup_server", "jar_update", "send_command", "kill"]] | None = Field(default=None, min_length=1)
    body: str | None = Field(default=None, max_length=2000)
    color: str | None = Field(default=None, max_length=7)
    enabled: bool | None = None

    @field_validator("name", "bot_name")
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        if value is None:
            return None
        val = _no_control_chars(value).strip()
        if not val:
            raise ValueError("Campo não pode ser composto apenas de espaços.")
        return val

    @field_validator("color")
    @classmethod
    def _color_opt(cls, value: str | None) -> str | None:
        if value is not None and not _COLOR_HEX_RE.fullmatch(value):
            raise ValueError("Cor deve estar no formato hexadecimal #RRGGBB.")
        return value


class UserCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=2, max_length=20)
    password: str = Field(min_length=8, max_length=128)
    email: str | None = Field(default=None, max_length=128)
    enabled: bool = True
    superuser: bool = False
    lang: str = Field(default="en_EN", min_length=2, max_length=10)
    roles: list[int] = Field(default_factory=list, max_length=50)
    permissions: list[Literal["SERVER_CREATION", "USER_CONFIG", "ROLES_CONFIG"]] = Field(default_factory=list)

    @field_validator("username")
    @classmethod
    def _user_ok(cls, value: str) -> str:
        value = value.strip()
        if not _USERNAME_RE.fullmatch(value):
            raise ValueError("username deve ter 3 a 20 caracteres: apenas letras minúsculas, números e '_'.")
        return value


class UserUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str | None = Field(default=None, min_length=2, max_length=20)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    email: str | None = Field(default=None, max_length=128)
    enabled: bool | None = None
    superuser: bool | None = None
    lang: str | None = Field(default=None, min_length=2, max_length=10)
    roles: list[int] | None = Field(default=None, max_length=50)
    permissions: list[Literal["SERVER_CREATION", "USER_CONFIG", "ROLES_CONFIG"]] | None = None

    @field_validator("password", mode="before")
    @classmethod
    def _empty_password_to_none(cls, value: Any) -> Any:
        if isinstance(value, str) and value == "":
            return None
        return value

    @field_validator("username")
    @classmethod
    def _user_opt(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not _USERNAME_RE.fullmatch(value):
            raise ValueError("username deve ter 3 a 20 caracteres: apenas letras minúsculas, números e '_'.")
        return value


class UserDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool = False
    confirm_username: str = Field(min_length=1, max_length=64)


class RoleServerGrant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    server_id: str = Field(min_length=36, max_length=36)
    permissions: str = Field(min_length=8, max_length=8)

    @field_validator("server_id")
    @classmethod
    def _sid_ok(cls, value: str) -> str:
        parsed = uuid.UUID(value)
        if str(parsed) != value.lower():
            raise ValueError("server_id deve ser UUID canônico.")
        return value.lower()

    @field_validator("permissions")
    @classmethod
    def _mask_ok(cls, value: str) -> str:
        if not _PERM_MASK_RE.fullmatch(value):
            raise ValueError("permissions deve ter 8 bits ('0' ou '1').")
        return value


class RoleCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=64)
    servers: list[RoleServerGrant] = Field(default_factory=list, max_length=200)
    mfa_required: bool = False

    @field_validator("name")
    @classmethod
    def _rname_ok(cls, value: str) -> str:
        val = _no_control_chars(value).strip()
        if not _ROLE_NAME_RE.fullmatch(val):
            raise ValueError("Nome do papel inválido.")
        return val


class RoleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=64)
    servers: list[RoleServerGrant] | None = Field(default=None, max_length=200)
    mfa_required: bool | None = None

    @field_validator("name")
    @classmethod
    def _rname_opt(cls, value: str | None) -> str | None:
        if value is None:
            return None
        val = _no_control_chars(value).strip()
        if not _ROLE_NAME_RE.fullmatch(val):
            raise ValueError("Nome do papel inválido.")
        return val


class ServerCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=64)
    server_type: Literal["minecraft_java", "minecraft_bedrock"] = "minecraft_java"
    category: str = Field(default="mc_java_servers", min_length=1, max_length=64)
    jar_type: str | None = Field(default=None, min_length=1, max_length=64)
    version: str | None = Field(default=None, min_length=1, max_length=64)
    mem_min_gb: float = Field(default=1.0, gt=0, le=64)
    mem_max_gb: float = Field(default=2.0, gt=0, le=64)
    port: int = Field(default=25565, ge=1, le=65535)
    agree_to_eula: bool = False
    stop_command: str = Field(default="", max_length=64)
    auto_start: bool = False
    auto_start_delay: int = Field(default=10, ge=0, le=3600)
    crash_detection: bool = False

    @field_validator("name")
    @classmethod
    def _name_ok(cls, value: str) -> str:
        return _validate_server_name(value)

    @field_validator("category", "jar_type", "version")
    @classmethod
    def _token_ok(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = _no_control_chars(value).strip()
        if ".." in value or not _SAFE_TOKEN_RE.fullmatch(value):
            raise ValueError("Valor contém caracteres não permitidos.")
        return value

    @field_validator("stop_command")
    @classmethod
    def _stop_ok(cls, value: str) -> str:
        return _no_control_chars(value).strip()


class ServerImportInspectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    archive_name: str = Field(min_length=1, max_length=128)
    internal_path: str = Field(default="", max_length=512)


class ServerImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=64)
    archive_name: str = Field(min_length=1, max_length=128)
    archive_internal_path: str = Field(default="", max_length=512)
    jarfile: str = Field(min_length=1, max_length=255)
    mem_min_gb: float = Field(default=1.0, gt=0, le=64)
    mem_max_gb: float = Field(default=2.0, gt=0, le=64)
    port: int = Field(default=25565, ge=1, le=65535)
    agree_to_eula: bool = False
    stop_command: str = Field(default="", max_length=64)
    auto_start: bool = False
    auto_start_delay: int = Field(default=10, ge=0, le=3600)
    crash_detection: bool = False

    @field_validator("name")
    @classmethod
    def _name_ok(cls, value: str) -> str:
        return _validate_server_name(value)

    @field_validator("stop_command")
    @classmethod
    def _stop_ok(cls, value: str) -> str:
        return _no_control_chars(value).strip()


class ServerDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool = False
    confirm_server_name: str = Field(min_length=1, max_length=128)
    remove_files: bool = False


class BackupCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    backup_name: str = Field(min_length=3, max_length=64)
    backup_type: Literal["zip_vault", "snapshot"] = "zip_vault"
    max_backups: int = Field(default=0, ge=0, le=1000)
    compress: bool = False
    shutdown: bool = False
    before: str = Field(default="", max_length=256)
    after: str = Field(default="", max_length=256)
    excluded_dirs: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("backup_name")
    @classmethod
    def _name_ok(cls, value: str) -> str:
        value = _no_control_chars(value).strip()
        if len(value) < 3:
            raise ValueError("backup_name precisa ter ao menos 3 caracteres.")
        return value

    @field_validator("before", "after")
    @classmethod
    def _cmd_ok(cls, value: str) -> str:
        return _no_control_chars(value).strip()


class BackupUpdateRequest(BaseModel):
    """backup_type e backup_location nao sao editaveis pelo BFF."""

    model_config = ConfigDict(extra="forbid")

    backup_name: str | None = Field(default=None, min_length=3, max_length=64)
    max_backups: int | None = Field(default=None, ge=0, le=1000)
    compress: bool | None = None
    shutdown: bool | None = None
    before: str | None = Field(default=None, max_length=256)
    after: str | None = Field(default=None, max_length=256)
    excluded_dirs: list[str] | None = Field(default=None, max_length=100)

    @field_validator("backup_name")
    @classmethod
    def _name_ok(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = _no_control_chars(value).strip()
        if len(value) < 3:
            raise ValueError("backup_name precisa ter ao menos 3 caracteres.")
        return value

    @field_validator("before", "after")
    @classmethod
    def _cmd_ok(cls, value: str | None) -> str | None:
        return None if value is None else _no_control_chars(value).strip()


class BackupRestoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255)
    in_place: bool = False
    confirm: bool = False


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
            line = sanitize_log_line(data.get("line", ""))
        else:
            line = sanitize_log_line(data)
        return {"type": "log", "server_id": server_id, "line": line}

    if event_name == "update_server_details":
        stats = normalize_stats(data if isinstance(data, dict) else {}, server_id=server_id)
        return {"type": "stats", "server_id": server_id, "stats": stats}

    if event_name in ("update_button_status", "send_start_reload"):
        return {"type": "event", "server_id": server_id, "event": event_name, "data": data}

    return None


def _raise_file_error(exc: CraftyError, default_msg: str) -> None:
    if exc.status_code == 403:
        msg = exc.detail if exc.code == "PATH_TRAVERSAL" else "Sem permissão para gerenciar arquivos deste servidor."
    elif exc.status_code == 400 and exc.code in ("INVALID_PATH", "INVALID_NAME", "NOT_A_FILE"):
        msg = exc.detail
    elif exc.status_code == 409 and exc.code == "FILE_EXISTS":
        msg = "Já existe um item com esse nome."
    elif exc.status_code == 409:
        msg = "O arquivo foi modificado por outro processo. Recarregue antes de salvar."
    elif exc.status_code == 404:
        msg = "Arquivo ou diretório não encontrado."
    elif exc.status_code == 413:
        msg = exc.detail
    else:
        msg = default_msg
    raise HTTPException(status_code=exc.status_code, detail=msg) from exc


_BACKUP_OWN_CODES = frozenset(
    {
        "INVALID_NAME",
        "INVALID_PATH",
        "DOWNLOAD_NOT_SUPPORTED",
        "DEFAULT_BACKUP",
        "NO_BACKUP_LOCATION",
        "BACKUP_LIST_UNAVAILABLE",
        "BACKUP_NOT_CREATED",
        "BACKUP_NOT_DELETED",
        "BACKUP_FILE_NOT_DELETED",
        "INVALID_CRAFTY_RESPONSE",
    }
)


def _raise_admin_error(exc: CraftyError, default_msg: str) -> None:
    status, code = exc.status_code, exc.code
    if status == 401:
        msg = "Sessão inválida ou expirada."
    elif status == 403:
        msg = "Sem permissão para acessar ou alterar este recurso administrativo."
    elif status == 404:
        msg = "Recurso não encontrado."
    elif status == 409:
        msg = "Conflito: já existe um registro com esses dados."
    elif status == 400 and code in ("INVALID_URL", "SSRF_BLOCKED"):
        msg = exc.detail
    elif status == 413:
        msg = "Resposta excedeu o limite máximo permitido."
    elif status == 503 and code == "CRAFTY_UNREACHABLE":
        msg = "Não foi possível conectar ao Crafty."
    elif status >= 500:
        status, msg = 502, default_msg
    elif status == 400 and exc.detail:
        msg = f"{default_msg} Crafty: {exc.detail}"
    else:
        msg = default_msg
    raise HTTPException(status_code=status, detail=msg) from exc


def _raise_server_lifecycle_error(exc: CraftyError, default_msg: str) -> None:
    status, code = exc.status_code, exc.code
    if status == 401:
        msg = "Sessão inválida ou expirada."
    elif status == 403:
        msg = exc.detail if code == "PATH_TRAVERSAL" else "Sem permissão para gerenciar o ciclo de vida de servidores."
    elif status == 404:
        msg = "Servidor ou arquivo de importação não encontrado."
    elif status == 409 and code == "Server Running!":
        msg = "Pare o servidor antes de clonar."
    elif status == 409 and code == "SERVER_LIMIT_REACHED":
        msg = "Limite de servidores atingido para sua conta."
    elif status == 409:
        msg = "Conflito ao executar operação no servidor."
    elif status in (400, 413) and code in ("INVALID_NAME", "INVALID_PATH", "INVALID_ZIP", "ZIP_BOMB"):
        msg = exc.detail
    elif status == 503 and code == "CRAFTY_UNREACHABLE":
        msg = "Não foi possível conectar ao Crafty."
    elif status >= 500:
        status, msg = 502, default_msg
    else:
        msg = default_msg
    raise HTTPException(status_code=status, detail=msg) from exc


def _raise_backup_error(exc: CraftyError, default_msg: str) -> None:
    status, code = exc.status_code, exc.code
    if status == 401:
        msg = "Sessão inválida ou expirada."
    elif status == 403:
        msg = exc.detail if code == "PATH_TRAVERSAL" else "Sem permissão para gerenciar backups deste servidor."
    elif status == 404:
        msg = exc.detail if code in ("BACKUP_NOT_FOUND", "BACKUP_FILE_NOT_FOUND") else "Backup ou arquivo de backup não encontrado."
    elif status == 503:
        msg = "Não foi possível conectar ao Crafty."
    elif code in _BACKUP_OWN_CODES:
        msg = exc.detail
    elif status >= 500:
        status, msg = 502, default_msg
    else:
        msg = default_msg
    raise HTTPException(status_code=status, detail=msg) from exc


def _clean_excluded(items: list[str]) -> list[str]:
    cleaned: list[str] = []
    for raw in items:
        if len(raw) > 256:
            raise CraftyError(400, "INVALID_PATH", "Cada caminho excluído deve ter no máximo 256 caracteres.")
        if "," in raw:
            raise CraftyError(400, "INVALID_PATH", "Caminhos excluídos não podem conter vírgula.")
        rel = normalize_relative_path(raw, allow_empty=False)
        if rel not in cleaned:
            cleaned.append(rel)
    return cleaned


def create_app(
    settings: Settings | None = None,
    crafty_client: CraftyClient | None = None,
    session_store: SessionStore | None = None,
    login_limiter: LoginRateLimiter | None = None,
    ws_connector: WsConnector | None = None,
    ws_session_check_interval: float = 5.0,
    hub_store: HubStore | None = None,
    modrinth_client: ModrinthClient | None = None,
) -> FastAPI:
    cfg = settings or load_settings()
    crafty = crafty_client or CraftyClient(cfg.crafty_base_url, verify_tls=cfg.crafty_verify_tls)
    sessions = session_store or SessionStore(ttl_seconds=cfg.session_ttl_seconds)
    limiter = login_limiter or LoginRateLimiter(max_attempts=5, window_seconds=60)
    connector = ws_connector or _default_ws_connector
    store = hub_store or HubStore(cfg.hub_db_path)
    modrinth = modrinth_client or ModrinthClient()
    allowed_origins = set(cfg.cors_origins)
    active_ws_by_session: dict[str, set[WebSocket]] = {}

    app = FastAPI(title="Minecraft Hub BFF", version="0.3.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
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

    def require_session(request: Request, mchub_session: str | None = Cookie(default=None, alias=SESSION_COOKIE)) -> SessionRecord:
        record = sessions.get(mchub_session)
        if not record:
            raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
        if record.username.strip().lower() in cfg.restricted_users and not restricted_allows(request.method, request.url.path):
            raise HTTPException(status_code=403, detail="Esta conta só pode usar as operações liberadas para integrações.")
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

    @app.get("/api/servers/catalog")
    async def get_server_catalog(session: SessionRecord = Depends(require_session)) -> dict:
        try:
            categories = await crafty.get_jar_catalog(session.crafty_token)
        except CraftyError as exc:
            _raise_server_lifecycle_error(exc, "Não foi possível carregar o catálogo de tipos e versões do Crafty.")
        return {"categories": categories}

    @app.post("/api/servers", status_code=201, dependencies=[Depends(verify_csrf)])
    async def create_server(
        payload: ServerCreateRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        if payload.server_type == "minecraft_java":
            if not payload.jar_type or not payload.version:
                raise HTTPException(
                    status_code=422,
                    detail="Para minecraft_java informe jar_type e version.",
                )
            if payload.mem_max_gb < payload.mem_min_gb:
                raise HTTPException(
                    status_code=422,
                    detail="mem_max_gb deve ser maior ou igual a mem_min_gb.",
                )
            crafty_payload: dict[str, Any] = {
                "name": payload.name,
                "monitoring_type": "minecraft_java",
                "minecraft_java_monitoring_data": {"host": "127.0.0.1", "port": payload.port},
                "create_type": "minecraft_java",
                "minecraft_java_create_data": {
                    "create_type": "download_jar",
                    "download_jar_create_data": {
                        "category": payload.category,
                        "type": payload.jar_type,
                        "version": payload.version,
                        "mem_min": payload.mem_min_gb,
                        "mem_max": payload.mem_max_gb,
                        "server_properties_port": payload.port,
                        "agree_to_eula": payload.agree_to_eula,
                    },
                },
                "stop_command": payload.stop_command,
                "autostart": payload.auto_start,
                "autostart_delay": payload.auto_start_delay,
                "crashdetection": payload.crash_detection,
            }
        else:
            if not payload.agree_to_eula:
                raise HTTPException(
                    status_code=400,
                    detail="Para criar servidor minecraft_bedrock é obrigatório aceitar a EULA (agree_to_eula=true).",
                )
            crafty_payload = {
                "name": payload.name,
                "monitoring_type": "minecraft_bedrock",
                "minecraft_bedrock_monitoring_data": {"host": "127.0.0.1", "port": payload.port},
                "create_type": "minecraft_bedrock",
                "minecraft_bedrock_create_data": {
                    "create_type": "download_exe",
                    "download_exe_create_data": {"agree_to_eula": True},
                },
                "stop_command": payload.stop_command,
                "autostart": payload.auto_start,
                "autostart_delay": payload.auto_start_delay,
                "crashdetection": payload.crash_detection,
            }
        try:
            new_server_id = await crafty.create_server(session.crafty_token, crafty_payload)
        except CraftyError as exc:
            _raise_server_lifecycle_error(exc, "Não foi possível criar o servidor no Crafty.")
        return {
            "status": "ok",
            "server_id": new_server_id,
            "name": payload.name,
            "server_type": payload.server_type,
        }

    @app.post("/api/servers/import/upload", dependencies=[Depends(verify_csrf)])
    async def upload_server_import_zip(
        request: Request,
        filename: str = Query(..., min_length=1, max_length=128),
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        try:
            clean_name = validate_import_zip_name(filename)
        except CraftyError as exc:
            _raise_server_lifecycle_error(exc, "Nome de arquivo .zip inválido.")

        content_length_hdr = request.headers.get("content-length")
        if content_length_hdr and content_length_hdr.isdigit() and int(content_length_hdr) > MAX_IMPORT_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Arquivo .zip excede o limite máximo permitido para importação (100 MB).")

        with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as spool:
            received = 0
            async for chunk in request.stream():
                received += len(chunk)
                if received > MAX_IMPORT_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="Arquivo .zip excede o limite máximo permitido para importação (100 MB).",
                    )
                spool.write(chunk)
            if received == 0:
                raise HTTPException(status_code=400, detail="Arquivo .zip vazio.")

            try:
                validate_import_zip_file(spool, received)

                async def _spool_chunks() -> AsyncIterator[bytes]:
                    spool.seek(0)
                    while True:
                        part = spool.read(64 * 1024)
                        if not part:
                            break
                        yield part

                await crafty.upload_import_archive(session.crafty_token, clean_name, _spool_chunks(), size=received)
            except CraftyError as exc:
                _raise_server_lifecycle_error(exc, "Não foi possível enviar o arquivo .zip para importação.")
        return {"status": "ok", "archive_name": clean_name, "size": received}

    @app.post("/api/servers/import/inspect", dependencies=[Depends(verify_csrf)])
    async def inspect_server_import_zip(
        payload: ServerImportInspectRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        try:
            archive_name = validate_import_zip_name(payload.archive_name)
            rel_internal = normalize_relative_path(payload.internal_path, allow_empty=True)
            entries = await crafty.inspect_import_archive(session.crafty_token, archive_name, rel_internal)
        except CraftyError as exc:
            _raise_server_lifecycle_error(exc, "Não foi possível inspecionar o arquivo .zip de importação.")
        return {"archive_name": archive_name, "internal_path": rel_internal, "entries": entries}

    @app.post("/api/servers/import", status_code=201, dependencies=[Depends(verify_csrf)])
    async def import_server(
        payload: ServerImportRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        if payload.mem_max_gb < payload.mem_min_gb:
            raise HTTPException(
                status_code=422,
                detail="mem_max_gb deve ser maior ou igual a mem_min_gb.",
            )
        try:
            archive_name = validate_import_zip_name(payload.archive_name)
            internal_path = normalize_relative_path(payload.archive_internal_path, allow_empty=True)
            jarfile = validate_import_jarfile(payload.jarfile)
            crafty_payload = {
                "name": payload.name,
                "monitoring_type": "minecraft_java",
                "minecraft_java_monitoring_data": {"host": "127.0.0.1", "port": payload.port},
                "create_type": "minecraft_java",
                "minecraft_java_create_data": {
                    "create_type": "import_server",
                    "import_server_create_data": {
                        "archive_name": archive_name,
                        "archive_internal_path": internal_path,
                        "jarfile": jarfile,
                        "mem_min": payload.mem_min_gb,
                        "mem_max": payload.mem_max_gb,
                        "server_properties_port": payload.port,
                        "agree_to_eula": payload.agree_to_eula,
                    },
                },
                "stop_command": payload.stop_command,
                "autostart": payload.auto_start,
                "autostart_delay": payload.auto_start_delay,
                "crashdetection": payload.crash_detection,
            }
            new_server_id = await crafty.create_server(session.crafty_token, crafty_payload)
        except CraftyError as exc:
            _raise_server_lifecycle_error(exc, "Não foi possível importar o servidor no Crafty.")
        return {
            "status": "ok",
            "server_id": new_server_id,
            "name": payload.name,
            "archive_name": archive_name,
        }

    @app.post("/api/servers/{server_id}/clone", status_code=201, dependencies=[Depends(verify_csrf)])
    async def clone_server(
        server_id: str,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        try:
            new_server_id = await crafty.clone_server(session.crafty_token, sid)
        except CraftyError as exc:
            _raise_server_lifecycle_error(exc, "Não foi possível clonar o servidor.")
        return {"status": "ok", "source_server_id": sid, "new_server_id": new_server_id}

    @app.delete("/api/servers/{server_id}", dependencies=[Depends(verify_csrf)])
    async def delete_server(
        server_id: str,
        payload: ServerDeleteRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        if not payload.confirm:
            raise HTTPException(
                status_code=400,
                detail="Confirmação explícita obrigatória para remover o servidor (confirm=true).",
            )
        try:
            details = await crafty.get_server(session.crafty_token, sid)
        except CraftyError as exc:
            _raise_server_lifecycle_error(exc, "Não foi possível localizar o servidor para remoção.")
        real_name = str((details.get("server") or {}).get("server_name") or "")
        if not real_name or payload.confirm_server_name != real_name:
            raise HTTPException(
                status_code=400,
                detail="Confirmação de nome inválida: informe exatamente o nome atual do servidor.",
            )
        try:
            await crafty.delete_server(session.crafty_token, sid, remove_files=payload.remove_files)
            remaining = await crafty.list_servers(session.crafty_token)
            if any(str(s.get("server_id") or s.get("id") or "").lower() == sid for s in remaining):
                raise CraftyError(502, "SERVER_NOT_DELETED", "O Crafty respondeu sem remover o servidor.")
        except CraftyError as exc:
            _raise_server_lifecycle_error(exc, "Não foi possível remover o servidor no Crafty.")
        return {"status": "ok", "server_id": sid, "removed_files": payload.remove_files}

    @app.get("/api/servers/{server_id}")
    async def get_server(server_id: str, session: SessionRecord = Depends(require_session)) -> dict:
        sid = validate_server_id(server_id)
        try:
            detail = await crafty.get_server(session.crafty_token, sid)
        except CraftyError as exc:
            raise HTTPException(status_code=exc.status_code, detail="Não foi possível carregar o servidor.") from exc
        return {"status": "ok", **detail}

    @app.patch("/api/servers/{server_id}/config", dependencies=[Depends(verify_csrf)])
    async def update_server_config(
        server_id: str,
        payload: ServerConfigUpdate,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        updates = payload.model_dump(exclude_none=True)
        if not updates:
            raise HTTPException(status_code=400, detail="Nenhum campo de configuração informado.")
        try:
            await crafty.update_server_config(session.crafty_token, sid, updates)
        except CraftyError as exc:
            msg = "Sem permissão para alterar configurações deste servidor." if exc.status_code == 403 else "Não foi possível atualizar as configurações do servidor."
            raise HTTPException(status_code=exc.status_code, detail=msg) from exc
        return {"status": "ok", "server_id": sid, "updated": sorted(updates.keys())}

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

    @app.get("/api/servers/{server_id}/files")
    async def list_server_files(
        server_id: str,
        path: str = Query(default="", max_length=1024),
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        try:
            rel_path = normalize_relative_path(path, allow_empty=True)
            entries = await crafty.list_files(session.crafty_token, sid, rel_path)
        except CraftyError as exc:
            _raise_file_error(exc, "Não foi possível listar os arquivos do servidor.")
        return {"status": "ok", "server_id": sid, "path": rel_path, "entries": entries}

    @app.get("/api/servers/{server_id}/files/content")
    async def read_server_file(
        server_id: str,
        path: str = Query(..., min_length=1, max_length=1024),
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        try:
            rel_path = normalize_relative_path(path, allow_empty=False)
            await crafty.ensure_exists(session.crafty_token, sid, rel_path)
            result = await crafty.read_file(session.crafty_token, sid, rel_path)
        except CraftyError as exc:
            _raise_file_error(exc, "Não foi possível ler o arquivo solicitado.")
        if len(result["content"].encode("utf-8")) > MAX_TEXT_FILE_BYTES:
            raise HTTPException(status_code=413, detail="Arquivo excede o limite máximo permitido para visualização (2 MB).")
        return {
            "status": "ok",
            "server_id": sid,
            "path": rel_path,
            "content": result["content"],
            "attributes": result["attributes"],
        }

    @app.put("/api/servers/{server_id}/files/content", dependencies=[Depends(verify_csrf)])
    async def save_server_file(
        server_id: str,
        payload: FileSaveRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        if len(payload.content.encode("utf-8")) > MAX_TEXT_FILE_BYTES:
            raise HTTPException(status_code=413, detail="Arquivo excede o limite máximo permitido para edição (2 MB).")
        try:
            rel_path = normalize_relative_path(payload.path, allow_empty=False)
            attrs = await crafty.save_file(
                session.crafty_token,
                sid,
                rel_path,
                payload.content,
                modified_epoch=payload.modified_epoch,
                overwrite=payload.overwrite,
            )
        except CraftyError as exc:
            _raise_file_error(exc, "Não foi possível salvar o arquivo.")
        return {"status": "ok", "server_id": sid, "path": rel_path, "attributes": attrs}

    @app.post("/api/servers/{server_id}/files/create", dependencies=[Depends(verify_csrf)])
    async def create_server_file(
        server_id: str,
        payload: FileCreateRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        try:
            rel_parent = normalize_relative_path(payload.parent, allow_empty=True)
            clean_name = validate_entry_name(payload.name)
            await crafty.ensure_exists(session.crafty_token, sid, rel_parent, must_be_dir=True)
            await crafty.create_file_entry(session.crafty_token, sid, rel_parent, clean_name, is_dir=payload.is_dir)
        except CraftyError as exc:
            _raise_file_error(exc, "Não foi possível criar o arquivo ou diretório.")
        created_path = f"{rel_parent}/{clean_name}" if rel_parent else clean_name
        return {"status": "ok", "server_id": sid, "path": created_path, "is_dir": payload.is_dir}

    @app.patch("/api/servers/{server_id}/files/rename", dependencies=[Depends(verify_csrf)])
    async def rename_server_file(
        server_id: str,
        payload: FileRenameRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        try:
            rel_path = normalize_relative_path(payload.path, allow_empty=False)
            clean_new = validate_entry_name(payload.new_name)
            await crafty.ensure_exists(session.crafty_token, sid, rel_path)
            await crafty.rename_file_entry(session.crafty_token, sid, rel_path, clean_new)
        except CraftyError as exc:
            _raise_file_error(exc, "Não foi possível renomear o arquivo ou diretório.")
        parent = rel_path.rsplit("/", 1)[0] if "/" in rel_path else ""
        new_path = f"{parent}/{clean_new}" if parent else clean_new
        return {"status": "ok", "server_id": sid, "path": rel_path, "new_path": new_path}

    @app.delete("/api/servers/{server_id}/files", dependencies=[Depends(verify_csrf)])
    async def delete_server_file(
        server_id: str,
        path: str = Query(..., min_length=1, max_length=1024),
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        try:
            rel_path = normalize_relative_path(path, allow_empty=False)
            await crafty.ensure_exists(session.crafty_token, sid, rel_path)
            await crafty.delete_file_entry(session.crafty_token, sid, rel_path)
        except CraftyError as exc:
            _raise_file_error(exc, "Não foi possível excluir o arquivo ou diretório.")
        return {"status": "ok", "server_id": sid, "path": rel_path}

    @app.get("/api/servers/{server_id}/files/download")
    async def download_server_file(
        server_id: str,
        path: str = Query(..., min_length=1, max_length=1024),
        session: SessionRecord = Depends(require_session),
    ) -> Response:
        sid = validate_server_id(server_id)
        try:
            rel_path = normalize_relative_path(path, allow_empty=False)
            data, _upstream_type = await crafty.download_file(
                session.crafty_token,
                sid,
                rel_path,
                max_bytes=MAX_DOWNLOAD_BYTES,
            )
        except CraftyError as exc:
            _raise_file_error(exc, "Não foi possível baixar o arquivo solicitado.")
        filename = rel_path.rsplit("/", 1)[-1]
        ascii_name = filename.encode("ascii", "replace").decode("ascii").replace('"', "_").replace("?", "_")
        return Response(
            content=data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    @app.post("/api/servers/{server_id}/files/upload", dependencies=[Depends(verify_csrf)])
    async def upload_server_file(
        server_id: str,
        request: Request,
        filename: str = Query(..., min_length=1, max_length=255),
        path: str = Query(default="", max_length=1024),
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        try:
            rel_dir = normalize_relative_path(path, allow_empty=True)
            clean_name = validate_entry_name(filename)
        except CraftyError as exc:
            _raise_file_error(exc, "Caminho ou nome de arquivo inválido.")

        content_length_hdr = request.headers.get("content-length")
        if content_length_hdr and content_length_hdr.isdigit() and int(content_length_hdr) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Arquivo excede o limite máximo permitido para upload (25 MB).")

        chunks: list[bytes] = []
        received = 0
        async for chunk in request.stream():
            received += len(chunk)
            if received > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="Arquivo excede o limite máximo permitido para upload (25 MB).")
            chunks.append(chunk)
        data = b"".join(chunks)

        try:
            await crafty.ensure_exists(session.crafty_token, sid, rel_dir, must_be_dir=True)
            await crafty.upload_file(session.crafty_token, sid, rel_dir, clean_name, data)
        except CraftyError as exc:
            _raise_file_error(exc, "Não foi possível enviar o arquivo.")
        uploaded_path = f"{rel_dir}/{clean_name}" if rel_dir else clean_name
        return {"status": "ok", "server_id": sid, "path": uploaded_path, "size": len(data)}

    # ------------------------------------------------------------ backups (CP-09)
    def validate_backup_id(backup_id: str) -> str:
        try:
            parsed = uuid.UUID(backup_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Identificador de backup inválido (esperado UUID).") from exc
        if str(parsed) != backup_id.lower():
            raise HTTPException(status_code=400, detail="Identificador de backup inválido (esperado UUID).")
        return backup_id.lower()

    async def find_backup(token: str, sid: str, bid: str) -> dict[str, Any]:
        for cfg in await crafty.list_backup_configs(token, sid):
            if str(cfg.get("backup_id", "")).lower() == bid:
                return cfg
        raise CraftyError(404, "BACKUP_NOT_FOUND", "Configuração de backup não encontrada.")

    async def find_backup_file(token: str, sid: str, bid: str, cfg: dict[str, Any], raw_name: str) -> str:
        btype = str(cfg.get("backup_type") or "zip_vault")
        name = validate_backup_filename(raw_name, btype)
        files = await crafty.list_backup_files(token, sid, bid, btype)
        if not any(f["name"] == name for f in files):
            raise CraftyError(404, "BACKUP_FILE_NOT_FOUND", "Arquivo de backup não encontrado.")
        return name

    @app.get("/api/servers/{server_id}/backups")
    async def list_backups(server_id: str, session: SessionRecord = Depends(require_session)) -> dict:
        sid = validate_server_id(server_id)
        try:
            root = await crafty.get_server_root(session.crafty_token, sid)
            configs = await crafty.list_backup_configs(session.crafty_token, sid)
        except CraftyError as exc:
            _raise_backup_error(exc, "Não foi possível listar as configurações de backup.")
        return {"server_id": sid, "backups": [normalize_backup_config(c, root) for c in configs]}

    @app.post("/api/servers/{server_id}/backups", status_code=201, dependencies=[Depends(verify_csrf)])
    async def create_backup(
        server_id: str,
        payload: BackupCreateRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        token = session.crafty_token
        try:
            excluded = _clean_excluded(payload.excluded_dirs)
            root = await crafty.get_server_root(token, sid)
            before = await crafty.list_backup_configs(token, sid)
            body: dict[str, Any] = {
                "backup_name": payload.backup_name,
                "backup_type": payload.backup_type,
                "max_backups": payload.max_backups,
                "compress": payload.compress,
                "shutdown": payload.shutdown,
                "before": payload.before,
                "after": payload.after,
                "excluded_dirs": [],
            }
            if excluded:
                if not root:
                    raise CraftyError(502, "INVALID_CRAFTY_RESPONSE", "O Crafty não informou a pasta do servidor.")
                body["excluded_dirs"] = excluded_to_absolute(excluded, root)
            me = await crafty.get_me(token)
            if me.get("superuser"):
                # Superusuario precisa informar o local; o BFF reaproveita o da configuracao padrao e nunca aceita um do cliente.
                location = next((c.get("backup_location") for c in before if c.get("default") and c.get("backup_location")), None) or next(
                    (c.get("backup_location") for c in before if c.get("backup_location")), None
                )
                if not location:
                    raise CraftyError(409, "NO_BACKUP_LOCATION", "O servidor não tem configuração de backup para reaproveitar o local de armazenamento.")
                body["backup_location"] = location
            await crafty.create_backup_config(token, sid, body)
            after = await crafty.list_backup_configs(token, sid)
        except CraftyError as exc:
            _raise_backup_error(exc, "Não foi possível criar a configuração de backup.")
        known = {str(c.get("backup_id")) for c in before}
        fresh = [c for c in after if str(c.get("backup_id")) not in known]
        created = next((c for c in fresh if c.get("backup_name") == payload.backup_name), fresh[0] if fresh else None)
        if created is None:
            raise HTTPException(status_code=502, detail="O Crafty respondeu sem criar a configuração de backup.")
        return {"status": "ok", "server_id": sid, "backup": normalize_backup_config(created, root)}

    @app.get("/api/servers/{server_id}/backups/{backup_id}")
    async def get_backup(
        server_id: str, backup_id: str, session: SessionRecord = Depends(require_session)
    ) -> dict:
        sid = validate_server_id(server_id)
        bid = validate_backup_id(backup_id)
        try:
            root = await crafty.get_server_root(session.crafty_token, sid)
            cfg = await find_backup(session.crafty_token, sid, bid)
        except CraftyError as exc:
            _raise_backup_error(exc, "Não foi possível ler a configuração de backup.")
        return {"server_id": sid, "backup": normalize_backup_config(cfg, root)}

    @app.patch("/api/servers/{server_id}/backups/{backup_id}", dependencies=[Depends(verify_csrf)])
    async def update_backup(
        server_id: str,
        backup_id: str,
        payload: BackupUpdateRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        bid = validate_backup_id(backup_id)
        token = session.crafty_token
        changes = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
        if not changes:
            raise HTTPException(status_code=400, detail="Informe ao menos um campo para atualizar.")
        try:
            root = await crafty.get_server_root(token, sid)
            await find_backup(token, sid, bid)
            if "excluded_dirs" in changes:
                excluded = _clean_excluded(changes["excluded_dirs"])
                if excluded and not root:
                    raise CraftyError(502, "INVALID_CRAFTY_RESPONSE", "O Crafty não informou a pasta do servidor.")
                changes["excluded_dirs"] = excluded_to_absolute(excluded, root) if excluded else []
            await crafty.update_backup_config(token, sid, bid, changes)
            updated = await find_backup(token, sid, bid)
        except CraftyError as exc:
            _raise_backup_error(exc, "Não foi possível atualizar a configuração de backup.")
        return {"status": "ok", "server_id": sid, "backup": normalize_backup_config(updated, root)}

    @app.delete("/api/servers/{server_id}/backups/{backup_id}", dependencies=[Depends(verify_csrf)])
    async def delete_backup(
        server_id: str, backup_id: str, session: SessionRecord = Depends(require_session)
    ) -> dict:
        sid = validate_server_id(server_id)
        bid = validate_backup_id(backup_id)
        token = session.crafty_token
        try:
            cfg = await find_backup(token, sid, bid)
            if cfg.get("default"):
                raise CraftyError(409, "DEFAULT_BACKUP", "A configuração de backup padrão não pode ser excluída.")
            await crafty.delete_backup_config(token, sid, bid)
            remaining = await crafty.list_backup_configs(token, sid)
            if any(str(c.get("backup_id") or "").lower() == bid for c in remaining):
                raise CraftyError(502, "BACKUP_NOT_DELETED", "O Crafty não removeu a configuração de backup.")
        except CraftyError as exc:
            _raise_backup_error(exc, "Não foi possível excluir a configuração de backup.")
        return {"status": "ok", "server_id": sid, "backup_id": bid}

    @app.get("/api/servers/{server_id}/backups/{backup_id}/files")
    async def list_backup_files(
        server_id: str, backup_id: str, session: SessionRecord = Depends(require_session)
    ) -> dict:
        sid = validate_server_id(server_id)
        bid = validate_backup_id(backup_id)
        try:
            cfg = await find_backup(session.crafty_token, sid, bid)
            btype = str(cfg.get("backup_type") or "zip_vault")
            files = await crafty.list_backup_files(session.crafty_token, sid, bid, btype)
        except CraftyError as exc:
            _raise_backup_error(exc, "Não foi possível listar os arquivos de backup.")
        return {"server_id": sid, "backup_id": bid, "backup_type": btype, "files": files}

    @app.delete("/api/servers/{server_id}/backups/{backup_id}/files", dependencies=[Depends(verify_csrf)])
    async def delete_backup_file(
        server_id: str,
        backup_id: str,
        file: str = Query(..., min_length=1, max_length=255),
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        bid = validate_backup_id(backup_id)
        token = session.crafty_token
        try:
            cfg = await find_backup(token, sid, bid)
            name = await find_backup_file(token, sid, bid, cfg, file)
            await crafty.delete_backup_file(token, sid, bid, name)
            # O Crafty responde "ok" mesmo quando nao removeu nada (del_file engole FileNotFound/PermissionError).
            btype = str(cfg.get("backup_type") or "zip_vault")
            remaining = await crafty.list_backup_files(token, sid, bid, btype)
            if any(f["name"] == name for f in remaining):
                raise CraftyError(502, "BACKUP_FILE_NOT_DELETED", "O Crafty não removeu o arquivo de backup.")
        except CraftyError as exc:
            _raise_backup_error(exc, "Não foi possível excluir o arquivo de backup.")
        return {"status": "ok", "server_id": sid, "backup_id": bid, "file": name}

    @app.post("/api/servers/{server_id}/backups/{backup_id}/run", status_code=202, dependencies=[Depends(verify_csrf)])
    async def run_backup(
        server_id: str, backup_id: str, session: SessionRecord = Depends(require_session)
    ) -> dict:
        sid = validate_server_id(server_id)
        bid = validate_backup_id(backup_id)
        try:
            await find_backup(session.crafty_token, sid, bid)
            await crafty.run_backup(session.crafty_token, sid, bid)
        except CraftyError as exc:
            _raise_backup_error(exc, "Não foi possível iniciar o backup.")
        return {
            "status": "accepted",
            "server_id": sid,
            "backup_id": bid,
            "message": "Backup enfileirado no Crafty. O resultado aparece na lista de arquivos quando terminar.",
        }

    @app.get("/api/servers/{server_id}/backups/{backup_id}/download")
    async def download_backup_file(
        server_id: str,
        backup_id: str,
        file: str = Query(..., min_length=1, max_length=255),
        session: SessionRecord = Depends(require_session),
    ) -> StreamingResponse:
        sid = validate_server_id(server_id)
        bid = validate_backup_id(backup_id)
        try:
            cfg = await find_backup(session.crafty_token, sid, bid)
            btype = str(cfg.get("backup_type") or "zip_vault")
            if btype != "zip_vault":
                raise CraftyError(400, "DOWNLOAD_NOT_SUPPORTED", "Download disponível apenas para backups do tipo zip_vault.")
            name = validate_backup_filename(file, btype)
            upstream_client, upstream = await crafty.open_backup_download(session.crafty_token, sid, bid, name)
        except CraftyError as exc:
            _raise_backup_error(exc, "Não foi possível baixar o arquivo de backup.")

        async def body() -> AsyncIterator[bytes]:
            try:
                async for chunk in upstream.aiter_bytes():
                    yield chunk
            finally:
                await upstream.aclose()
                await upstream_client.aclose()

        headers = {
            "Content-Disposition": f'attachment; filename="{name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        }
        declared = upstream.headers.get("content-length")
        if declared and declared.isdigit() and not upstream.headers.get("content-encoding"):
            headers["Content-Length"] = declared
        return StreamingResponse(body(), media_type="application/octet-stream", headers=headers)

    @app.post("/api/servers/{server_id}/backups/{backup_id}/restore", status_code=202, dependencies=[Depends(verify_csrf)])
    async def restore_backup(
        server_id: str,
        backup_id: str,
        payload: BackupRestoreRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        bid = validate_backup_id(backup_id)
        if not payload.confirm:
            raise HTTPException(
                status_code=400,
                detail="Confirmação explícita necessária: restaurar para o servidor se ele estiver em execução e substitui arquivos.",
            )
        token = session.crafty_token
        try:
            cfg = await find_backup(token, sid, bid)
            name = await find_backup_file(token, sid, bid, cfg, payload.filename)
            await crafty.restore_backup(token, sid, bid, name, payload.in_place)
        except CraftyError as exc:
            _raise_backup_error(exc, "Não foi possível iniciar a restauração do backup.")
        return {
            "status": "accepted",
            "server_id": sid,
            "backup_id": bid,
            "file": name,
            "in_place": payload.in_place,
            "message": "Restauração iniciada no Crafty. O Crafty não informa o resultado final pela API; confirme no servidor antes de considerar concluída.",
        }

    # ------------------------------------------------------------ CP-10: tarefas agendadas
    def _validate_positive_id(value: int, label: str) -> int:
        if value < 1:
            raise HTTPException(status_code=400, detail=f"Identificador de {label} inválido.")
        return value

    def _check_task_invariants(
        *,
        action: str,
        command: str | None,
        interval_type: str,
        interval: int,
        cron_string: str,
        parent: int | None,
    ) -> None:
        if action == "command" and not (command or "").strip():
            raise HTTPException(status_code=422, detail="Informe o comando quando action='command'.")
        if interval_type == "" and not (cron_string or "").strip():
            raise HTTPException(status_code=422, detail="Informe cron_string para tarefas do tipo cron.")
        if interval_type in ("minutes", "hours", "days") and interval < 1:
            raise HTTPException(status_code=422, detail="interval deve ser >= 1 para tarefas por intervalo.")
        if interval_type == "reaction" and parent is None:
            raise HTTPException(status_code=422, detail="Informe parent para tarefas encadeadas (reaction).")

    def _validate_task_rules(payload: TaskCreateRequest) -> dict[str, Any]:
        _check_task_invariants(
            action=payload.action,
            command=payload.command,
            interval_type=payload.interval_type,
            interval=payload.interval,
            cron_string=payload.cron_string,
            parent=payload.parent,
        )
        body: dict[str, Any] = {
            "name": payload.name,
            "enabled": payload.enabled,
            "action": payload.action,
            "interval": payload.interval,
            "interval_type": payload.interval_type,
            "start_time": payload.start_time,
            "command": payload.command,
            "one_time": payload.one_time,
            "cron_string": payload.cron_string,
            "parent": payload.parent,
            "delay": payload.delay,
        }
        if payload.action_id:
            body["action_id"] = validate_backup_id(payload.action_id)
        return body

    @app.get("/api/servers/{server_id}/tasks")
    async def list_server_tasks(server_id: str, session: SessionRecord = Depends(require_session)) -> dict:
        sid = validate_server_id(server_id)
        try:
            tasks = await crafty.list_server_tasks(session.crafty_token, sid)
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível listar as tarefas agendadas.")
        return {"server_id": sid, "tasks": tasks}

    @app.post("/api/servers/{server_id}/tasks", status_code=201, dependencies=[Depends(verify_csrf)])
    async def create_server_task(
        server_id: str,
        payload: TaskCreateRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        body = _validate_task_rules(payload)
        try:
            if body.get("parent") is not None:
                await crafty.get_server_task(session.crafty_token, sid, int(body["parent"]))
            tid = await crafty.create_server_task(session.crafty_token, sid, body)
            task = await crafty.get_server_task(session.crafty_token, sid, tid)
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível criar a tarefa agendada.")
        return {"status": "ok", "server_id": sid, "task_id": tid, "task": task}

    @app.patch("/api/servers/{server_id}/tasks/{task_id}", dependencies=[Depends(verify_csrf)])
    async def update_server_task(
        server_id: str,
        task_id: int,
        payload: TaskUpdateRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        tid = _validate_positive_id(task_id, "tarefa")
        changes = payload.model_dump(exclude_unset=True)
        if not changes:
            raise HTTPException(status_code=400, detail="Informe ao menos um campo para atualizar a tarefa.")
        if changes.get("action_id"):
            changes["action_id"] = validate_backup_id(changes["action_id"])
        if changes.get("parent") == tid:
            raise HTTPException(status_code=422, detail="Uma tarefa não pode referenciar a si mesma como parent.")
        try:
            current = await crafty.get_server_task(session.crafty_token, sid, tid)
            merged = {**current, **changes}
            _check_task_invariants(
                action=str(merged.get("action") or ""),
                command=merged.get("command"),
                interval_type=str(merged.get("interval_type") or ""),
                interval=int(merged.get("interval") or 0),
                cron_string=str(merged.get("cron_string") or ""),
                parent=merged.get("parent"),
            )
            if changes.get("parent") is not None:
                await crafty.get_server_task(session.crafty_token, sid, int(changes["parent"]))
            await crafty.update_server_task(session.crafty_token, sid, tid, changes)
            updated = await crafty.get_server_task(session.crafty_token, sid, tid)
        except HTTPException:
            raise
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível atualizar a tarefa agendada.")
        return {"status": "ok", "server_id": sid, "task_id": tid, "task": updated}

    @app.delete("/api/servers/{server_id}/tasks/{task_id}", dependencies=[Depends(verify_csrf)])
    async def delete_server_task(
        server_id: str,
        task_id: int,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        tid = _validate_positive_id(task_id, "tarefa")
        try:
            await crafty.get_server_task(session.crafty_token, sid, tid)
            await crafty.delete_server_task(session.crafty_token, sid, tid)
            remaining = await crafty.list_server_tasks(session.crafty_token, sid)
            if any(t["schedule_id"] == tid for t in remaining):
                raise CraftyError(502, "TASK_NOT_DELETED", "O Crafty não removeu a tarefa agendada.")
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível excluir a tarefa agendada.")
        return {"status": "ok", "server_id": sid, "task_id": tid}

    # ------------------------------------------------------------ CP-12: webhooks por servidor
    @app.get("/api/servers/{server_id}/webhooks")
    async def list_server_webhooks(server_id: str, session: SessionRecord = Depends(require_session)) -> dict:
        sid = validate_server_id(server_id)
        try:
            webhooks = await crafty.list_server_webhooks(session.crafty_token, sid)
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível listar os webhooks do servidor.")
        return {
            "server_id": sid,
            "providers": list(WEBHOOK_PROVIDERS),
            "triggers": list(WEBHOOK_TRIGGERS),
            "webhooks": webhooks,
        }

    @app.post("/api/servers/{server_id}/webhooks", status_code=201, dependencies=[Depends(verify_csrf)])
    async def create_server_webhook(
        server_id: str,
        payload: WebhookCreateRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        try:
            safe_url = validate_webhook_url(payload.url)
            body = {
                "webhook_type": payload.webhook_type,
                "name": payload.name,
                "url": safe_url,
                "bot_name": payload.bot_name,
                "trigger": payload.trigger,
                "body": payload.body,
                "color": payload.color,
                "enabled": payload.enabled,
            }
            wid = await crafty.create_server_webhook(session.crafty_token, sid, body)
            all_wh = await crafty.list_server_webhooks(session.crafty_token, sid)
            created = next((w for w in all_wh if w["webhook_id"] == wid), None)
            if created is None:
                raise CraftyError(502, "WEBHOOK_NOT_CREATED", "O Crafty respondeu sem criar o webhook.")
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível criar o webhook.")
        return {"status": "ok", "server_id": sid, "webhook_id": wid, "webhook": created}

    @app.patch("/api/servers/{server_id}/webhooks/{webhook_id}", dependencies=[Depends(verify_csrf)])
    async def update_server_webhook(
        server_id: str,
        webhook_id: int,
        payload: WebhookUpdateRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        wid = _validate_positive_id(webhook_id, "webhook")
        changes = payload.model_dump(exclude_unset=True)
        # URL vazia na edicao significa manter a URL atual (segredo mascarado)
        if "url" in changes and (changes["url"] is None or not str(changes["url"]).strip()):
            changes.pop("url")
        if not changes:
            raise HTTPException(status_code=400, detail="Informe ao menos um campo para atualizar o webhook.")
        try:
            if "url" in changes:
                changes["url"] = validate_webhook_url(changes["url"])
            existing = await crafty.list_server_webhooks(session.crafty_token, sid)
            if not any(w["webhook_id"] == wid for w in existing):
                raise CraftyError(404, "NOT_FOUND", "Webhook não encontrado.")
            await crafty.update_server_webhook(session.crafty_token, sid, wid, changes)
            after = await crafty.list_server_webhooks(session.crafty_token, sid)
            updated = next((w for w in after if w["webhook_id"] == wid), None)
            if updated is None:
                raise CraftyError(502, "WEBHOOK_NOT_UPDATED", "Não foi possível confirmar a atualização do webhook.")
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível atualizar o webhook.")
        return {"status": "ok", "server_id": sid, "webhook_id": wid, "webhook": updated}

    @app.post("/api/servers/{server_id}/webhooks/{webhook_id}/test", dependencies=[Depends(verify_csrf)])
    async def test_server_webhook(
        server_id: str,
        webhook_id: int,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        wid = _validate_positive_id(webhook_id, "webhook")
        try:
            existing = await crafty.list_server_webhooks(session.crafty_token, sid)
            if not any(w["webhook_id"] == wid for w in existing):
                raise CraftyError(404, "NOT_FOUND", "Webhook não encontrado.")
            await crafty.test_server_webhook(session.crafty_token, sid, wid)
        except CraftyError as exc:
            _raise_admin_error(exc, "Falha ao testar o webhook no Crafty.")
        return {"status": "ok", "server_id": sid, "webhook_id": wid, "message": "Teste de webhook enviado pelo Crafty."}

    @app.delete("/api/servers/{server_id}/webhooks/{webhook_id}", dependencies=[Depends(verify_csrf)])
    async def delete_server_webhook(
        server_id: str,
        webhook_id: int,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        sid = validate_server_id(server_id)
        wid = _validate_positive_id(webhook_id, "webhook")
        try:
            existing = await crafty.list_server_webhooks(session.crafty_token, sid)
            if not any(w["webhook_id"] == wid for w in existing):
                raise CraftyError(404, "NOT_FOUND", "Webhook não encontrado.")
            await crafty.delete_server_webhook(session.crafty_token, sid, wid)
            after = await crafty.list_server_webhooks(session.crafty_token, sid)
            if any(w["webhook_id"] == wid for w in after):
                raise CraftyError(502, "WEBHOOK_NOT_DELETED", "O Crafty não removeu o webhook.")
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível excluir o webhook.")
        return {"status": "ok", "server_id": sid, "webhook_id": wid}

    # ------------------------------------------------------------ CP-11 (servidor) e CP-14 (publico)
    @app.get("/api/servers/{server_id}/users")
    async def list_server_authorized_users(
        server_id: str, session: SessionRecord = Depends(require_session)
    ) -> dict:
        sid = validate_server_id(server_id)
        try:
            user_ids = await crafty.list_server_users(session.crafty_token, sid)
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível listar os usuários com acesso ao servidor.")
        return {"server_id": sid, "user_ids": user_ids}

    @app.get("/api/servers/{server_id}/public")
    async def get_server_public_profile(
        server_id: str, session: SessionRecord = Depends(require_session)
    ) -> dict:
        sid = validate_server_id(server_id)
        try:
            profile = await crafty.get_server_public(session.crafty_token, sid)
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível obter o perfil público do servidor.")
        return {"server": profile}

    # ------------------------------------------------------------ CP-11: usuarios e papeis (global)
    @app.get("/api/admin/users")
    async def list_admin_users(session: SessionRecord = Depends(require_session)) -> dict:
        try:
            users = await crafty.list_users(session.crafty_token)
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível listar os usuários.")
        return {"users": users}

    @app.get("/api/admin/users/{user_id}")
    async def get_admin_user(user_id: int, session: SessionRecord = Depends(require_session)) -> dict:
        uid = _validate_positive_id(user_id, "usuário")
        try:
            user = await crafty.get_user(session.crafty_token, uid)
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível ler os dados do usuário.")
        return {"user": user}

    @app.post("/api/admin/users", status_code=201, dependencies=[Depends(verify_csrf)])
    async def create_admin_user(
        payload: UserCreateRequest, session: SessionRecord = Depends(require_session)
    ) -> dict:
        body: dict[str, Any] = {
            "username": payload.username,
            "password": payload.password,
            "enabled": payload.enabled,
            "superuser": payload.superuser,
            "lang": payload.lang,
            "roles": payload.roles,
        }
        if payload.email:
            body["email"] = payload.email
        if payload.permissions:
            body["permissions"] = [{"name": p, "quantity": 0, "enabled": True} for p in payload.permissions]
        try:
            uid = await crafty.create_user(session.crafty_token, body)
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível criar o usuário.")
        return {"status": "ok", "user_id": uid, "username": payload.username}

    @app.patch("/api/admin/users/{user_id}", dependencies=[Depends(verify_csrf)])
    async def update_admin_user(
        user_id: int,
        payload: UserUpdateRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        uid = _validate_positive_id(user_id, "usuário")
        changes = payload.model_dump(exclude_unset=True)
        if "password" in changes and not changes["password"]:
            changes.pop("password")
        if not changes:
            raise HTTPException(status_code=400, detail="Informe ao menos um campo para atualizar o usuário.")
        if "permissions" in changes and changes["permissions"] is not None:
            changes["permissions"] = [{"name": p, "quantity": 0, "enabled": True} for p in changes["permissions"]]
        try:
            await crafty.get_user(session.crafty_token, uid)
            await crafty.update_user(session.crafty_token, uid, changes)
            updated = await crafty.get_user(session.crafty_token, uid)
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível atualizar o usuário.")
        return {"status": "ok", "user": updated}

    @app.delete("/api/admin/users/{user_id}", dependencies=[Depends(verify_csrf)])
    async def delete_admin_user(
        user_id: int,
        payload: UserDeleteRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        uid = _validate_positive_id(user_id, "usuário")
        if not payload.confirm:
            raise HTTPException(
                status_code=400, detail="Confirmação explícita obrigatória para remover o usuário (confirm=true)."
            )
        try:
            me = await crafty.get_me(session.crafty_token)
            me_uid = str(me.get("user_id") or "").strip()
            if me_uid == str(uid):
                raise HTTPException(status_code=400, detail="Você não pode remover sua própria conta ativa.")
            target = await crafty.get_user(session.crafty_token, uid)
            me_username = str(me.get("username") or "").strip().lower()
            if me_username and me_username == str(target.get("username") or "").strip().lower():
                raise HTTPException(status_code=400, detail="Você não pode remover sua própria conta ativa.")
        except HTTPException:
            raise
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível localizar o usuário para remoção.")
        if payload.confirm_username != target["username"]:
            raise HTTPException(
                status_code=400, detail="Confirmação de nome inválida: informe exatamente o nome do usuário."
            )
        try:
            await crafty.delete_user(session.crafty_token, uid)
            remaining = await crafty.list_users(session.crafty_token)
            if any(u["user_id"] == uid for u in remaining):
                raise CraftyError(502, "USER_NOT_DELETED", "O Crafty respondeu sem remover o usuário.")
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível remover o usuário.")
        return {"status": "ok", "user_id": uid, "username": target["username"]}

    @app.get("/api/admin/roles")
    async def list_admin_roles(session: SessionRecord = Depends(require_session)) -> dict:
        try:
            roles = await crafty.list_roles(session.crafty_token)
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível listar os papéis.")
        return {
            "roles": roles,
            "server_permissions": list(SERVER_PERMISSIONS_ORDER),
            "crafty_permissions": list(CRAFTY_PERMISSIONS_ORDER),
        }

    @app.get("/api/admin/roles/{role_id}")
    async def get_admin_role(role_id: int, session: SessionRecord = Depends(require_session)) -> dict:
        rid = _validate_positive_id(role_id, "papel")
        try:
            role = await crafty.get_role(session.crafty_token, rid)
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível ler o papel.")
        return {"role": role}

    @app.post("/api/admin/roles", status_code=201, dependencies=[Depends(verify_csrf)])
    async def create_admin_role(
        payload: RoleCreateRequest, session: SessionRecord = Depends(require_session)
    ) -> dict:
        body = {
            "name": payload.name,
            "servers": [s.model_dump() for s in payload.servers],
            "mfa_required": payload.mfa_required,
        }
        try:
            rid = await crafty.create_role(session.crafty_token, body)
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível criar o papel.")
        return {"status": "ok", "role_id": rid, "name": payload.name}

    @app.patch("/api/admin/roles/{role_id}", dependencies=[Depends(verify_csrf)])
    async def update_admin_role(
        role_id: int,
        payload: RoleUpdateRequest,
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        rid = _validate_positive_id(role_id, "papel")
        changes = payload.model_dump(exclude_unset=True)
        if not changes:
            raise HTTPException(status_code=400, detail="Informe ao menos um campo para atualizar o papel.")
        try:
            await crafty.get_role(session.crafty_token, rid)
            await crafty.update_role(session.crafty_token, rid, changes)
            updated = await crafty.get_role(session.crafty_token, rid)
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível atualizar o papel.")
        return {"status": "ok", "role": updated}

    @app.delete("/api/admin/roles/{role_id}", dependencies=[Depends(verify_csrf)])
    async def delete_admin_role(role_id: int, session: SessionRecord = Depends(require_session)) -> dict:
        rid = _validate_positive_id(role_id, "papel")
        try:
            await crafty.get_role(session.crafty_token, rid)
            await crafty.delete_role(session.crafty_token, rid)
            remaining = await crafty.list_roles(session.crafty_token)
            if any(r["role_id"] == rid for r in remaining):
                raise CraftyError(502, "ROLE_NOT_DELETED", "O Crafty respondeu sem remover o papel.")
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível excluir o papel.")
        return {"status": "ok", "role_id": rid}

    # ------------------------------------------------------------ CP-13: host stats e logs de auditoria
    @app.get("/api/admin/host/stats")
    async def get_admin_host_stats(session: SessionRecord = Depends(require_session)) -> dict:
        try:
            stats = await crafty.get_host_stats(session.crafty_token)
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível obter as métricas do host.")
        return {"stats": stats}

    @app.get("/api/admin/logs/{log_type}")
    async def get_admin_logs(
        log_type: str,
        limit: int = Query(default=200, ge=1, le=500),
        session: SessionRecord = Depends(require_session),
    ) -> dict:
        if log_type != "audit":
            raise HTTPException(
                status_code=400,
                detail="Fonte de log não suportada pelo Crafty 4.9.0 (disponível apenas: 'audit').",
            )
        try:
            entries = await crafty.get_audit_logs(session.crafty_token, limit=limit)
        except CraftyError as exc:
            _raise_admin_error(exc, "Não foi possível carregar os logs de auditoria.")
        return {"log_type": "audit", "supported_sources": ["audit"], "entries": entries}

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

        # Contas restritas (ex.: MCP) nao usam o console WebSocket; nega antes de consultar o Crafty.
        if session.username.strip().lower() in cfg.restricted_users:
            await websocket.close(code=1008, reason="Esta conta não pode usar o console interativo.")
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

    app.include_router(
        build_mods_router(
            crafty=crafty,
            hub_store=store,
            modrinth=modrinth,
            require_session=require_session,
            validate_server_id=validate_server_id,
        )
    )
    return app


app = create_app()
