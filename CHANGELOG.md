# Changelog

Todas as alterações notáveis deste projeto serão documentadas neste arquivo.

O formato é baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

---

## [Unreleased]

### Adicionado (Fase 1 — Fundação Funcional · Commit `2412243`)
- **Infraestrutura e Ambiente Local:**
  - Ambiente de desenvolvimento local isolado via Docker Compose (`docker/docker-compose.dev.yml`) com Crafty Controller 4.9.0 e volumes descartáveis (`RNF-ISO-02`).
  - Configuração de proxy de desenvolvimento no Vite (`apps/web/vite.config.ts`) direcionando `/api` para a porta padrão `18080` do BFF FastAPI.
- **Backend FastAPI (`apps/api`):**
  - Autenticação com sessão segura baseada em cookie `HttpOnly` (`mchub_session`), proteção CSRF (`X-CSRF-Token`), rate limit no login e proxy seguro de credenciais para a API v2 do Crafty sem expor tokens ao frontend (`RF-SRV-01`, `RNF-SEG-01`).
  - Endpoints `/api/health`, `/api/auth/login`, `/api/auth/logout` e `/api/auth/me`.
  - Endpoints de listagem `/api/servers` com normalização da resposta em lista de `/api/v2/servers/status` do Crafty 4.9.0, preenchimento de `runtime.running` e normalização de sentinelas `"False"`/`"None"`.
  - Endpoints `/api/servers/{id}` e `/api/servers/{id}/action/{action}` (`start_server`, `stop_server`, `restart_server`) com validação de UUID, propagação de logs estruturados e retorno de HTTP `403` quando o papel não possui permissão no Crafty (`RF-SRV-02`, `RF-SRV-03`, `RNF-SEG-02`).
- **Frontend SPA React (`apps/web`):**
  - Scaffold React 19 + TypeScript + Tailwind CSS com tema escuro e layout responsivo (desktop e mobile).
  - Tela de login com validação de formulário, exibição de erro genérico em caso de credenciais inválidas (401) e proteção contra submissão duplicada.
  - Sidebar com seletor de servidores dinâmico, exibindo status real sincronizado (`Parado` / `Online`) sem estados indefinidos.
  - Painel de controle de servidor (`ServerPanel`) com métricas básicas, status em tempo real, botão de inicialização e modal de confirmação para ações de parada.
  - Tratamento de erro HTTP 403 sem perda de sessão autenticada.
  - Ícone `/favicon.ico` para evitar erros 404 de navegação.
- **Testes e Aceite Ponta a Ponta:**
  - Suíte de testes unitários e de integração no backend (`pytest`) e frontend (`vitest`).
  - Aceite ponta a ponta com Crafty 4.9.0 real em Docker e Chromium automatizado (`playwright-cli`), aprovado sem mocks pela Harley (`Shared/equipe/entregas/minecraft-hub-fase1-harley/relatorio-aceite-fase1.md`), validando login, cookies, listagem, ciclo de vida (`start_server`/`stop_server`), RBAC (403 para perfil somente leitura) e logout.

### Adicionado (Fase 0 — Documentação e Planejamento Arquitetural)
- Estrutura inicial do repositório (`apps/api`, `apps/web`, `docker`, `docs/`, `docs/DECISIONS`).
- `.gitignore` inicial configurado para Node/TypeScript, Python, Docker e IDEs.
- `docs/DECISIONS/ADR-001-arquitetura-crafty.md`: decisão arquitetural formal fundamentada na auditoria do Crafty v4.9.0, optando pela Abordagem B (Nova interface SPA React/TS + Backend FastAPI BFF sobre API v2 e WebSocket do Crafty).
- `docs/ARCHITECTURE.md`: especificação técnica dos serviços, isolamento por `server_id`, fluxo de autenticação e contratos da Fase 1.
- `docs/CRAFTY_PARITY.md`: inventário da API v2 do Crafty 4 e mapeamento de paridade funcional planejada.
- `docs/INTEGRATIONS.md`: detalhamento dos protocolos e endpoints de integração upstream (Crafty Controller, Modrinth API v2, playit.gg).
- `docs/MOD_MANAGEMENT.md`: diretrizes de segurança, compatibilidade de loaders, dependências e backup prévio obrigatório para gerenciamento de mods e modpacks.
- `docs/TESTING.md`: diretrizes de testes unitários, testes com mock do Crafty, cobertura mínima e validação de segurança.
- `README.md`: apresentação geral, justificativa, stack tecnológica, links para documentação e status real do projeto.
- `AGENTS.md`: regras de governança, limites de autonomia (proibição estrita de acesso a produção, SSH, push e merge), padrões de código e critérios de conclusão para agentes de IA.
