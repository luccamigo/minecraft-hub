# Integrações Externas — Minecraft Hub

Estado: **Fase 0**. Separação explícita entre o que foi verificado em fonte oficial e o que ainda não foi testado em execução real.

## 1. Crafty Controller 4 (verificado em código-fonte `v4.9.0`)
- **Fonte:** `https://gitlab.com/crafty-controller/crafty-4` (tag `v4.9.0`, GPL-3.0) e `https://docs.craftycontrol.com/`.
- **Mecanismos verificados no código:**
  - REST API v2 (`/api/v2/*`) com autenticação Bearer/cookie e schemas JSON (`/api/v2/jsonschema`).
  - WebSocket (`/ws`, `websocket_handler.py`) autenticado por cookie `token`.
- **Não testado ainda:** execução real contra container local de teste (será validado na Fase 1).

## 2. Modrinth API v2 (verificado em documentação oficial)
- **Fonte:** `https://docs.modrinth.com/api/`.
- **Endpoints previstos:**
  - `GET /v2/search` (busca com facets de versão, loader e `server_side`).
  - `GET /v2/project/{id}/version` (versões compatíveis e dependências).
  - `POST /v2/version_files` (identificação em lote por hash `sha512`/`sha1`).
  - Especificação `.mrpack` (`modrinth.index.json` com hashes obrigatórios e objeto `env`).
- **Boas práticas obrigatórias:** enviar `User-Agent` identificando o projeto conforme política do Modrinth e respeitar rate limits.
- **Não testado ainda:** chamadas reais via BFF (Fase 3).

## 3. playit.gg (hipótese / a investigar na Fase 5)
- **Escopo inicial:** somente leitura ou associação manual assistida entre túnel e servidor no Hub.
- **Restrições:** nunca recriar túneis existentes automaticamente; nunca alterar portas/rede sem autorização; nunca tratar o túnel Minecraft como túnel do painel administrativo.
- **Não verificado:** se há API oficial suportada para listar túneis sem scraping ou se o mapeamento inicial será por configuração assistida/arquivo de status do agente playit.

## 4. CurseForge (futuro — fora do MVP imediato)
- Avaliar somente após Modrinth estável, respeitando API key oficial, termos de licenciamento e flag de distribuição de terceiros. Proibido scraping.

## 5. Sincronização de mods para jogadores (hipótese — Fase 5)
- Avaliar **AutoModpack** ou alternativa compatível por loader como recurso opcional, sem presumir compatibilidade universal nem instalar programas nos computadores dos jogadores.

## 6. Servidor MCP (assistentes de IA operando o Hub)

O Hub inclui um servidor [MCP](https://modelcontextprotocol.io) opcional (`apps/mcp`, Python + SDK oficial `mcp`/FastMCP, transporte *streamable HTTP*). Ele roda no mesmo Compose (perfil `mcp`) e **chama o BFF (`http://api:8080`), nunca o Crafty**, então herda permissões e auditoria do usuário configurado.

**Ferramentas da v1:** `list_servers`, `get_server` (detalhe + métricas), `get_logs` (últimas N linhas), `send_command` (stdin do console), `start_server`, `stop_server`, `restart_server`, `list_backups`, `create_backup` (executa um backup existente). Não existem ferramentas para apagar servidor, restaurar backup, mexer em arquivos, usuários ou configuração.

### Ativar
1. Gere o token de entrada (guarde-o como senha): `openssl rand -hex 32` (PowerShell: `-join ((1..32) | % { '{0:x2}' -f (Get-Random -Max 256) })`).
2. No Crafty, crie o usuário `mcp-bot` **sem superusuário**, com um papel restrito: no papel, dê acesso apenas aos servidores desejados e somente as permissões necessárias ao uso (console/comandos, logs e backup; ligar/desligar/reiniciar exigem a permissão de comandos do servidor no Crafty). Confira os nomes exatos na tela de papéis do seu Crafty.
   > **Atenção:** no Crafty 4.9 a permissão Backup é única: quem a tem também pode restaurar e apagar backups (verificado no contrato usado pelo BFF; não testado em Crafty real). Por isso o Hub **restringe a conta do MCP no próprio BFF**: variável HUB_RESTRICTED_USERS (o Compose preenche com HUB_MCP_USERNAME). Essa conta só passa em uma allowlist de rotas (listar/ver servidor, stats, logs, listar backups, stdin, ligar/desligar/reiniciar e executar backup); restaurar/apagar backup, arquivos, usuários, papéis, config e criar/clonar/apagar servidor devolvem 403 sem tocar no Crafty. Usuários normais não são afetados. Use um usuário dedicado ao MCP, nunca um administrador. Sem a permissão, o BFF devolve 403 e a ferramenta falha de forma clara.
3. No `.env`: `COMPOSE_PROFILES=crafty,mcp`, `HUB_MCP_TOKEN=<token>`, `HUB_MCP_USERNAME=mcp-bot`, `HUB_MCP_PASSWORD=<senha do mcp-bot>`. Sem `HUB_MCP_TOKEN` (mínimo 16 caracteres) o serviço recusa subir.
4. `docker compose up -d --build`. O nginx do Hub publica o MCP em `http://<host>:<HUB_PORT>/mcp`. **HTTPS:** o nginx do Hub fala só HTTP. Antes de usar o token real fora do localhost, publique o Hub atrás de um proxy reverso com TLS (Caddy, Traefik, Cloudflare Tunnel ou Tailscale Serve), repasse Authorization sem alterar, desligue buffering em /mcp e mantenha HUB_BIND=127.0.0.1 para que a porta HTTP não fique exposta. Sem TLS, o bearer e o conteúdo trafegam em texto puro. O trecho MCP→API é interno à rede Docker (http://api:8080).

### Registrar num cliente
Qualquer cliente MCP com HTTP streamable, enviando `Authorization: Bearer <HUB_MCP_TOKEN>`:

```bash
# Claude Code
claude mcp add --transport http minecraft-hub http://<host>:8080/mcp --header "Authorization: Bearer <HUB_MCP_TOKEN>"
```

```json
{ "mcpServers": { "minecraft-hub": { "type": "http", "url": "http://<host>:8080/mcp", "headers": { "Authorization": "Bearer <HUB_MCP_TOKEN>" } } } }
```

O MCP faz login no BFF com `HUB_MCP_USERNAME`/`HUB_MCP_PASSWORD`, guarda cookie e cabeçalho CSRF como o front-end e refaz o login ao receber 401. Segredos não vão para logs nem para respostas. Para revogar, troque `HUB_MCP_TOKEN` e reinicie o serviço `mcp`.