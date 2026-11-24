import ast
import html as html_lib
import json
import re
import socket
import stat
import zipfile
from json import loads as _json_loads
import ssl
import uuid
from collections.abc import Callable
from html.parser import HTMLParser
import ipaddress
from typing import Any, AsyncIterator
from urllib.parse import quote, urlparse
import httpx

_SENTINEL_STRINGS = frozenset({"false", "none", "null", ""})
_MEM_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([a-zA-Z]*)\s*$")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_MEM_UNIT_TO_MB = {
    "": 1.0,
    "b": 1.0 / (1024.0 * 1024.0),
    "kb": 1.0 / 1024.0,
    "kib": 1.0 / 1024.0,
    "mb": 1.0,
    "mib": 1.0,
    "gb": 1024.0,
    "gib": 1024.0,
    "tb": 1024.0 * 1024.0,
    "tib": 1024.0 * 1024.0,
}


def sanitize_log_line(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    text = _HTML_TAG_RE.sub("", text)
    return html_lib.unescape(text)


def normalize_relative_path(raw_path: str, *, allow_empty: bool = False) -> str:
    if raw_path is None:
        raw_path = ""
    if any(ord(ch) < 32 or ord(ch) == 0x7F for ch in raw_path):
        raise CraftyError(400, "INVALID_PATH", "Caminho contém caracteres de controle inválidos.")
    if "\\" in raw_path:
        raise CraftyError(403, "PATH_TRAVERSAL", "Barra invertida não é permitida em caminhos.")
    if raw_path.startswith("/") or raw_path.startswith("~") or _WINDOWS_DRIVE_RE.match(raw_path):
        raise CraftyError(403, "PATH_TRAVERSAL", "Caminho absoluto não é permitido.")

    trimmed = raw_path.strip("/")
    if not trimmed:
        if allow_empty:
            return ""
        raise CraftyError(400, "INVALID_PATH", "Caminho do arquivo é obrigatório.")

    segments = trimmed.split("/")
    cleaned: list[str] = []
    for seg in segments:
        if not seg or seg == ".":
            raise CraftyError(400, "INVALID_PATH", "Caminho inválido.")
        if seg == "..":
            raise CraftyError(403, "PATH_TRAVERSAL", "Tentativa de path traversal bloqueada.")
        cleaned.append(seg)
    return "/".join(cleaned)


def validate_entry_name(name: str) -> str:
    if not isinstance(name, str):
        raise CraftyError(400, "INVALID_NAME", "Nome inválido.")
    if any(ord(ch) < 32 or ord(ch) == 0x7F for ch in name):
        raise CraftyError(400, "INVALID_NAME", "Nome contém caracteres de controle inválidos.")
    cleaned = name.strip()
    if not cleaned:
        raise CraftyError(400, "INVALID_NAME", "Nome não pode ser vazio.")
    if "/" in cleaned or "\\" in cleaned or cleaned in (".", "..") or _WINDOWS_DRIVE_RE.match(cleaned):
        raise CraftyError(403, "PATH_TRAVERSAL", "Nome contém separadores ou sequência proibida.")
    return cleaned


BACKUP_TYPES = ("zip_vault", "snapshot")
MAX_PANEL_BYTES = 4 * 1024 * 1024
# Nomes que o Crafty 4.9.0 grava (backup_mgr.py) e unicos aceitos pelo restore_starter.
_BACKUP_FILE_PATTERNS = {
    "zip_vault": re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{2}-[0-9]{2}-[0-9]{2}\.zip"),
    "snapshot": re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{2}-[0-9]{2}-[0-9]{2}\.manifest"),
}


_ARCHIVE_ZIP_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,120}\.zip", re.IGNORECASE)
_JAR_SEG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,120}")


MAX_IMPORT_ZIP_ENTRIES = 10_000
MAX_IMPORT_UNCOMPRESSED_BYTES = 1024 * 1024 * 1024  # 1 GiB
MAX_IMPORT_COMPRESSION_RATIO = 100.0
MIN_RATIO_CHECK_BYTES = 10 * 1024 * 1024  # 10 MiB


def validate_import_zip_file(fileobj: Any, compressed_size: int) -> None:
    """Valida assinatura ZIP, bloqueia Zip Slip, symlinks POSIX e zip-bomb antes de enviar ao Crafty."""
    try:
        fileobj.seek(0)
        with zipfile.ZipFile(fileobj, mode="r") as zf:
            infos = zf.infolist()
            if len(infos) > MAX_IMPORT_ZIP_ENTRIES:
                raise CraftyError(400, "ZIP_BOMB", "O arquivo .zip excede o número máximo permitido de entradas.")
            total_uncompressed = 0
            for info in infos:
                name = info.filename
                if any(ord(ch) < 32 or ord(ch) == 0x7F for ch in name):
                    raise CraftyError(400, "INVALID_ZIP", "O arquivo .zip contém entrada com caracteres de controle inválidos.")
                if "\\" in name or name.startswith("/") or name.startswith("~") or _WINDOWS_DRIVE_RE.match(name):
                    raise CraftyError(403, "PATH_TRAVERSAL", "O arquivo .zip contém caminho absoluto ou separador proibido (Zip Slip).")
                segments = [seg for seg in name.split("/") if seg]
                if any(seg == ".." for seg in segments):
                    raise CraftyError(403, "PATH_TRAVERSAL", "O arquivo .zip contém tentativa de path traversal (Zip Slip).")
                mode = (info.external_attr >> 16) & 0o170000
                if stat.S_ISLNK(mode):
                    raise CraftyError(403, "PATH_TRAVERSAL", "Links simbólicos dentro do arquivo .zip não são permitidos.")
                total_uncompressed += max(0, int(info.file_size))
                if total_uncompressed > MAX_IMPORT_UNCOMPRESSED_BYTES:
                    raise CraftyError(413, "ZIP_BOMB", "Conteúdo descomprimido do .zip excede o limite máximo permitido (1 GB).")
            if (
                total_uncompressed > MIN_RATIO_CHECK_BYTES
                and compressed_size > 0
                and (total_uncompressed / compressed_size) > MAX_IMPORT_COMPRESSION_RATIO
            ):
                raise CraftyError(413, "ZIP_BOMB", "Taxa de compressão suspeita no arquivo .zip (possível zip-bomb).")
    except CraftyError:
        raise
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise CraftyError(400, "INVALID_ZIP", "O arquivo enviado não é um .zip válido ou está corrompido.") from exc
    finally:
        fileobj.seek(0)


SERVER_PERMISSIONS_ORDER = (
    "COMMANDS",
    "TERMINAL",
    "LOGS",
    "SCHEDULE",
    "BACKUP",
    "FILES",
    "CONFIG",
    "PLAYERS",
)
CRAFTY_PERMISSIONS_ORDER = ("SERVER_CREATION", "USER_CONFIG", "ROLES_CONFIG")
WEBHOOK_PROVIDERS = ("Discord", "Mattermost", "Slack", "Teams")
WEBHOOK_TRIGGERS = (
    "start_server",
    "stop_server",
    "crash_detected",
    "backup_server",
    "jar_update",
    "send_command",
    "kill",
)
MAX_AUDIT_LOG_BYTES = 4 * 1024 * 1024
_SCHEDULE_ID_RE = re.compile(r'data-schedule-id="([0-9]+)"')


_DNS_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_PUBLIC_TLD_RE = re.compile(r"^(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})$")
_NUMERIC_OR_HEX_LABEL_RE = re.compile(r"^(?:0x[0-9a-f]+|[0-9]+)$")
_BLOCKED_HOST_SUFFIXES = (".local", ".internal", ".localhost", ".localdomain", ".lan", ".home", ".arpa")


def _is_disallowed_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return _is_disallowed_ip(ip.ipv4_mapped)
        if ip.sixtofour is not None and _is_disallowed_ip(ip.sixtofour):
            return True
        if ip.teredo is not None and (
            _is_disallowed_ip(ip.teredo[0]) or _is_disallowed_ip(ip.teredo[1])
        ):
            return True
    return (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _default_resolve_webhook_host(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr:
            ip_str = str(sockaddr[0])
            if ip_str not in ips:
                ips.append(ip_str)
    return ips


_resolve_webhook_host: Callable[[str, int], list[str]] = _default_resolve_webhook_host


def validate_webhook_url(
    raw_url: Any,
    *,
    resolver: Callable[[str, int], list[str]] | None = None,
) -> str:
    if not isinstance(raw_url, str):
        raise CraftyError(400, "INVALID_URL", "URL do webhook inválida.")
    url = raw_url.strip()
    if not url or len(url) > 2048 or any(ord(ch) < 32 or ord(ch) == 0x7F for ch in url):
        raise CraftyError(400, "INVALID_URL", "URL do webhook inválida.")
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise CraftyError(400, "INVALID_URL", "A URL do webhook deve usar https:// e um host válido.")
    if parsed.username or parsed.password:
        raise CraftyError(400, "INVALID_URL", "A URL do webhook não pode conter credenciais embutidas.")
    try:
        port = parsed.port or 443
    except ValueError as exc:
        raise CraftyError(400, "INVALID_URL", "Porta inválida na URL do webhook.") from exc

    host = parsed.hostname.lower().rstrip(".")
    if not host or host in ("localhost", "localhost.localdomain") or host.endswith(_BLOCKED_HOST_SUFFIXES):
        raise CraftyError(400, "SSRF_BLOCKED", "URLs apontando para hosts internos ou locais não são permitidas.")

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None

    if ip is not None:
        if isinstance(ip, ipaddress.IPv4Address) and host != str(ip):
            raise CraftyError(400, "SSRF_BLOCKED", "Codificações alternativas de endereço IP não são permitidas.")
        if _is_disallowed_ip(ip):
            raise CraftyError(400, "SSRF_BLOCKED", "URLs apontando para IPs internos, privados ou de metadados não são permitidas.")
        return url

    # Bloqueia codificacoes alternativas de IPv4 (decimal, hex, octal, abreviado como 127.1 ou 0177.0.0.1)
    labels = host.split(".")
    if all(_NUMERIC_OR_HEX_LABEL_RE.fullmatch(lbl) for lbl in labels):
        raise CraftyError(400, "SSRF_BLOCKED", "Codificações alternativas de endereço IP não são permitidas.")
    try:
        socket.inet_aton(host)
    except OSError:
        pass
    else:
        raise CraftyError(400, "SSRF_BLOCKED", "Codificações alternativas de endereço IP não são permitidas.")

    # Exige FQDN publico valido (bloqueia hostnames single-label como crafty, redis, metadata)
    if len(labels) < 2 or len(host) > 253:
        raise CraftyError(400, "SSRF_BLOCKED", "A URL do webhook deve usar um domínio público completo (FQDN).")
    if not all(_DNS_LABEL_RE.fullmatch(lbl) for lbl in labels) or not _PUBLIC_TLD_RE.fullmatch(labels[-1]):
        raise CraftyError(400, "SSRF_BLOCKED", "Host inválido ou interno na URL do webhook.")

    # Valida IPs resolvidos por DNS (fail-closed contra DNS apontando para faixa proibida)
    resolve_fn = resolver or _resolve_webhook_host
    try:
        resolved_ips = resolve_fn(host, port)
    except OSError as exc:
        raise CraftyError(400, "SSRF_BLOCKED", "Não foi possível resolver o domínio do webhook.") from exc
    if not resolved_ips:
        raise CraftyError(400, "SSRF_BLOCKED", "Não foi possível resolver o domínio do webhook.")
    for ip_str in resolved_ips:
        try:
            resolved_ip = ipaddress.ip_address(ip_str)
        except ValueError as exc:
            raise CraftyError(400, "SSRF_BLOCKED", "Endereço IP resolvido inválido para o webhook.") from exc
        if _is_disallowed_ip(resolved_ip):
            raise CraftyError(400, "SSRF_BLOCKED", "O domínio do webhook resolve para um endereço IP interno ou proibido.")
    return url


def mask_webhook_url(raw_url: Any) -> str | None:
    if not isinstance(raw_url, str) or not raw_url.strip():
        return None
    parsed = urlparse(raw_url.strip())
    host = parsed.hostname or ""
    if not host:
        return "URL configurada (oculta)"
    tail = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    suffix = tail[-4:] if len(tail) >= 4 else ""
    return f"{host}/••••{suffix}" if suffix else f"{host}/••••"


def normalize_webhook(webhook_id: Any, raw: dict[str, Any]) -> dict[str, Any]:
    raw_triggers = raw.get("trigger")
    if isinstance(raw_triggers, str):
        triggers = [t.strip() for t in raw_triggers.split(",") if t.strip()]
    elif isinstance(raw_triggers, list):
        triggers = [str(t).strip() for t in raw_triggers if str(t).strip()]
    else:
        triggers = []
    raw_url = raw.get("url")
    return {
        "webhook_id": int(webhook_id),
        "webhook_type": str(raw.get("webhook_type") or ""),
        "name": str(raw.get("name") or ""),
        "bot_name": str(raw.get("bot_name") or ""),
        "trigger": triggers,
        "body": str(raw.get("body") or ""),
        "color": str(raw.get("color") or "#005cd1"),
        "enabled": bool(raw.get("enabled", True)),
        "has_url": bool(isinstance(raw_url, str) and raw_url.strip()),
        "url_masked": mask_webhook_url(raw_url),
    }


def normalize_task(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "schedule_id": int(raw.get("schedule_id") or 0),
        "name": str(raw.get("name") or ""),
        "enabled": bool(raw.get("enabled", True)),
        "action": str(raw.get("action") or ""),
        "action_id": str(raw["action_id"]) if raw.get("action_id") else None,
        "command": str(raw["command"]) if raw.get("command") is not None else None,
        "interval": int(raw.get("interval") or 0),
        "interval_type": str(raw.get("interval_type") or ""),
        "start_time": str(raw.get("start_time") or ""),
        "cron_string": str(raw.get("cron_string") or ""),
        "one_time": bool(raw.get("one_time", False)),
        "parent": int(raw["parent"]) if raw.get("parent") is not None else None,
        "delay": int(raw.get("delay") or 0),
    }


def parse_schedule_ids_page(page: str) -> list[int]:
    seen: list[int] = []
    for match in _SCHEDULE_ID_RE.findall(page):
        sid = int(match)
        if sid not in seen:
            seen.append(sid)
    return seen


def normalize_user(raw: dict[str, Any]) -> dict[str, Any]:
    """Nunca expoe hash de senha, valid_tokens_from, pfp do host ou chaves de API."""
    roles = raw.get("roles")
    norm_roles: list[int] = []
    if isinstance(roles, list):
        for r in roles:
            if isinstance(r, int):
                norm_roles.append(r)
            elif isinstance(r, dict) and r.get("role_id") is not None:
                norm_roles.append(int(r["role_id"]))
    return {
        "user_id": int(raw.get("user_id") or 0),
        "username": str(raw.get("username") or ""),
        "email": clean_sentinel(raw.get("email")),
        "enabled": bool(raw.get("enabled", True)),
        "superuser": bool(raw.get("superuser", False)),
        "lang": str(raw.get("lang") or "en_EN"),
        "created": clean_sentinel(raw.get("created")),
        "last_login": clean_sentinel(raw.get("last_login")),
        "roles": norm_roles,
    }


def normalize_role(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "role_id": int(raw.get("role_id") or 0),
        "role_name": str(raw.get("role_name") or ""),
        "mfa_required": bool(raw.get("mfa_required", False)),
        "created": clean_sentinel(raw.get("created")),
        "last_update": clean_sentinel(raw.get("last_update")),
    }


def normalize_host_stats(raw: dict[str, Any]) -> dict[str, Any]:
    disks: list[dict[str, Any]] = []
    raw_disks = raw.get("disk_json")
    parsed_disks: Any = []
    if isinstance(raw_disks, list):
        parsed_disks = raw_disks
    elif isinstance(raw_disks, str) and raw_disks.strip():
        for loader in (json.loads, ast.literal_eval):
            try:
                parsed_disks = loader(raw_disks)
                break
            except (ValueError, SyntaxError):
                continue
    if isinstance(parsed_disks, list):
        for idx, item in enumerate(parsed_disks):
            if not isinstance(item, dict):
                continue
            disks.append(
                {
                    "volume": f"volume-{idx + 1}",
                    "fs": clean_sentinel(item.get("fs")),
                    "used": clean_sentinel(item.get("used")),
                    "total": clean_sentinel(item.get("total")),
                    "percent_used": round(float(item.get("percent_used") or 0.0), 2),
                }
            )
    return {
        "time": clean_sentinel(raw.get("time")),
        "boot_time": clean_sentinel(raw.get("boot_time")),
        "cpu_usage": round(float(raw.get("cpu_usage") or 0.0), 2),
        "cpu_cores": int(raw.get("cpu_cores") or 0),
        "cpu_cur_freq": round(float(raw.get("cpu_cur_freq") or 0.0), 2),
        "cpu_max_freq": round(float(raw.get("cpu_max_freq") or 0.0), 2),
        "mem_percent": round(float(raw.get("mem_percent") or 0.0), 2),
        "mem_usage": format_mem_display(raw.get("mem_usage")),
        "mem_total": format_mem_display(raw.get("mem_total")),
        "disks": disks,
    }


def normalize_audit_entry(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    raw_user_name = clean_sentinel(raw.get("user_name"))
    raw_server_id = clean_sentinel(raw.get("server_id"))
    return {
        "level": sanitize_log_line(raw.get("level") or "INFO"),
        "time": clean_sentinel(raw.get("time")),
        "message": sanitize_log_line(raw.get("log_msg") or raw.get("message") or ""),
        "user_name": sanitize_log_line(raw_user_name) if raw_user_name is not None else None,
        "user_id": raw.get("user_id") if isinstance(raw.get("user_id"), int) else None,
        "server_id": sanitize_log_line(raw_server_id) if raw_server_id is not None else None,
    }


def validate_import_zip_name(name: Any) -> str:
    if not isinstance(name, str) or not name:
        raise CraftyError(400, "INVALID_NAME", "Nome do arquivo .zip é obrigatório.")
    if any(ord(ch) < 32 or ord(ch) == 0x7F for ch in name):
        raise CraftyError(400, "INVALID_NAME", "Nome contém caracteres de controle inválidos.")
    if "/" in name or "\\" in name or ".." in name or name.startswith("~") or _WINDOWS_DRIVE_RE.match(name):
        raise CraftyError(403, "PATH_TRAVERSAL", "Nome de arquivo contém separadores ou sequência proibida.")
    if not _ARCHIVE_ZIP_RE.fullmatch(name):
        raise CraftyError(400, "INVALID_NAME", "Nome do arquivo de importação deve ser um .zip simples.")
    return name


def validate_import_jarfile(raw_path: Any) -> str:
    if not isinstance(raw_path, str) or not raw_path:
        raise CraftyError(400, "INVALID_NAME", "Caminho do arquivo .jar é obrigatório.")
    rel = normalize_relative_path(raw_path, allow_empty=False)
    if not rel.lower().endswith(".jar"):
        raise CraftyError(400, "INVALID_NAME", "Arquivo executável de importação deve terminar em .jar.")
    for seg in rel.split("/"):
        if ".." in seg or not _JAR_SEG_RE.fullmatch(seg):
            raise CraftyError(400, "INVALID_NAME", "Caminho do arquivo .jar contém caracteres não permitidos.")
    return rel


def normalize_jar_catalog(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, dict):
        return []
    categories: list[dict[str, Any]] = []
    for cat_id, cat_val in sorted(raw.items()):
        if not isinstance(cat_val, dict) or not cat_val.get("enabled", True):
            continue
        raw_types = cat_val.get("types")
        if not isinstance(raw_types, dict):
            continue
        types_list: list[dict[str, Any]] = []
        for type_id, type_val in sorted(raw_types.items()):
            if not isinstance(type_val, dict):
                continue
            raw_versions = type_val.get("versions")
            versions = list(raw_versions.keys()) if isinstance(raw_versions, dict) else []
            types_list.append({"id": str(type_id), "versions": [str(v) for v in versions]})
        categories.append(
            {
                "id": str(cat_id),
                "name": str(cat_val.get("friendly_name") or cat_id),
                "types": types_list,
            }
        )
    return categories


def validate_backup_filename(name: Any, backup_type: str) -> str:
    if not isinstance(name, str) or not name:
        raise CraftyError(400, "INVALID_NAME", "Nome do arquivo de backup inválido.")
    if any(ord(ch) < 32 or ord(ch) == 0x7F for ch in name):
        raise CraftyError(400, "INVALID_NAME", "Nome contém caracteres de controle inválidos.")
    if "/" in name or "\\" in name or ".." in name or name.startswith("~") or _WINDOWS_DRIVE_RE.match(name):
        raise CraftyError(403, "PATH_TRAVERSAL", "Nome contém separadores ou sequência proibida.")
    pattern = _BACKUP_FILE_PATTERNS.get(backup_type)
    if pattern is None or not pattern.fullmatch(name):
        raise CraftyError(400, "INVALID_NAME", "Nome de arquivo de backup fora do formato gerado pelo Crafty.")
    return name


def excluded_to_absolute(rel_dirs: list[str], root: str) -> list[str]:
    base = root.replace("\\", "/").rstrip("/")
    return [f"{base}/{rel}" for rel in rel_dirs]


def normalize_backup_config(raw: dict[str, Any], server_root: str = "") -> dict[str, Any]:
    """Contrato publico de uma configuracao de backup: sem backup_location nem dados do servidor."""
    root = server_root.replace("\\", "/").rstrip("/")
    excluded: list[str] = []
    for item in str(raw.get("excluded_dirs") or "").split(","):
        item = item.strip().replace("\\", "/")
        if root and item.startswith(root + "/"):
            rel = item[len(root) + 1 :].strip("/")
            if rel and ".." not in rel.split("/"):
                excluded.append(rel)
    return {
        "backup_id": str(raw.get("backup_id") or ""),
        "backup_name": str(raw.get("backup_name") or ""),
        "backup_type": str(raw.get("backup_type") or "zip_vault"),
        "max_backups": int(raw.get("max_backups") or 0),
        "compress": bool(raw.get("compress", False)),
        "shutdown": bool(raw.get("shutdown", False)),
        "before": str(raw.get("before") or ""),
        "after": str(raw.get("after") or ""),
        "excluded_dirs": excluded,
        "default": bool(raw.get("default", False)),
        "enabled": bool(raw.get("enabled", True)),
    }


class _BackupTableParser(HTMLParser):
    """Le a tabela #backup_table da pagina /panel/edit_backup (o Crafty 4.9.0 nao tem endpoint REST para listar arquivos)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found = False
        self.rows: list[list[str]] = []
        self._in_table = False
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table" and dict(attrs).get("id") == "backup_table":
            self.found = True
            self._in_table = True
        elif self._in_table and tag == "tr":
            self._row = []
        elif self._in_table and self._row is not None and tag == "td":
            self._cell = []

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "td" and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if len(self._row) >= 3:
                self.rows.append(self._row)
            self._row = None
        elif tag == "table" and self._in_table:
            self._in_table = False


def parse_backup_files_page(page: str, backup_type: str) -> list[dict[str, Any]] | None:
    parser = _BackupTableParser()
    try:
        parser.feed(page)
        parser.close()
    except Exception:  # noqa: BLE001 - HTML inesperado vira "indisponivel"
        return None
    if not parser.found:
        return None
    pattern = _BACKUP_FILE_PATTERNS.get(backup_type)
    files: list[dict[str, Any]] = []
    for row in parser.rows:
        name = row[1]
        if pattern is None or not pattern.fullmatch(name):
            continue
        files.append({"name": name, "size": row[2] or None})
    return files


def clean_sentinel(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    if text.lower() in _SENTINEL_STRINGS:
        return None
    return text


def parse_players(value: Any) -> list[str]:
    if value is None or isinstance(value, bool):
        return []
    if isinstance(value, list):
        return [str(p).strip() for p in value if str(p).strip()]
    if isinstance(value, str):
        text = value.strip()
        if text.lower() in _SENTINEL_STRINGS:
            return []
        for loader in (json.loads, ast.literal_eval):
            try:
                parsed = loader(text)
                if isinstance(parsed, list):
                    return [str(p).strip() for p in parsed if str(p).strip()]
            except (ValueError, SyntaxError):
                continue
        return [text]
    return []


def parse_mem_mb(value: Any) -> float:
    if value is None or isinstance(value, bool):
        return 0.0
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    if isinstance(value, str):
        text = value.strip()
        if text.lower() in _SENTINEL_STRINGS:
            return 0.0
        match = _MEM_RE.match(text)
        if not match:
            return 0.0
        amount = float(match.group(1))
        unit = match.group(2).lower()
        factor = _MEM_UNIT_TO_MB.get(unit, 1.0)
        return round(amount * factor, 2)
    return 0.0


def format_mem_display(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return "0 MB"
    if isinstance(value, (int, float)):
        if float(value) == 0.0:
            return "0 MB"
        return f"{round(float(value), 1)} MB"
    cleaned = clean_sentinel(value)
    return cleaned or "0 MB"


def _extract_server_id(raw: dict[str, Any], fallback: str | None = None) -> str:
    raw_sid = raw.get("server_id")
    if isinstance(raw_sid, dict):
        return str(raw_sid.get("server_id") or raw_sid.get("id") or fallback or "")
    if raw_sid is not None and str(raw_sid):
        return str(raw_sid)
    raw_id = raw.get("id")
    if raw_id is not None and str(raw_id):
        return str(raw_id)
    return str(fallback or "")


def normalize_stats(raw: dict[str, Any], server_id: str | None = None) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raw = {}
    return {
        "server_id": _extract_server_id(raw, fallback=server_id),
        "created": clean_sentinel(raw.get("created")),
        "running": bool(raw.get("running", False)),
        "started": clean_sentinel(raw.get("started")),
        "cpu": round(float(raw.get("cpu") or 0.0), 2),
        "mem": format_mem_display(raw.get("mem")),
        "mem_mb": parse_mem_mb(raw.get("mem")),
        "mem_percent": round(float(raw.get("mem_percent") or 0.0), 2),
        "world_name": clean_sentinel(raw.get("world_name")),
        "world_size": clean_sentinel(raw.get("world_size")),
        "server_port": raw.get("server_port"),
        "online": int(raw.get("online") or 0),
        "max": int(raw.get("max") or 0),
        "players": parse_players(raw.get("players")),
        "version": clean_sentinel(raw.get("version")),
        "desc": clean_sentinel(raw.get("desc")),
        "icon": clean_sentinel(raw.get("icon")),
        "updating": bool(raw.get("updating", False)),
        "waiting_start": bool(raw.get("waiting_start", False)),
        "crashed": bool(raw.get("crashed", False)),
        "importing": bool(raw.get("importing", False)),
    }


def normalize_history_point(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "timestamp": clean_sentinel(raw.get("created")),
        "running": bool(raw.get("running", False)),
        "cpu": round(float(raw.get("cpu") or 0.0), 2),
        "mem": format_mem_display(raw.get("mem")),
        "mem_mb": parse_mem_mb(raw.get("mem")),
        "mem_percent": round(float(raw.get("mem_percent") or 0.0), 2),
        "online": int(raw.get("online") or 0),
        "max": int(raw.get("max") or 0),
        "players": parse_players(raw.get("players")),
    }


class CraftyError(Exception):
    def __init__(self, status_code: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.code = code
        self.detail = detail


def error_for_response(status_code: int, body: dict[str, Any]) -> CraftyError:
    err_code = str(body.get("error") or f"HTTP_{status_code}")
    err_detail = str(body.get("error_data") or err_code)
    if status_code == 401 or err_code in ("INVALID_TOKEN", "UNAUTHENTICATED"):
        mapped_status = 401
    elif status_code == 403 or err_code in ("NOT_AUTHORIZED", "TRAVERSAL DETECTED", "TRAVERSAL_DETECTED"):
        mapped_status = 403
    elif err_code in ("SERVER_NOT_RUNNING", "SERVER_LIMIT_REACHED", "Server Running!") or status_code == 409:
        mapped_status = 409
    elif err_code == "FILE EXISTS":
        mapped_status = 409
        err_code = "FILE_EXISTS"
    elif status_code >= 400:
        mapped_status = status_code
    else:
        mapped_status = 400
    return CraftyError(mapped_status, err_code, err_detail)


class CraftyClient:
    def __init__(
        self,
        base_url: str,
        verify_tls: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._verify_tls = verify_tls
        self._transport = transport

    def _client(self, token: str | None = None, *, timeout: float = 10.0) -> httpx.AsyncClient:
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return httpx.AsyncClient(
            base_url=self._base_url,
            verify=self._verify_tls,
            timeout=timeout,
            headers=headers,
            transport=self._transport,
        )

    def build_ws_url(self, server_id: str) -> str:
        if self._base_url.startswith("https://"):
            ws_base = "wss://" + self._base_url[len("https://") :]
        elif self._base_url.startswith("http://"):
            ws_base = "ws://" + self._base_url[len("http://") :]
        else:
            ws_base = self._base_url
        page = quote("/panel/server_detail", safe="/")
        params = quote(f"id={server_id}", safe="=")
        return f"{ws_base}/ws?page={page}&page_query_params={params}"

    def ws_ssl_context(self) -> ssl.SSLContext | None:
        if not self._base_url.startswith("https://"):
            return None
        if not self._verify_tls:
            return ssl._create_unverified_context()
        return ssl.create_default_context()

    async def check_health(self) -> dict[str, Any]:
        try:
            async with self._client() as client:
                resp = await client.get("/api/v2/crafty/check")
            return {"reachable": resp.status_code < 500, "status_code": resp.status_code}
        except httpx.HTTPError as exc:
            return {"reachable": False, "error": type(exc).__name__}

    async def login(self, username: str, password: str) -> str:
        payload = {"username": username, "password": password}
        data = await self._request("POST", "/api/v2/auth/login", json=payload)
        token = (data.get("data") or {}).get("token")
        if not isinstance(token, str) or not token:
            raise CraftyError(502, "INVALID_CRAFTY_RESPONSE", "Resposta inválida do Crafty.")
        return token

    async def get_me(self, token: str) -> dict[str, Any]:
        data = await self._request("GET", "/api/v2/users/@me", token=token)
        return data.get("data") or {}

    async def list_servers(self, token: str) -> list[dict[str, Any]]:
        servers_resp = await self._request("GET", "/api/v2/servers", token=token)
        servers = servers_resp.get("data") or []
        statuses: dict[str, dict[str, Any]] = {}
        try:
            status_resp = await self._request("GET", "/api/v2/servers/status", token=token)
            raw_status = status_resp.get("data")
            if isinstance(raw_status, dict):
                statuses = {
                    str(k): v
                    for k, v in raw_status.items()
                    if isinstance(v, dict)
                }
            elif isinstance(raw_status, list):
                for item in raw_status:
                    if not isinstance(item, dict):
                        continue
                    item_id = item.get("server_id") or item.get("id")
                    if item_id is not None and str(item_id):
                        statuses[str(item_id)] = item
        except CraftyError:
            statuses = {}

        merged: list[dict[str, Any]] = []
        for srv in servers:
            sid = str(srv.get("server_id") or srv.get("id") or "")
            st = statuses.get(sid)
            merged.append({**srv, "runtime": st if isinstance(st, dict) else {}})
        return merged

    async def get_server(self, token: str, server_id: str) -> dict[str, Any]:
        srv_resp = await self._request("GET", f"/api/v2/servers/{server_id}", token=token)
        stats: dict[str, Any] = {}
        try:
            stats_resp = await self._request("GET", f"/api/v2/servers/{server_id}/stats", token=token)
            raw_stats = stats_resp.get("data")
            if isinstance(raw_stats, dict):
                stats = normalize_stats(raw_stats, server_id=server_id)
        except CraftyError:
            stats = {}
        return {"server": srv_resp.get("data") or {}, "stats": stats}

    async def update_server_config(self, token: str, server_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        return await self._request("PATCH", f"/api/v2/servers/{server_id}", token=token, json=updates)

    async def get_server_stats(self, token: str, server_id: str) -> dict[str, Any]:
        stats_resp = await self._request("GET", f"/api/v2/servers/{server_id}/stats", token=token)
        raw_stats = stats_resp.get("data")
        return normalize_stats(raw_stats if isinstance(raw_stats, dict) else {}, server_id=server_id)

    async def get_server_history(self, token: str, server_id: str) -> list[dict[str, Any]]:
        hist_resp = await self._request("GET", f"/api/v2/servers/{server_id}/history", token=token)
        raw_hist = hist_resp.get("data")
        if not isinstance(raw_hist, list):
            return []
        return [normalize_history_point(item) for item in raw_hist if isinstance(item, dict)]

    async def get_server_logs(
        self,
        token: str,
        server_id: str,
        *,
        file: bool = False,
        colors: bool = False,
        raw: bool = False,
        html: bool = False,
    ) -> list[str]:
        params = {
            "file": str(file).lower(),
            "colors": str(colors).lower(),
            "raw": str(raw).lower(),
            "html": "false",
        }
        logs_resp = await self._request("GET", f"/api/v2/servers/{server_id}/logs", token=token, params=params)
        raw_logs = logs_resp.get("data")
        if not isinstance(raw_logs, list):
            return []
        return [sanitize_log_line(line) for line in raw_logs]

    async def send_action(self, token: str, server_id: str, action: str) -> dict[str, Any]:
        return await self._request("POST", f"/api/v2/servers/{server_id}/action/{action}", token=token)

    async def send_stdin(self, token: str, server_id: str, command: str) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/api/v2/servers/{server_id}/stdin",
            token=token,
            content=command.encode("utf-8"),
            headers={"Content-Type": "text/plain; charset=utf-8"},
        )

    async def list_files(self, token: str, server_id: str, rel_path: str = "") -> list[dict[str, Any]]:
        resp = await self._request(
            "POST",
            f"/api/v2/servers/{server_id}/files",
            token=token,
            json={"page": "files", "path": rel_path},
        )
        raw_data = resp.get("data")
        if not isinstance(raw_data, dict):
            return []
        entries: list[dict[str, Any]] = []
        for name, meta in raw_data.items():
            if name == "root_path" or not isinstance(meta, dict):
                continue
            item_path = f"{rel_path}/{name}" if rel_path else str(name)
            is_dir = bool(meta.get("dir", False))
            entries.append(
                {
                    "name": str(name),
                    "path": item_path,
                    "is_dir": is_dir,
                    "size": None if is_dir else clean_sentinel(meta.get("size")),
                    "modified": clean_sentinel(meta.get("modified")),
                    "can_open": False if is_dir else bool(meta.get("can_open", False)),
                    "mime": None if is_dir else clean_sentinel(meta.get("mime")),
                }
            )
        entries.sort(key=lambda e: (not e["is_dir"], e["name"].casefold()))
        return entries

    async def ensure_exists(self, token: str, server_id: str, rel_path: str, *, must_be_dir: bool = False) -> None:
        """O Crafty devolve 500 (com traceback) para caminhos inexistentes; checamos antes."""
        if rel_path == "":
            return
        parent, _, name = rel_path.rpartition("/")
        try:
            entries = await self.list_files(token, server_id, parent)
        except CraftyError as exc:
            if exc.code == "HTTP_500":
                raise CraftyError(404, "NOT_FOUND", "Arquivo ou diretório não encontrado.") from exc
            raise
        match = next((e for e in entries if e["name"] == name), None)
        if match is None or (must_be_dir and not match["is_dir"]):
            raise CraftyError(404, "NOT_FOUND", "Arquivo ou diretório não encontrado.")

    async def read_file(
        self, token: str, server_id: str, rel_path: str, *, max_bytes: int = 12 * 1024 * 1024
    ) -> dict[str, Any]:
        resp = await self._request(
            "POST",
            f"/api/v2/servers/{server_id}/files",
            token=token,
            json={"page": "files", "path": rel_path},
            max_bytes=max_bytes,
        )
        raw_data = resp.get("data")
        if not isinstance(raw_data, dict) or "content" not in raw_data:
            raise CraftyError(400, "NOT_A_FILE", "O caminho informado não é um arquivo de texto legível.")
        return {
            "content": str(raw_data.get("content", "")),
            "attributes": raw_data.get("attributes") if isinstance(raw_data.get("attributes"), dict) else {},
        }

    async def save_file(
        self,
        token: str,
        server_id: str,
        rel_path: str,
        contents: str,
        *,
        modified_epoch: float | None = None,
        overwrite: bool = True,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "path": rel_path,
            "contents": contents,
            "overwrite": overwrite,
        }
        if modified_epoch is not None:
            body["modified_epoch"] = modified_epoch
        resp = await self._request("PATCH", f"/api/v2/servers/{server_id}/files", token=token, json=body)
        data = resp.get("data")
        return data.get("attributes") if isinstance(data, dict) and isinstance(data.get("attributes"), dict) else {}

    async def create_file_entry(
        self,
        token: str,
        server_id: str,
        parent: str,
        name: str,
        *,
        is_dir: bool = False,
    ) -> dict[str, Any]:
        return await self._request(
            "PUT",
            f"/api/v2/servers/{server_id}/files/create",
            token=token,
            json={"parent": parent, "name": name, "directory": is_dir},
        )

    async def rename_file_entry(
        self,
        token: str,
        server_id: str,
        rel_path: str,
        new_name: str,
    ) -> dict[str, Any]:
        return await self._request(
            "PATCH",
            f"/api/v2/servers/{server_id}/files/create",
            token=token,
            json={"path": rel_path, "new_name": new_name},
        )

    async def delete_file_entry(self, token: str, server_id: str, rel_path: str) -> dict[str, Any]:
        return await self._request(
            "DELETE",
            f"/api/v2/servers/{server_id}/files",
            token=token,
            json={"file_system_objects": [{"filename": rel_path}]},
        )

    async def upload_file(
        self,
        token: str,
        server_id: str,
        rel_dir: str,
        filename: str,
        data: bytes,
    ) -> dict[str, Any]:
        headers = {
            "Content-Type": "application/octet-stream",
            "fileName": filename,
            "fileSize": str(len(data)),
            "fileId": str(uuid.uuid4()),
            "totalChunks": "1",
            "location": rel_dir,
        }
        return await self._request(
            "POST",
            f"/api/v2/servers/{server_id}/files/upload",
            token=token,
            content=data,
            headers=headers,
            timeout=30.0,
        )

    async def download_file(
        self,
        token: str,
        server_id: str,
        rel_path: str,
        *,
        max_bytes: int = 50 * 1024 * 1024,
    ) -> tuple[bytes, str]:
        encoded = quote(rel_path, safe="/")
        path = f"/api/v2/servers/{server_id}/files/{encoded}/download"
        status, headers, raw = await self._bounded_get(token, "GET", path, max_bytes=max_bytes, timeout=30.0)
        content_type = headers.get("content-type", "application/octet-stream")
        if status >= 400 or "application/json" in content_type.lower():
            try:
                body = json.loads(raw)
            except ValueError:
                body = {}
            if not isinstance(body, dict):
                body = {}
            if status >= 400 or body.get("status") == "error":
                err_code = str(body.get("error") or f"HTTP_{status}")
                err_detail = str(body.get("error_data") or err_code)
                if status == 401 or err_code in ("INVALID_TOKEN", "UNAUTHENTICATED"):
                    mapped = 401
                elif status == 403 or err_code in ("NOT_AUTHORIZED", "TRAVERSAL DETECTED"):
                    mapped = 403
                elif status == 404:
                    mapped = 404
                else:
                    mapped = status if status >= 400 else 400
                raise CraftyError(mapped, err_code, err_detail)
        return raw, content_type

    # ------------------------------------------------------------ admin & parity (F2-06)
    async def list_server_tasks(self, token: str, server_id: str) -> list[dict[str, Any]]:
        """Crafty 4.9.0 tem bug em GET /tasks/ (500); lista IDs via /panel/server_detail e busca cada tarefa."""
        status, headers, raw = await self._bounded_get(
            token,
            "GET",
            "/panel/server_detail",
            max_bytes=MAX_PANEL_BYTES,
            timeout=15.0,
            params={"id": server_id, "subpage": "schedules"},
            headers={"Accept": "text/html", "Cookie": f"token={token}"},
        )
        if 300 <= status < 400:
            if "login" in headers.get("location", ""):
                raise CraftyError(401, "INVALID_TOKEN", "Sessão do Crafty inválida.")
            raise CraftyError(403, "NOT_AUTHORIZED", "Sem permissão para listar tarefas.")
        if status in (401, 403):
            raise CraftyError(status, "NOT_AUTHORIZED" if status == 403 else "INVALID_TOKEN", "Acesso negado.")
        if status == 404:
            raise CraftyError(404, "NOT_FOUND", "Servidor não encontrado.")
        if status >= 400:
            raise CraftyError(502, "TASKS_UNAVAILABLE", "Não foi possível listar as tarefas agendadas.")
        ids = parse_schedule_ids_page(raw.decode("utf-8", errors="replace"))
        tasks: list[dict[str, Any]] = []
        for tid in ids:
            try:
                tasks.append(await self.get_server_task(token, server_id, tid))
            except CraftyError as exc:
                if exc.status_code == 404:
                    continue
                raise
        return tasks

    async def get_server_task(self, token: str, server_id: str, task_id: int) -> dict[str, Any]:
        body = await self._request("GET", f"/api/v2/servers/{server_id}/tasks/{task_id}/", token=token)
        raw = body.get("data") if "status" in body and isinstance(body.get("data"), dict) else body
        if not raw or not raw.get("schedule_id"):
            raise CraftyError(404, "TASK_NOT_FOUND", "Tarefa agendada não encontrada.")
        raw_sid = raw.get("server_id")
        if isinstance(raw_sid, dict):
            raw_sid = raw_sid.get("server_id")
        if raw_sid is not None and str(raw_sid).strip() and str(raw_sid).strip().lower() != server_id.lower():
            raise CraftyError(404, "TASK_NOT_FOUND", "Tarefa agendada não encontrada.")
        return normalize_task(raw)

    async def create_server_task(self, token: str, server_id: str, payload: dict[str, Any]) -> int:
        resp = await self._request("POST", f"/api/v2/servers/{server_id}/tasks/", token=token, json=payload)
        data = resp.get("data")
        tid = data.get("schedule_id") if isinstance(data, dict) else None
        if not isinstance(tid, int):
            raise CraftyError(502, "INVALID_CRAFTY_RESPONSE", "O Crafty não informou o ID da tarefa criada.")
        return tid

    async def update_server_task(self, token: str, server_id: str, task_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("PATCH", f"/api/v2/servers/{server_id}/tasks/{task_id}/", token=token, json=payload)

    async def delete_server_task(self, token: str, server_id: str, task_id: int) -> dict[str, Any]:
        return await self._request("DELETE", f"/api/v2/servers/{server_id}/tasks/{task_id}/", token=token)

    async def list_server_webhooks(self, token: str, server_id: str) -> list[dict[str, Any]]:
        resp = await self._request("GET", f"/api/v2/servers/{server_id}/webhook/", token=token)
        raw = resp.get("data")
        if not isinstance(raw, dict):
            return []
        items: list[dict[str, Any]] = []
        for key, val in raw.items():
            if not isinstance(val, dict):
                continue
            wid = val.get("id") or key
            try:
                items.append(normalize_webhook(int(wid), val))
            except (TypeError, ValueError):
                continue
        items.sort(key=lambda w: w["webhook_id"])
        return items

    async def create_server_webhook(self, token: str, server_id: str, payload: dict[str, Any]) -> int:
        resp = await self._request("POST", f"/api/v2/servers/{server_id}/webhook/", token=token, json=payload)
        data = resp.get("data")
        wid = data.get("webhook_id") if isinstance(data, dict) else None
        if not isinstance(wid, int):
            raise CraftyError(502, "INVALID_CRAFTY_RESPONSE", "O Crafty não informou o ID do webhook criado.")
        return wid

    async def update_server_webhook(
        self, token: str, server_id: str, webhook_id: int, payload: dict[str, Any]
    ) -> dict[str, Any]:
        return await self._request(
            "PATCH", f"/api/v2/servers/{server_id}/webhook/{webhook_id}/", token=token, json=payload
        )

    async def test_server_webhook(self, token: str, server_id: str, webhook_id: int) -> dict[str, Any]:
        return await self._request("POST", f"/api/v2/servers/{server_id}/webhook/{webhook_id}/", token=token)

    async def delete_server_webhook(self, token: str, server_id: str, webhook_id: int) -> dict[str, Any]:
        return await self._request("DELETE", f"/api/v2/servers/{server_id}/webhook/{webhook_id}/", token=token)

    async def list_users(self, token: str) -> list[dict[str, Any]]:
        resp = await self._request("GET", "/api/v2/users/", token=token)
        raw = resp.get("data")
        if not isinstance(raw, list):
            return []
        return [normalize_user(u) for u in raw if isinstance(u, dict)]

    async def get_user(self, token: str, user_id: int) -> dict[str, Any]:
        resp = await self._request("GET", f"/api/v2/users/{user_id}/", token=token)
        raw = resp.get("data")
        if not isinstance(raw, dict):
            raise CraftyError(404, "USER_NOT_FOUND", "Usuário não encontrado.")
        return normalize_user(raw)

    async def create_user(self, token: str, payload: dict[str, Any]) -> int:
        resp = await self._request("POST", "/api/v2/users/", token=token, json=payload)
        data = resp.get("data")
        uid = data.get("user_id") if isinstance(data, dict) else None
        if not isinstance(uid, int):
            raise CraftyError(502, "INVALID_CRAFTY_RESPONSE", "O Crafty não informou o ID do usuário criado.")
        return uid

    async def update_user(self, token: str, user_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("PATCH", f"/api/v2/users/{user_id}/", token=token, json=payload)

    async def delete_user(self, token: str, user_id: int) -> dict[str, Any]:
        return await self._request("DELETE", f"/api/v2/users/{user_id}/", token=token)

    async def list_roles(self, token: str) -> list[dict[str, Any]]:
        resp = await self._request("GET", "/api/v2/roles/", token=token)
        raw = resp.get("data")
        if not isinstance(raw, list):
            return []
        return [normalize_role(r) for r in raw if isinstance(r, dict)]

    async def get_role(self, token: str, role_id: int) -> dict[str, Any]:
        resp = await self._request("GET", f"/api/v2/roles/{role_id}/", token=token)
        raw = resp.get("data")
        if not isinstance(raw, dict):
            raise CraftyError(404, "ROLE_NOT_FOUND", "Papel não encontrado.")
        role = normalize_role(raw)
        try:
            srv_resp = await self._request("GET", f"/api/v2/roles/{role_id}/servers/", token=token)
            srvs = srv_resp.get("data")
            role["servers"] = srvs if isinstance(srvs, list) else []
        except CraftyError:
            role["servers"] = []
        try:
            usr_resp = await self._request("GET", f"/api/v2/roles/{role_id}/users/", token=token)
            usrs = usr_resp.get("data")
            role["user_ids"] = [int(u) for u in usrs if isinstance(u, int)] if isinstance(usrs, list) else []
        except CraftyError:
            role["user_ids"] = []
        return role

    async def create_role(self, token: str, payload: dict[str, Any]) -> int:
        resp = await self._request("POST", "/api/v2/roles/", token=token, json=payload)
        data = resp.get("data")
        rid = data.get("role_id") if isinstance(data, dict) else None
        if not isinstance(rid, int):
            raise CraftyError(502, "INVALID_CRAFTY_RESPONSE", "O Crafty não informou o ID do papel criado.")
        return rid

    async def update_role(self, token: str, role_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("PATCH", f"/api/v2/roles/{role_id}/", token=token, json=payload)

    async def delete_role(self, token: str, role_id: int) -> dict[str, Any]:
        return await self._request("DELETE", f"/api/v2/roles/{role_id}/", token=token)

    async def list_server_users(self, token: str, server_id: str) -> list[int]:
        resp = await self._request("GET", f"/api/v2/servers/{server_id}/users/", token=token)
        raw = resp.get("data")
        if not isinstance(raw, list):
            return []
        return [int(u) for u in raw if isinstance(u, int)]

    async def get_host_stats(self, token: str) -> dict[str, Any]:
        resp = await self._request("GET", "/api/v2/crafty/stats/", token=token)
        raw = resp.get("data")
        return normalize_host_stats(raw if isinstance(raw, dict) else {})

    async def get_audit_logs(self, token: str, *, limit: int = 200) -> list[dict[str, Any]]:
        resp = await self._request(
            "GET", "/api/v2/crafty/logs/audit/", token=token, max_bytes=MAX_AUDIT_LOG_BYTES, timeout=15.0
        )
        raw = resp.get("data")
        if not isinstance(raw, list):
            return []
        entries: list[dict[str, Any]] = []
        for item in raw[:limit]:
            norm = normalize_audit_entry(item)
            if norm is not None:
                entries.append(norm)
        return entries

    async def get_server_public(self, token: str, server_id: str) -> dict[str, Any]:
        resp = await self._request("GET", f"/api/v2/servers/{server_id}/public/", token=token)
        raw = resp.get("data")
        if not isinstance(raw, dict):
            raise CraftyError(404, "NOT_FOUND", "Servidor não encontrado.")
        return {
            "server_id": str(raw.get("server_id") or server_id),
            "server_name": str(raw.get("server_name") or ""),
            "type": clean_sentinel(raw.get("type")),
            "created": clean_sentinel(raw.get("created")),
        }

    # -------------------------------------------------------- server lifecycle (F2-05)
    async def get_jar_catalog(self, token: str) -> list[dict[str, Any]]:
        resp = await self._request("GET", "/api/v2/crafty/JarCache", token=token, timeout=30.0)
        return normalize_jar_catalog(resp.get("data"))

    async def create_server(self, token: str, payload: dict[str, Any]) -> str:
        resp = await self._request("POST", "/api/v2/servers", token=token, json=payload, timeout=30.0)
        data = resp.get("data")
        new_id = data.get("new_server_id") or data.get("new_server_uuid") if isinstance(data, dict) else None
        if not isinstance(new_id, str) or not new_id:
            raise CraftyError(502, "INVALID_CRAFTY_RESPONSE", "O Crafty não informou o ID do servidor criado.")
        return new_id

    async def clone_server(self, token: str, server_id: str) -> str:
        resp = await self._request(
            "POST", f"/api/v2/servers/{server_id}/action/clone_server", token=token, timeout=60.0
        )
        data = resp.get("data")
        new_id = data.get("new_server_id") if isinstance(data, dict) else None
        if not isinstance(new_id, str) or not new_id:
            raise CraftyError(502, "INVALID_CRAFTY_RESPONSE", "O Crafty não informou o ID do servidor clonado.")
        return new_id

    async def delete_server(self, token: str, server_id: str, *, remove_files: bool = False) -> dict[str, Any]:
        params = {"files": "true" if remove_files else "false"}
        return await self._request(
            "DELETE", f"/api/v2/servers/{server_id}", token=token, params=params, timeout=30.0
        )

    async def upload_import_archive(
        self, token: str, filename: str, data: bytes | AsyncIterator[bytes], size: int | None = None
    ) -> dict[str, Any]:
        total_size = len(data) if isinstance(data, (bytes, bytearray)) else (size or 0)
        headers = {
            "Content-Type": "application/octet-stream",
            "type": "import",
            "fileName": filename,
            "fileSize": str(total_size),
            "fileId": str(uuid.uuid4()),
            "totalChunks": "1",
            "location": "",
        }
        return await self._request(
            "POST",
            "/api/v2/servers/import/upload",
            token=token,
            content=data,
            headers=headers,
            timeout=60.0,
        )

    async def inspect_import_archive(
        self, token: str, archive_name: str, internal_path: str = ""
    ) -> list[dict[str, Any]]:
        resp = await self._request(
            "POST",
            "/api/v2/import/archive/select",
            token=token,
            json={"file_name": archive_name, "local_path": internal_path},
            timeout=20.0,
        )
        raw = resp.get("data")
        if not isinstance(raw, dict):
            return []
        entries: list[dict[str, Any]] = []
        for name, meta in raw.items():
            if name in ("top", "request_path") or not isinstance(meta, dict):
                continue
            sname = str(name)
            if (
                not sname
                or sname in (".", "..")
                or "/" in sname
                or "\\" in sname
                or ".." in sname
                or _WINDOWS_DRIVE_RE.match(sname)
                or any(ord(ch) < 32 or ord(ch) == 0x7F for ch in sname)
            ):
                continue
            item_path = f"{internal_path}/{sname}" if internal_path else sname
            entries.append({"name": sname, "path": item_path, "is_dir": bool(meta.get("dir", False))})
        entries.sort(key=lambda e: (not e["is_dir"], e["name"].casefold()))
        return entries

    # ---------------------------------------------------------------- backups (CP-09)
    async def get_server_root(self, token: str, server_id: str) -> str:
        resp = await self._request("GET", f"/api/v2/servers/{server_id}", token=token)
        data = resp.get("data")
        path = data.get("path") if isinstance(data, dict) else None
        return str(path).replace("\\", "/").rstrip("/") if path else ""

    async def list_backup_configs(self, token: str, server_id: str) -> list[dict[str, Any]]:
        """O Crafty 4.9.0 devolve um dict {backup_id: config} sem o envelope status/data."""
        body = await self._request("GET", f"/api/v2/servers/{server_id}/backups/", token=token)
        raw = body.get("data") if "status" in body and isinstance(body.get("data"), dict) else body
        configs: list[dict[str, Any]] = []
        for value in raw.values():
            if not isinstance(value, dict) or not value.get("backup_id"):
                continue
            owner = value.get("server_id")
            if isinstance(owner, dict):
                owner = owner.get("server_id")
            if owner is not None and str(owner).lower() != server_id.lower():
                continue
            configs.append(value)
        return configs

    async def create_backup_config(self, token: str, server_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", f"/api/v2/servers/{server_id}/backups/", token=token, json=payload)

    async def update_backup_config(
        self, token: str, server_id: str, backup_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        return await self._request(
            "PATCH", f"/api/v2/servers/{server_id}/backups/backup/{backup_id}/", token=token, json=payload
        )

    async def delete_backup_config(self, token: str, server_id: str, backup_id: str) -> dict[str, Any]:
        return await self._request(
            "DELETE", f"/api/v2/servers/{server_id}/backups/backup/{backup_id}/", token=token
        )

    async def run_backup(self, token: str, server_id: str, backup_id: str) -> dict[str, Any]:
        return await self._request(
            "POST", f"/api/v2/servers/{server_id}/action/backup_server/{backup_id}", token=token
        )

    async def restore_backup(
        self, token: str, server_id: str, backup_id: str, filename: str, in_place: bool
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/api/v2/servers/{server_id}/backups/backup/{backup_id}/",
            token=token,
            json={"filename": filename, "inPlace": in_place},
        )

    async def delete_backup_file(self, token: str, server_id: str, backup_id: str, filename: str) -> dict[str, Any]:
        return await self._request(
            "DELETE",
            f"/api/v2/servers/{server_id}/backups/backup/{backup_id}/files/",
            token=token,
            json={"filename": filename},
        )

    async def list_backup_files(
        self, token: str, server_id: str, backup_id: str, backup_type: str
    ) -> list[dict[str, Any]]:
        status, headers, raw = await self._bounded_get(
            token,
            "GET",
            "/panel/edit_backup",
            max_bytes=MAX_PANEL_BYTES,
            timeout=15.0,
            params={"id": server_id, "backup_id": backup_id},
            headers={"Accept": "text/html", "Cookie": f"token={token}"},
        )
        if 300 <= status < 400:
            if "login" in headers.get("location", ""):
                raise CraftyError(401, "INVALID_TOKEN", "Sessão do Crafty inválida.")
            raise CraftyError(403, "NOT_AUTHORIZED", "Sem permissão para listar backups.")
        if status in (401, 403):
            raise CraftyError(status, "NOT_AUTHORIZED" if status == 403 else "INVALID_TOKEN", "Acesso negado.")
        if status == 404:
            raise CraftyError(404, "BACKUP_NOT_FOUND", "Configuração de backup não encontrada.")
        if status >= 400:
            raise CraftyError(502, "BACKUP_LIST_UNAVAILABLE", "O Crafty não conseguiu listar os arquivos de backup.")
        files = parse_backup_files_page(raw.decode("utf-8", errors="replace"), backup_type)
        if files is None:
            raise CraftyError(
                502, "BACKUP_LIST_UNAVAILABLE", "O Crafty devolveu uma página de backups em formato não reconhecido."
            )
        return files

    async def open_backup_download(
        self, token: str, server_id: str, backup_id: str, filename: str
    ) -> tuple[httpx.AsyncClient, httpx.Response]:
        """Abre o download em stream. Quem chama precisa fechar a resposta e o cliente."""
        path = f"/api/v2/servers/{server_id}/backups/backup/{backup_id}/download/{quote(filename, safe='')}"
        client = self._client(token=token, timeout=30.0)
        try:
            resp = await client.send(client.build_request("GET", path), stream=True)
        except httpx.HTTPError as exc:
            await client.aclose()
            raise CraftyError(503, "CRAFTY_UNREACHABLE", f"Não foi possível conectar ao Crafty ({type(exc).__name__}).") from exc
        content_type = resp.headers.get("content-type", "").lower()
        if 300 <= resp.status_code < 400:
            location = resp.headers.get("location", "")
            await resp.aclose()
            await client.aclose()
            if "login" in location:
                raise CraftyError(401, "INVALID_TOKEN", "Sessão do Crafty inválida.")
            raise CraftyError(403, "NOT_AUTHORIZED", "Sem permissão para baixar o arquivo de backup.")
        if "text/html" in content_type:
            await resp.aclose()
            await client.aclose()
            raise CraftyError(502, "INVALID_CRAFTY_RESPONSE", "Resposta HTML inesperada do Crafty ao baixar o backup.")
        if resp.status_code >= 400 or "application/json" in content_type:
            raw = b""
            try:
                async for chunk in resp.aiter_bytes():
                    raw += chunk
                    if len(raw) > 65536:
                        break
            except httpx.HTTPError:
                raw = b""
            finally:
                await resp.aclose()
                await client.aclose()
            try:
                body = json.loads(raw)
            except ValueError:
                body = {}
            if not isinstance(body, dict):
                body = {}
            if resp.status_code >= 400 or body.get("status") == "error":
                raise error_for_response(resp.status_code, body)
            raise CraftyError(502, "INVALID_CRAFTY_RESPONSE", "Resposta inesperada do Crafty ao baixar o backup.")
        return client, resp

    async def _bounded_get(
        self,
        token: str | None,
        method: str,
        path: str,
        *,
        max_bytes: int,
        timeout: float = 10.0,
        json_body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, httpx.Headers, bytes]:
        """Le a resposta em stream e aborta com 413 ao passar de max_bytes."""
        too_big = CraftyError(413, "FILE_TOO_LARGE", "Arquivo excede o limite máximo permitido.")
        try:
            async with self._client(token=token, timeout=timeout) as client:
                async with client.stream(method, path, json=json_body, params=params, headers=headers) as resp:
                    declared = resp.headers.get("content-length")
                    if declared and declared.isdigit() and int(declared) > max_bytes:
                        raise too_big
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in resp.aiter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            raise too_big
                        chunks.append(chunk)
                    return resp.status_code, resp.headers, b"".join(chunks)
        except httpx.HTTPError as exc:
            raise CraftyError(503, "CRAFTY_UNREACHABLE", f"Não foi possível conectar ao Crafty ({type(exc).__name__}).") from exc

    async def _request(
        self,
        method: str,
        path: str,
        token: str | None = None,
        json: dict[str, Any] | None = None,
        content: bytes | AsyncIterator[bytes] | None = None,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = 10.0,
        max_bytes: int | None = None,
    ) -> dict[str, Any]:
        if max_bytes is not None:
            status_code, _hdrs, raw = await self._bounded_get(
                token, method, path, max_bytes=max_bytes, timeout=timeout, json_body=json
            )
            try:
                body = _json_loads(raw)
            except ValueError:
                body = {}
            resp = httpx.Response(status_code)
        else:
            try:
                async with self._client(token=token, timeout=timeout) as client:
                    resp = await client.request(
                        method,
                        path,
                        json=json,
                        content=content,
                        params=params,
                        headers=headers,
                    )
            except httpx.HTTPError as exc:
                raise CraftyError(503, "CRAFTY_UNREACHABLE", f"Não foi possível conectar ao Crafty ({type(exc).__name__}).") from exc

            try:
                body = resp.json()
            except ValueError:
                body = {}
        if not isinstance(body, dict):
            body = {}

        if resp.status_code >= 400 or body.get("status") == "error":
            raise error_for_response(resp.status_code, body)
        return body
