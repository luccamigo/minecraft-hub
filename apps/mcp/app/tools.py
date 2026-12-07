"""Ferramentas MCP da v1. Cada uma chama uma rota existente do BFF (nenhuma rota nova)."""

from __future__ import annotations

import uuid
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

from .hub_client import HubClient, HubError


def _uuid(value: str, label: str) -> str:
    try:
        if str(uuid.UUID(value)) == value.lower():
            return value.lower()
    except (ValueError, AttributeError):
        pass
    raise ToolError(f"{label} inválido (esperado UUID).")


async def _call(hub: HubClient, method: str, path: str, **kw: Any) -> Any:
    try:
        return await hub.request(method, path, **kw)
    except HubError as exc:
        raise ToolError(str(exc)) from exc


def build_server(hub: HubClient) -> FastMCP:
    mcp = FastMCP(
        "minecraft-hub",
        host="0.0.0.0",
        stateless_http=True,
        json_response=True,
        # Atrás do nginx o Host varia; a defesa é o bearer obrigatório.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    @mcp.tool()
    async def list_servers() -> Any:
        """Lista os servidores Minecraft que o usuário do MCP pode ver."""
        return await _call(hub, "GET", "/api/servers")

    @mcp.tool()
    async def get_server(server_id: str) -> Any:
        """Detalhes e métricas (status, jogadores, CPU/RAM) de um servidor."""
        sid = _uuid(server_id, "server_id")
        detail = await _call(hub, "GET", f"/api/servers/{sid}")
        try:
            stats = (await hub.request("GET", f"/api/servers/{sid}/stats")).get("stats")
            stats_error = None
        except HubError as exc:
            stats, stats_error = None, str(exc)
        return {"server": detail, "stats": stats, "stats_error": stats_error}

    @mcp.tool()
    async def get_logs(server_id: str, lines: int = 100) -> Any:
        """Últimas N linhas do log do servidor (1 a 500)."""
        sid = _uuid(server_id, "server_id")
        n = max(1, min(int(lines), 500))
        data = await _call(hub, "GET", f"/api/servers/{sid}/logs")
        logs = data.get("logs", []) if isinstance(data, dict) else []
        if isinstance(logs, str):
            logs = logs.splitlines()
        return {"server_id": sid, "lines": [str(x) for x in logs][-n:]}

    @mcp.tool()
    async def send_command(server_id: str, command: str) -> Any:
        """Envia um comando ao console (stdin) do servidor, sem a barra inicial."""
        sid = _uuid(server_id, "server_id")
        if not command.strip() or len(command) > 2048 or any(ord(c) < 32 or ord(c) == 0x7F for c in command):
            raise ToolError("Comando vazio, longo demais ou com caracteres de controle.")
        return await _call(hub, "POST", f"/api/servers/{sid}/stdin", json={"command": command})

    async def _power(server_id: str, action: str) -> Any:
        sid = _uuid(server_id, "server_id")
        return await _call(hub, "POST", f"/api/servers/{sid}/action/{action}")

    @mcp.tool()
    async def start_server(server_id: str) -> Any:
        """Liga o servidor."""
        return await _power(server_id, "start_server")

    @mcp.tool()
    async def stop_server(server_id: str) -> Any:
        """Desliga o servidor."""
        return await _power(server_id, "stop_server")

    @mcp.tool()
    async def restart_server(server_id: str) -> Any:
        """Reinicia o servidor."""
        return await _power(server_id, "restart_server")

    @mcp.tool()
    async def list_backups(server_id: str) -> Any:
        """Lista as configurações de backup do servidor."""
        sid = _uuid(server_id, "server_id")
        return await _call(hub, "GET", f"/api/servers/{sid}/backups")

    @mcp.tool()
    async def create_backup(server_id: str, backup_id: str | None = None) -> Any:
        """Executa um backup agora. Sem backup_id, usa a configuração padrão (ou a única existente)."""
        sid = _uuid(server_id, "server_id")
        if backup_id is None:
            configs = (await _call(hub, "GET", f"/api/servers/{sid}/backups")).get("backups", [])
            chosen = next((c for c in configs if c.get("default")), configs[0] if len(configs) == 1 else None)
            if chosen is None:
                raise ToolError("Informe backup_id: não há configuração padrão única. Use list_backups.")
            backup_id = chosen["backup_id"]
        bid = _uuid(backup_id, "backup_id")
        return await _call(hub, "POST", f"/api/servers/{sid}/backups/{bid}/run")

    return mcp
