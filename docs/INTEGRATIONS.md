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
