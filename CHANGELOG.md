# Changelog

Todas as alterações notáveis deste projeto serão documentadas neste arquivo.

O formato é baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

---

## [Unreleased]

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
