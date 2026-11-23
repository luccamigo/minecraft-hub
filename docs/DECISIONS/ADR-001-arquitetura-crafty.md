# ADR-001 — Estratégia de Integração com o Crafty Controller

- **Status:** Aceita (Fase 0 — 23/11/2026)
- **Decisores:** Arquitetura (Batman) com base no Prompt Mestre
- **Referência auditada:** `crafty-controller/crafty-4` tag `v4.9.0` (`ae80dabb77f1592afec6e178c8ce0715fe571b1a`)

## Contexto

O Minecraft Hub precisa preservar as funcionalidades do Crafty Controller em uma interface única moderna (React + TypeScript + Tailwind + Vite) e acrescentar gerenciamento integrado de mods, plugins, loaders, modpacks (`.mrpack`) e consulta de túneis `playit.gg`, rodando em Ubuntu Server via Docker Compose sem colocar em risco a instalação de produção do Crafty.

Avaliamos duas estratégias:
- **Abordagem A — Fork do Crafty 4:** modificar diretamente o código-fonte do Crafty (Python + Tornado + Jinja2 + Peewee/SQLite) para trocar a interface e embutir módulos de mods/loaders.
- **Abordagem B — Nova interface + BFF/camada de integração:** manter o Crafty 4 oficial intacto como motor de servidores e construir o Minecraft Hub (Frontend React/TS/Tailwind + Backend FastAPI BFF) integrando-se à API v2 e ao WebSocket do Crafty, adicionando serviços próprios apenas para o que o Crafty não oferece.

## Evidências coletadas no Crafty v4.9.0

1. **Licença:** GNU GPL v3.0 (`LICENSE`). Um fork distribuído carrega copyleft GPL-3.0 para toda a base derivada.
2. **Cobertura real da API v2 (`app/classes/web/routes/api/api_handlers.py`):** 48+ rotas REST já expõem autenticação (login, passkey, TOTP, API keys), usuários, papéis/permissões, servidores (CRUD, status, stats, histórico, logs, stdin, ações start/stop/restart/kill/clone/eula), gerenciador de arquivos (listar, ler, criar, editar, upload, download, zip/unzip, mover, copiar, deletar), backups (listar, criar, baixar, restaurar, deletar), tarefas agendadas, webhooks e estatísticas do host.
3. **Tempo real (`app/classes/web/websocket_handler.py`):** WebSocket nativo autenticado via cookie `token`, capaz de transmitir console e eventos em tempo real.
4. **Frontend atual do Crafty:** templates Jinja2 acoplados ao servidor Tornado (`app/frontend/templates`, `app/frontend/static`), sem arquitetura SPA React/TS.

## Comparativo

| Critério | Abordagem A (Fork) | Abordagem B (Nova UI + BFF sobre API v2/WS) |
|---|---|---|
| Cobertura funcional | Total (acesso direto ao banco/classes) | Quase total via API v2 + WS; lacunas pontuais tratáveis no BFF |
| Facilidade de atualização do Crafty | Baixa (conflitos contínuos de rebase) | Alta (basta atualizar a imagem oficial do Crafty) |
| Complexidade de manutenção | Alta (manter fork inteiro + UI + mods) | Moderada e modular (só UI + BFF + módulo de mods/loaders) |
| Compatibilidade futura | Frágil a refatorações internas | Estável enquanto API v2 for mantida |
| Segurança e isolamento de produção | Substitui o Crafty atual | Roda ao lado do Crafty; rollback imediato sem perda |
| Esforço de implementação | Alto para acoplar React no Tornado | Menor e incremental (Fase 1 já lista/controla servidores) |
| Performance | Direta em memória | Overhead mínimo em rede Docker local (loopback/bridge) |
| Reutilização de código | Reaproveita tudo, mas acoplado | Reaproveita 100% do motor do Crafty sem duplicar lógica |
| Licenciamento | Copyleft GPL-3.0 no código derivado | Separação limpa via HTTP/WS (Crafty permanece GPL-3.0 intocado) |
| Experiência unificada | Unificada | Unificada (o usuário só acessa o Minecraft Hub) |

## Decisão

Adotar a **Abordagem B (Nova interface React/TS + Backend FastAPI BFF integrando Crafty 4 via API v2 e WebSocket)**.

## Consequências

- **Positivas:** reaproveita 100% do motor maduro do Crafty sem reescrever gerenciamento de processos Java, permissões ou backups; atualizações do Crafty não quebram nosso código; o Crafty de produção permanece intacto como fallback.
- **Cuidados necessários:**
  - O WebSocket do Crafty autentica por cookie `token` (`websocket_handler.py:107`): o BFF FastAPI deve gerenciar a sessão/cookie upstream no servidor e fazer ponte WebSocket segura para o navegador, sem expor tokens do Crafty ao cliente.
  - Operações de arquivo de mods/plugins/loaders devem respeitar os diretórios de cada servidor gerenciado pelo Crafty e usar os backups nativos do Crafty antes de mudanças destrutivas.
  - Se descobrirmos alguma operação administrativa ausente na API v2 durante a matriz de paridade, documentaremos a lacuna antes de decidir qualquer complemento.
