# Minecraft Hub

Painel web unificado para gerenciamento de servidores Minecraft, integrando o motor do **Crafty Controller 4** com gerenciamento direto de mods, plugins, modpacks e loaders, além de consulta assistida de túneis playit.gg.

> **Estado atual do projeto (Fase 1 concluída — 23/11/2026):**
> A infraestrutura local isolada via Docker Compose, o núcleo do BFF FastAPI (`apps/api`) e o frontend React (`apps/web`) foram implementados e validados ponta a ponta contra o Crafty Controller 4.9.0 real (commit `2412243`). O projeto encontra-se na transição para a **Fase 2** (paridade avançada: métricas em tempo real, console interativo WebSocket, gerenciador de arquivos e backups). Nenhuma funcionalidade está em produção ainda.

---

## Motivação e Objetivos

O proprietário do projeto mantém um servidor Ubuntu Server com instâncias Minecraft operadas pelo Crafty Controller 4 e túneis playit.gg. O objetivo do **Minecraft Hub** é oferecer uma experiência de usuário moderna, rápida e centralizada sem reinventar a roda nem descartar a maturidade do Crafty:

1. **Interface Moderna e Fluida:** SPA em React com navegação focada por servidor selecionado, console em tempo real, métricas e controles imediatos.
2. **Preservação Integral do Crafty:** aproveitamento total do Crafty 4 oficial como motor de execução Java, processos, backups, agendamentos e controle de permissões ([ADR-001](docs/DECISIONS/ADR-001-arquitetura-crafty.md)).
3. **Gestão Integrada de Mods e Loaders:** busca e instalação direta via API Modrinth v2, checagem de compatibilidade/dependências, suporte a modpacks (`.mrpack`) e alternância segura de loaders com backup prévio obrigatório.
4. **Segurança e Isolamento Estrito:** isolamento completo entre o ambiente de desenvolvimento e a instância de produção. Nenhuma operação afeta servidores reais sem autorização explícita.

---

## Stack Tecnológica

- **Frontend:** React, TypeScript, Tailwind CSS, Vite (`apps/web`)
- **Backend BFF (Backend-for-Frontend):** Python, FastAPI, WebSockets, HTTPX, SQLite local para metadados (`apps/api`)
- **Motor de Servidores Minecraft:** Crafty Controller 4 (imagem Docker oficial, comunicação via API v2 e WebSocket autenticado)
- **Infraestrutura e Deploy:** Docker, Docker Compose (Ubuntu Server)
- **Integrações Externas:** Modrinth API v2 (mods/plugins/modpacks), playit.gg API (leitura de túneis)

---

## Estrutura do Repositório

```text
minecraft-hub/
├── .gitignore
├── README.md                  # Este documento (visão geral e status)
├── AGENTS.md                  # Diretrizes e limites estritos para agentes de IA
├── CHANGELOG.md               # Histórico de alterações e marcos do projeto
├── apps/
│   ├── api/                   # Backend FastAPI (BFF + integrações)
│   └── web/                   # Frontend SPA React + Tailwind
├── docker/                    # Arquivos Dockerfile e Docker Compose para ambiente local
└── docs/                      # Documentação técnica detalhada
    ├── ARCHITECTURE.md        # Arquitetura do sistema, fluxos e responsabilidades
    ├── CRAFTY_PARITY.md       # Matriz de paridade de funcionalidades com o Crafty 4
    ├── INTEGRATIONS.md        # Contratos de integração (Crafty, Modrinth, playit.gg)
    ├── MOD_MANAGEMENT.md      # Regras de gestão de mods, loaders e modpacks
    ├── TESTING.md             # Estratégia de testes, mocks e critérios de aceitação
    └── DECISIONS/
        └── ADR-001-arquitetura-crafty.md # Decisão entre Fork vs. BFF
```

*(Nota: o arquivo `DESIGN.md` com o design system e padrões visuais está em elaboração pela equipe de design).*

---

## Documentação Técnica

Consulte a documentação em `docs/` para especificações aprofundadas:

- [Arquitetura Técnica](docs/ARCHITECTURE.md): fluxo entre Navegador, BFF, Crafty e APIs externas.
- [Decisão Arquitetural ADR-001](docs/DECISIONS/ADR-001-arquitetura-crafty.md): comparativo entre Fork e BFF, justificando a escolha da Abordagem B.
- [Matriz de Paridade com o Crafty](docs/CRAFTY_PARITY.md): mapeamento de todas as rotas da API v2 e paridade pretendida.
- [Gerenciamento de Mods e Loaders](docs/MOD_MANAGEMENT.md): validação de `server_side`, resolução de dependências e proteção por backup.
- [Contratos de Integrações](docs/INTEGRATIONS.md): especificações de chamadas HTTP e WebSockets upstream.
- [Estratégia de Testes](docs/TESTING.md): diretrizes para testes unitários, testes com mock do Crafty e validação de segurança.

---

## Estado Real e Próximos Passos

| Fase | Escopo | Estado Atual |
|---|---|---|
| **Fase 0** | Levantamento, auditoria do Crafty v4.9.0, ADR-001 e documentação de base | **Concluída** |
| **Fase 1** | Scaffolding (`apps/api`, `apps/web`), Docker Compose local com Crafty de teste e ciclo de vida inicial de servidores | **Concluída** (commit `2412243`) |
| **Fase 2** | Operações fundamentais do servidor: métricas completas, console interativo via WebSocket, arquivos, backups | **Em andamento** |
| **Fase 3** | Gerenciador de Mods e Plugins via Modrinth API v2 | Planejada |
| **Fase 4** | Gerenciador de Loaders e Modpacks (`.mrpack`) com backup compulsório | Planejada |
| **Fase 5** | Consulta assistida playit.gg e paridade avançada (arquivos, backups, agendamentos) | Planejada |
| **Fase 6** | Homologação, validação de segurança e empacotamento para Ubuntu Server | Planejada |
