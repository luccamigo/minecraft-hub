# Roadmap e Backlog Priorizado — Minecraft Hub

- **Estado atual:** **Fase 1 concluída** (commit `2412243`, validada ponta a ponta contra Crafty 4.9.0 real); **Fase 2 em andamento**.
- **Alinhamento:** [ADR-001](DECISIONS/ADR-001-arquitetura-crafty.md), [PROJECT_SCOPE.md](PROJECT_SCOPE.md) e [REQUIREMENTS.md](REQUIREMENTS.md).
- **Regra de progresso:** nenhuma tarefa muda para `concluído` sem evidência verificável; itens de código só avançam após revisão de código, segurança quando aplicável e validação.

---

## Visão geral das fases

| Fase | Nome | Foco principal | Estado |
|---|---|---|---|
| **Fase 0** | Investigação e documentação | Auditoria Crafty/Modrinth, ADR-001, visão, escopo, requisitos, docs obrigatórios e backlog | `concluído` |
| **Fase 1** | Fundação funcional | Docker Compose de teste, estrutura BFF + Web, login, listagem/seleção real e 1ª ação autorizada | `concluído` |
| **Fase 2** | Interface unificada (Paridade Crafty) | Dashboard, console WS, arquivos, configs, backups e demais itens de `CRAFTY_PARITY.md` | `em andamento` |
| **Fase 3** | Gerenciador de mods e plugins | Modrinth API v2, detecção, hash, dependências, instalação segura, atualização e remoção | `pendente` |
| **Fase 4** | Loaders e modpacks | Gestão dos 7 loaders com pré-check/backup e importação `.mrpack` com recuperação | `pendente` |
| **Fase 5** | Integrações, hardening e prontidão | `playit.gg` (leitura/assistido), avaliação AutoModpack, E2E, segurança, deploy e rollback | `pendente` |

---

## Fase 0 — Investigação e documentação

**Entregável:** especificação documentada, decisão arquitetural justificada e repositório preparado para iniciar a Fase 1.

| ID | Tarefa concreta | Dependências | Dono | Apoio / Revisão | Critério de aceitação testável | Estado |
|---|---|---|---|---|---|---|
| `F0-01` | Auditar `crafty-4` (`v4.9.0`), comparar Abordagem A vs. B e registrar `ADR-001` e `ARCHITECTURE.md` | — | Arquitetura | — | `docs/DECISIONS/ADR-001-arquitetura-crafty.md` e `docs/ARCHITECTURE.md` presentes no repo com fontes reais (`v4.9.0`) e diagrama Mermaid | `concluído` |
| `F0-02` | Criar matriz inicial `CRAFTY_PARITY.md`, `INTEGRATIONS.md`, `MOD_MANAGEMENT.md` e `TESTING.md` | `F0-01` | Arquitetura | — | Os 4 arquivos presentes em `docs/` distinguindo fatos verificados de itens não testados | `concluído` |
| `F0-03` | Escrever `PROJECT_VISION.md`, `PROJECT_SCOPE.md`, `REQUIREMENTS.md` e `ROADMAP.md` | `F0-01`, `F0-02` | Produto | Arquitetura | Os 4 documentos presentes em `docs/`, fiéis à Fase 0, com requisitos rastreáveis (`Dado/Quando/Então`) e decisões abertas listadas | `concluído` |
| `F0-04` | Escrever `docs/SECURITY.md` (modelo de ameaças, segredos, RBAC, path traversal, containers) | `F0-01`, `F0-03` | Segurança | Arquitetura | `docs/SECURITY.md` cobre todas as restrições de segurança do Segurança e requisitos `RNF-SEG-*` | `concluído` |
| `F0-05` | Escrever `docs/DEPLOYMENT.md` (rascunho inicial Docker Compose Ubuntu, volumes, env, rollback) | `F0-01`, `F0-04` | DevOps | Arquitetura | `docs/DEPLOYMENT.md` documenta estrutura isolada de teste e pré-requisitos de futura produção sem presumir dados não verificados | `concluído` |
| `F0-06` | Criar `README.md`, `AGENTS.md` e `CHANGELOG.md` na raiz do repositório | `F0-03`–`F0-05` | Documentação | Arquitetura | Os 3 arquivos presentes na raiz refletindo exclusivamente o estado real do repositório | `concluído` |
| `F0-07` | Definir identidade visual, navegação por servidor e wireframes/estados da Fase 1–2 (`DESIGN.md`) | `F0-03` | UX/Design | Produto | Especificação cobrindo tema escuro, desktop + mobile, estados vazio/erro/carregamento e confirmação de ações perigosas | `concluído` |

**Gate de saída da Fase 0:** concluído (commit `2a05559`).

---

## Fase 1 — Fundação funcional

**Entregável:** primeiro painel funcional conectado a uma instância Crafty de testes em Docker isolado, listando servidores reais e executando a primeira ação administrativa autorizada, sem dados fictícios.

| ID | Tarefa concreta | Dependências | Dono | Apoio / Revisão | Critério de aceitação testável | Estado |
|---|---|---|---|---|---|---|
| `F1-01` | Criar `docker/docker-compose.dev.yml` com Crafty 4 isolado (volumes descartáveis), BFF FastAPI, Frontend Vite e health checks (sem `docker.sock`, não-root nos serviços próprios) | `F0-05` | DevOps | Segurança | `docker compose up` sobe Crafty + BFF + Web limpos; recriar containers preserva volumes de teste (`RNF-ISO-02`); `/api/health` responde `200` | `concluído` |
| `F1-02` | Implementar núcleo do BFF FastAPI (`apps/api`): `/api/health`, `/api/auth/login`, `/api/auth/logout`, `/api/auth/me` com sessão `HttpOnly` e proxy de credenciais ao Crafty | `F1-01` | Backend | Code Review, Segurança | Login válido abre sessão `HttpOnly` sem expor token Crafty; credencial inválida retorna `401`; logout invalida sessão (`RF-SRV-01`, `RNF-SEG-01`) | `concluído` |
| `F1-03` | Implementar endpoints `/api/servers`, `/api/servers/{id}` e `/api/servers/{id}/action/{action}` (start/stop/restart) respeitando RBAC do Crafty + logs estruturados | `F1-02` | Backend | Code Review, Segurança | Lista servidores reais do Crafty de teste, executa ação autorizada e bloqueia usuário sem permissão com `403` (`RF-SRV-02`, `RF-SRV-03`, `RNF-SEG-02`) | `concluído` |
| `F1-04` | Implementar casca do Frontend React/TS/Tailwind/Vite (`apps/web`): tela de login, layout com seletor de servidor sempre visível, dashboard inicial com status real e botões iniciar/parar/reiniciar | `F0-07`, `F1-02`, `F1-03` | Frontend | UX/Design, Code Review | Usuário autentica, seleciona servidor real, vê status atualizado e executa ação com feedback visual em desktop e mobile (`RNF-USA-01`) | `concluído` |
| `F1-05` | Criar suítes automatizadas da Fase 1 (pytest unitário/integração + Vitest) e validar ponta a ponta no Crafty de teste | `F1-03`, `F1-04` | QA | Backend, Frontend | Todos os testes da Fase 1 passam com evidência registrada; `CP-01`, `CP-02` e parte de `CP-05` atualizados em `CRAFTY_PARITY.md` | `concluído` |

**Gate de saída da Fase 1:** concluído e aprovado no commit `2412243`. Aceite ponta a ponta validado com Crafty 4.9.0 real em ambiente isolado.

---

## Fase 2 — Interface unificada (Paridade Crafty)

**Entregável:** interface progressivamente equivalente ao Crafty v4.9.0, seguindo `docs/CRAFTY_PARITY.md`.

| ID | Tarefa concreta | Dependências | Dono | Apoio / Revisão | Critério de aceitação testável | Estado |
|---|---|---|---|---|---|---|
| `F2-01` | Dashboard de servidor completo: métricas CPU/RAM, histórico e lista de jogadores (`CP-03`) | `F1-05` | Backend + Frontend | UX/Design, Code Review | Dados de `/stats` e `/history` refletidos corretamente na UI, incluindo estado offline (`RF-SRV-04`) | `em andamento` |
| `F2-02` | Ponte WebSocket no BFF + aba de console interativo em tempo real e envio de comandos (`CP-06`) | `F1-05` | Backend + Frontend | Code Review, Segurança | Stream de logs ao vivo funciona sem expor cookie do Crafty ao navegador; comando enviado chega ao `stdin`; usuário sem permissão recebe `403` (`RF-SRV-05`) | `em andamento` |
| `F2-03` | Gerenciador de arquivos e editor de configurações (`server.properties`, parâmetros Java) com proteção anti path traversal (`CP-07`, `CP-08`) | `F1-05` | Backend + Frontend | Code Review, Segurança | CRUD/upload/download/zip funcionam dentro da pasta do servidor; `../` e caminhos externos retornam `400`/`403` (`RF-SRV-06`, `RNF-SEG-03`) | `pendente` |
| `F2-04` | Gestão de backups (listar, configurar, criar, baixar, restaurar, excluir) com progresso e confirmação (`CP-09`) | `F1-05` | Backend + Frontend | Code Review, QA | Backup criado e restaurado com sucesso comprovado em servidor descartável; erro na restauração não anuncia sucesso (`RF-SRV-07`, `RNF-CON-02`) | `pendente` |
| `F2-05` | Criação, importação, clonagem e remoção de servidores com confirmação reforçada (`CP-04`) | `F2-01` | Backend + Frontend | Code Review | Criar/clonar/remover servidor descartável funciona e bloqueia não autorizados (`RF-SRV-08`) | `pendente` |
| `F2-06` | Tarefas agendadas, usuários/papéis/permissões, webhooks, host stats/logs e perfil público (`CP-10` a `CP-14`) | `F2-01` | Backend + Frontend | Code Review, Segurança | Operações administrativas respeitam RBAC (testes positivos e negativos `403`) (`RF-SRV-09`) | `pendente` |
| `F2-07` | Regressão E2E da Fase 2 (desktop e mobile) e atualização da `CRAFTY_PARITY.md` | `F2-01`–`F2-06` | QA | UX/Design, Documentação | Itens `CP-01` a `CP-14` validados com evidência ou lacuna formalmente documentada | `pendente` |

**Gate de saída da Fase 2:** paridade prioritária (`CP-01`–`CP-09`) 100% validada e demais itens (`CP-10`–`CP-14`) validados ou com exceção aprovada pelo mantenedor.

---

## Fase 3 — Gerenciador de mods e plugins (Fecha o MVP)

**Entregável:** instalar, listar por hash, atualizar e remover mods e plugins compatíveis em servidores descartáveis com isolamento comprovado.

| ID | Tarefa concreta | Dependências | Dono | Apoio / Revisão | Critério de aceitação testável | Estado |
|---|---|---|---|---|---|---|
| `F3-01` | Persistência SQLite do Hub (inventário de metadados/hashes, histórico de operações e trava lógica por `server_id`) | `F1-05` | Backend | Code Review | Operações simultâneas no mesmo `server_id` retornam `409`; dados persistem ao recriar container (`RNF-SEG-04`, `RNF-ISO-02`) | `pendente` |
| `F3-02` | Cliente Modrinth API v2 no BFF (`search`, `versions`, `version_files` por hash `SHA-512`/`SHA-1`) com `User-Agent` e validação de domínio/hash | `F3-01` | Backend | Code Review, Segurança | Busca aplica filtros de versão/loader/`server_side`; `server_side: unsupported` retorna `422`; hash inválido ou domínio não oficial aborta download (`RF-MOD-01`, `RF-MOD-02`, `RF-MOD-04`) | `pendente` |
| `F3-03` | Resolvedor de dependências (`required`, `optional`, `incompatible`), instalação atômica, atualização e remoção de mods + detecção de arquivos manuais | `F3-02` | Backend | Code Review | Dependências obrigatórias incluídas no plano, opcionais alertadas, incompatíveis bloqueadas; arquivo sem hash no Modrinth marcado como `origem manual / não verificada` (`RF-MOD-03`, `RF-MOD-05`) | `pendente` |
| `F3-04` | Fluxo dedicado de plugins (`plugins/`) para Paper, Purpur e Spigot, separado de mods | `F3-02`, `F3-03` | Backend | Code Review | Plugin instalado em servidor Paper/Purpur; bloqueado instalar mod Fabric/Forge em `plugins/` e vice-versa (`RF-PLG-01`) | `pendente` |
| `F3-05` | Interface de Mods e Plugins (busca, filtros, plano de dependências, progresso, inventário, atualizações, histórico e confirmação de remoção) | `F0-07`, `F3-03`, `F3-04` | Frontend | UX/Design, Code Review | Fluxo completo executável em poucos cliques, com progresso em tempo real e alertas de risco claros (`RNF-USA-03`) | `pendente` |
| `F3-06` | Validação de isolamento (servidor A vs. B), segurança de download e E2E do MVP | `F3-05` | QA | Segurança, Documentação | Instalar/atualizar/remover mod no servidor A mantém 100% dos hashes do servidor B inalterados (`RNF-ISO-01`); suíte de segurança aprovada | `pendente` |

**Gate de saída da Fase 3 (Marco MVP):** fluxo completo de paridade prioritária + mods/plugins validado em ambiente isolado; validação do MVP (conforme `D-MH-01`).

---

## Fase 4 — Loaders e modpacks

**Entregável:** fluxo validado de detecção, instalação/atualização nos 7 loaders alvo e importação de modpacks `.mrpack` com pré-verificação e recuperação testada.

| ID | Tarefa concreta | Dependências | Dono | Apoio / Revisão | Critério de aceitação testável | Estado |
|---|---|---|---|---|---|---|
| `F4-01` | Detector de software/loader e versão (`Vanilla`, `Fabric`, `Forge`, `NeoForge`, `Paper`, `Purpur`, `Spigot`) + mapa de requisitos de Java | `F3-01` | Backend | Code Review | Testes comprovam identificação correta dos 7 softwares e marcação `desconhecido / manual` quando ambíguo (`RF-LDR-01`) | `pendente` |
| `F4-02` | Motor de pré-verificação e atualização de loader (servidor parado, Java, varredura de mods incompatíveis, backup obrigatório via Crafty, bloqueio de conversão cruzada) | `F4-01`, `F2-04`, `F3-03` | Backend | Code Review, Segurança | Atualiza loader suportado em servidor descartável; bloqueia se ligado ou sem backup; recusa conversão Forge↔Fabric/NeoForge; falha oferece restauração testada (`RF-LDR-02`, `RF-LDR-03`) | `pendente` |
| `F4-03` | Parser e importador `.mrpack` (`modrinth.index.json`, `env.server`, anti path traversal, validação de hashes, progresso e relatório de falhas) | `F4-01`, `F4-02`, `F3-02` | Backend | Code Review, Segurança | Importa `.mrpack` válido em servidor descartável; ignora `env.server == unsupported`; bloqueia path traversal no ZIP; falha parcial não declara sucesso e oferece rollback (`RF-MPK-01`) | `pendente` |
| `F4-04` | Interface de Loaders e Importação de Modpacks (pré-check visual, lista de riscos/incompatibilidades, progresso e fluxo de recuperação) | `F4-02`, `F4-03` | Frontend | UX/Design, Code Review | Usuário visualiza riscos e incompatibilidades antes de confirmar e acompanha progresso/erros em tempo real | `pendente` |
| `F4-05` | Testes de recuperação de falha e validação ponta a ponta dos loaders e `.mrpack` | `F4-04` | QA | Segurança | Falha simulada em atualização/importação recuperada com comprovação real do estado restaurado (`RNF-CON-02`) | `pendente` |

**Gate de saída da Fase 4:** loaders suportados e importação `.mrpack` validados com recuperação real comprovada em ambiente descartável.

---

## Fase 5 — Integrações, hardening e prontidão para implantação

**Entregável:** versão v1 candidata à implantação em Ubuntu Server, acompanhada de relatório de segurança, regressão completa e documentação de migração e rollback.

| ID | Tarefa concreta | Dependências | Dono | Apoio / Revisão | Critério de aceitação testável | Estado |
|---|---|---|---|---|---|---|
| `F5-01` | Investigar suporte oficial do `playit.gg` e implementar exibição/associação assistida de endereço externo por servidor (somente leitura na v1) | `F2-01` | Backend + Frontend | Arquitetura, Segurança | Endereço `playit.gg` exibido no servidor correto; nenhum túnel recriado, nenhuma porta alterada e painel admin nunca exposto pelo túnel Minecraft (`RF-PLY-01`) | `pendente` |
| `F5-02` | Avaliar sincronização opcional de mods para jogadores (ex.: AutoModpack) e documentar/implementar o que for comprovadamente seguro | `F4-05` | Arquitetura + Backend | Produto | Relatório de compatibilidade por loader em `docs/INTEGRATIONS.md`; se implementado, respeita `RF-PLY-02` sem instalar nada no PC do jogador | `pendente` |
| `F5-03` | Auditoria final de segurança (OWASP, RBAC, segredos, headers, containers não-root, estratégia de acesso externo `D-MH-02`) | `F4-05`, `F5-01` | Segurança | DevOps, Backend | Relatório em `docs/SECURITY.md` sem achados críticos ou altos em aberto (`RNF-SEG-01`–`06`) | `pendente` |
| `F5-04` | Finalizar `docker-compose.yml` de produção, `docs/DEPLOYMENT.md` (migração, backup, atualização e rollback) e testar subida limpa em Ubuntu/Docker isolado | `F5-03` | DevOps | QA | Subida limpa e rollback testados em ambiente isolado sem tocar na produção (`RNF-IMP-01`, `RNF-IMP-02`) | `pendente` |
| `F5-05` | Suíte completa de regressão (unitário, integração, isolamento, segurança, E2E desktop/mobile) | `F5-01`–`F5-04` | QA | Code Review, UX/Design | Relatório final com todos os critérios da v1 marcados como `comprovado` ou exceção explícita | `pendente` |
| `F5-06` | Revisão final de documentação (`README.md`, `CHANGELOG.md`, `CRAFTY_PARITY.md`, `ROADMAP.md`) e checklist de implantação | `F5-05` | Documentação | Produto, Arquitetura | Todos os documentos 100% fiéis ao código final; checklist de informações necessárias para conectar ao Ubuntu de produção pronto para implantação | `pendente` |

**Gate de saída da Fase 5 (Conclusão v1):** revisão de código, segurança, QA e validação final antes da implantação em produção.

---

## Dependências externas e bloqueios conhecidos

- **Inspeção do servidor Ubuntu de produção:** feita apenas na etapa final de produção (não bloqueia Fases 1 a 4 nem testes isolados da Fase 5).
- **Decisões de produto aprovadas (`D-MH-01` a `D-MH-04`):** registradas formalmente em [PROJECT_SCOPE.md](PROJECT_SCOPE.md#8-decisões-de-produto-registradas-23112026). Nenhuma decisão em aberto bloqueia as Fases 1 a 3.