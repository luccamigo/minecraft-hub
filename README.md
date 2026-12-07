# Minecraft Hub

> **Um painel web moderno, rápido e unificado para servidores Minecraft — construído sobre o motor confiável do [Crafty Controller 4](https://craftycontrol.com/).**

![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5.8-3178C6?logo=typescript&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-v4-06B6D4?logo=tailwindcss&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Python_3.12-009688?logo=fastapi&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![Licença MIT](https://img.shields.io/badge/Licen%C3%A7a-MIT-green)

O **Minecraft Hub** oferece uma interface moderna em React + Tailwind e um backend BFF (*Backend-for-Frontend*) em FastAPI que conversa diretamente com a **API v2 e o WebSocket do Crafty Controller 4**. Você mantém toda a estabilidade do Crafty para gerenciar processos Java, mundos, permissões e backups — mas ganha uma experiência mais limpa, responsiva e preparada para gerenciamento integrado de mods/plugins via Modrinth.

---

## Principais recursos

- **Controle e telemetria em tempo real** — ligue, pare e reinicie servidores com métricas ao vivo de CPU, RAM, jogadores online e histórico de uso.
- **Console interativo via WebSocket** — acompanhe logs em tempo real, filtre saídas e envie comandos direto para o `stdin` do servidor.
- **Gerenciador de arquivos seguro** — navegue pelas pastas do servidor, edite `server.properties` e arquivos de texto com validação anti-*path traversal*, envie, renomeie e baixe arquivos.
- **Gestão completa de backups** — crie, configure, baixe, restaure e remova backups com confirmação explícita.
- **Ciclo de vida de servidores** — crie novos servidores, importe mundos via arquivo `.zip`, clone instâncias e remova servidores com segurança.
- **Administração e paridade avançada** — suporte no BFF para tarefas agendadas, usuários, papéis/permissões, webhooks, métricas do host e logs de auditoria.
- **Base de Mods e Plugins (em evolução)** — persistência SQLite dedicada do Hub, travas por servidor e cliente Modrinth API v2 já integrados no backend.

---

## Instalação rápida (Docker)

Você só precisa de **Docker** e **Docker Compose v2** instalados no computador ou servidor.

O instalador interativo oferece **dois modos**:
1. **Tudo pronto:** sobe o **Crafty Controller 4 + Minecraft Hub** juntos em containers isolados.
2. **Crafty existente:** sobe apenas o **Minecraft Hub** conectado ao seu Crafty Controller 4 atual.

### Linux / macOS / Servidor (Ubuntu, Debian, etc.)

```bash
git clone https://github.com/luccamigo/minecraft-hub.git
cd minecraft-hub
chmod +x install.sh
./install.sh
```

### Windows (PowerShell)

```powershell
git clone https://github.com/luccamigo/minecraft-hub.git
cd minecraft-hub
.\install.ps1
```

### Instalação manual (sem o script)

```bash
cp .env.example .env
# Edite o .env (deixe COMPOSE_PROFILES=crafty para subir tudo junto,
# ou deixe vazio e aponte CRAFTY_BASE_URL para o seu Crafty existente)
docker compose up -d --build
```

### Primeiro acesso

1. Abra **`http://localhost:8080`** (ou a porta escolhida no instalador).
2. Se escolheu o modo **Tudo pronto**, aguarde ~30 segundos na primeira inicialização e consulte o usuário/senha gerados pelo Crafty:
   ```bash
   docker exec minecraft-hub-crafty cat /crafty/app/config/default-creds.txt
   ```
3. Faça login no **Minecraft Hub** com as credenciais do Crafty Controller 4 (as sessões ficam em cookie `HttpOnly` no BFF; nenhuma senha é armazenada no navegador).

---

## Arquitetura

```mermaid
flowchart LR
    Browser["Navegador (Desktop / Mobile)"] --> Web["Nginx + SPA React 19 (apps/web)"]
    Web -->|"/api/* (HTTP + WebSocket)"| Api["FastAPI BFF (apps/api)"]
    Api -->|"API v2 + WebSocket"| Crafty["Crafty Controller 4"]
    Api -->|"Metadados & Locks"| DB[("SQLite local")]
    Api -->|"Busca & Versões"| Modrinth["Modrinth API v2"]
```

- **`apps/web`** — SPA em React 19, TypeScript, Tailwind CSS v4 e Vite. Em Docker, é servida por Nginx fazendo proxy transparente de `/api/` (HTTP + WebSocket) para o backend na mesma origem.
- **`apps/api`** — BFF em Python 3.12 + FastAPI. Centraliza autenticação, sessão em cookie `HttpOnly`, proteção CSRF, limites de upload, anti-SSRF, anti-*path traversal* e integração com Crafty e Modrinth.
- **Crafty Controller 4** — motor oficial de servidores Minecraft (embutido no Compose via perfil `crafty` ou conectado externamente).

---

## Desenvolvimento local

Se quiser rodar API e Frontend fora do Docker para desenvolver:

```bash
# 1. Subir um Crafty 4 isolado de desenvolvimento (opcional)
docker compose -f docker/docker-compose.dev.yml up -d

# 2. Backend (FastAPI)
cd apps/api
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 18080

# 3. Frontend (React + Vite) em outro terminal
cd apps/web
npm ci
npm run dev
```

### Rodando os testes

```bash
# Testes do backend (pytest)
cd apps/api && pytest

# Testes e checagem de tipos do frontend (vitest + tsc)
cd apps/web && npm run typecheck && npm test
```

---

## Segurança

- Por padrão, o instalador publica o painel apenas em `127.0.0.1`. Em servidor, prefira expor atrás de **Tailscale**, VPN ou reverse proxy HTTPS (ativando `HUB_COOKIE_SECURE=true` no `.env`).
- Nunca faça commit do seu `.env` real.
- O container da API roda com usuário não-root (`mchub`) e sem acesso ao Docker socket do host.
- Detalhes completos do modelo de ameaças em [docs/SECURITY.md](docs/SECURITY.md).

---

## Documentação e estado do projeto

| Fase | Escopo | Estado |
|---|---|---|
| **Fase 0** | Arquitetura, auditoria do Crafty 4.9.0 e [ADR-001](docs/DECISIONS/ADR-001-arquitetura-crafty.md) | Concluída |
| **Fase 1** | Base BFF FastAPI + SPA React + ciclo inicial de servidores | Concluída |
| **Fase 2** | Métricas em tempo real, console WebSocket, arquivos, backups, ciclo de vida e admin | Concluída no BFF e telas principais |
| **Fase 3** | Gerenciador de Mods e Plugins via Modrinth API v2 | Fundação no backend pronta; UI em desenvolvimento |
| **Fase 4** | Detector de Loaders e importação de Modpacks (`.mrpack`) | Planejada |
| **Fase 5** | Integração assistida `playit.gg` e hardening final | Planejada |

Guias técnicos em `docs/`:
- [Arquitetura](docs/ARCHITECTURE.md) · [ADR-001 (BFF vs. Fork)](docs/DECISIONS/ADR-001-arquitetura-crafty.md)
- [Matriz de Paridade com o Crafty](docs/CRAFTY_PARITY.md) · [Integrações](docs/INTEGRATIONS.md)
- [Gestão de Mods e Loaders](docs/MOD_MANAGEMENT.md) · [Segurança](docs/SECURITY.md)
- [Implantação](docs/DEPLOYMENT.md) · [Estratégia de Testes](docs/TESTING.md) · [Roadmap](docs/ROADMAP.md)

---

---

## Servidor MCP (opcional)

Assistentes de IA podem operar o Hub (listar servidores, ver logs/status, enviar comando, ligar/desligar/reiniciar, rodar backup) por um servidor MCP em `http://<host>:<HUB_PORT>/mcp`, protegido por `HUB_MCP_TOKEN` e agindo pelas permissões de um usuário restrito do Crafty. Ative com `COMPOSE_PROFILES=...,mcp` e as variáveis `HUB_MCP_*` do `.env.example`. Passo a passo: [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md#6-servidor-mcp-assistentes-de-ia-operando-o-hub). Testes: `cd apps/mcp && pytest`.

---

## Licença

Distribuído sob a licença **MIT**. Veja [LICENSE](LICENSE) para mais detalhes.
