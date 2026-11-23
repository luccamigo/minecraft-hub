# Arquitetura Técnica — Minecraft Hub

Estado: **Fase 0 (documentação inicial; implementação ainda não iniciada)**.
Decisão base: [ADR-001](DECISIONS/ADR-001-arquitetura-crafty.md).

## Visão geral

O Minecraft Hub opera como uma aplicação web unificada composta por dois serviços próprios que conversam com o **Crafty Controller 4** (motor de servidores) e APIs externas (**Modrinth**, futuramente **playit.gg** / **CurseForge**):

```mermaid
flowchart LR
    U[Navegador Desktop/Mobile] -->|HTTPS / WSS| W[Frontend React + TS + Tailwind]
    W -->|REST /api/* + WS /ws/*| B[Backend FastAPI BFF]
    B -->|REST /api/v2/* + WS| C[Crafty Controller 4]
    B -->|HTTPS API v2| M[Modrinth API]
    B -->|Leitura/Metadados| DB[(SQLite Hub)]
    C -->|Volumes isolados| S[(Servidores e Backups)]
```

## Módulos e responsabilidades

1. **Frontend (`apps/web` — React, TypeScript, Tailwind CSS, Vite)**
   - Interface única com navegação fixa por servidor.
   - Consome apenas o BFF (`/api/*` e `/ws/*`), nunca fala diretamente com o Crafty ou armazena tokens do Crafty no navegador.
2. **Backend BFF (`apps/api` — Python, FastAPI)**
   - **Proxy/Adaptador Crafty:** traduz chamadas de login, servidores, ações, console, logs, arquivos, backups, tarefas, usuários e permissões para a API v2 e WebSocket do Crafty.
   - **Serviço de Mods e Plugins (Fase 3):** integração com Modrinth API v2, cálculo de hash SHA-512/SHA-1, resolução de dependências obrigatórias/opcionais e verificação `server_side`.
   - **Serviço de Loaders e Modpacks (Fase 4):** detecção de software/versão, pré-verificações, backup prévio obrigatório via Crafty e importação `.mrpack`.
   - **Serviço playit.gg (Fase 5):** leitura/mapeamento assistido de túneis (somente leitura na v1).
   - **Persistência leve (SQLite próprio):** catálogo de metadados de mods/hashes instalados, histórico de operações do Hub e associações de túneis. Não substitui o banco do Crafty nem introduz PostgreSQL.
3. **Crafty Controller 4 (serviço externo/container no Compose)**
   - Fonte de verdade para ciclo de vida dos servidores, processos Java, backups, usuários, papéis e permissões.

## Estratégia de isolamento por servidor

- Todo recurso é endereçado por `server_id` (UUID do Crafty).
- Operações de escrita (instalação/remoção de mods, atualização de loader, restauração) usam trava lógica por `server_id` para impedir concorrência destrutiva no mesmo servidor.
- Caminhos de arquivo são resolvidos e validados contra o diretório raiz do servidor alvo (bloqueio de path traversal).

## Contrato inicial da Fase 1 (BFF ↔ Frontend)

| Endpoint | Método | Objetivo |
|---|---|---|
| `/api/health` | `GET` | Saúde do BFF e conectividade com o Crafty |
| `/api/auth/login` | `POST` | Autentica credenciais no Crafty e abre sessão segura (cookie HttpOnly) |
| `/api/auth/logout` | `POST` | Encerra sessão no BFF |
| `/api/auth/me` | `GET` | Usuário autenticado e permissões |
| `/api/servers` | `GET` | Lista servidores reais registrados no Crafty |
| `/api/servers/{server_id}` | `GET` | Detalhes, status e métricas atuais de um servidor |
| `/api/servers/{server_id}/action/{action}` | `POST` | Executa ação autorizada (`start_server`, `stop_server`, `restart_server`) |

## Limites ainda não verificados

- Versão exata do Crafty, estrutura de volumes e loaders no Ubuntu Server de produção (fora do escopo desta fase 100% local).
- Comportamento do WebSocket do Crafty atrás do proxy FastAPI em carga real (será validado na Fase 1/2).
