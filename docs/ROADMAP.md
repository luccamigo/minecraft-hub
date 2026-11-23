# Roadmap e Backlog Priorizado — Minecraft Hub

- **Estado atual:** **Fase 0 em andamento** (documentação e preparação do repositório; nenhuma linha de código de aplicação implementada).
- **Alinhamento:** Prompt Mestre §9, [ADR-001](DECISIONS/ADR-001-arquitetura-crafty.md), [PROJECT_SCOPE.md](PROJECT_SCOPE.md), [REQUIREMENTS.md](REQUIREMENTS.md) e papéis da equipe (`Shared/equipe/arquitetura.md`).
- **Regra de progresso:** nenhuma tarefa muda para `concluído` sem evidência verificável; itens de código só avançam após revisão (Duas-Caras), segurança quando aplicável (Charada) e validação (Harley).

---

## Visão geral das fases

| Fase | Nome | Foco principal | Estado |
|---|---|---|---|
| **Fase 0** | Investigação e documentação | Auditoria Crafty/Modrinth, ADR-001, visão, escopo, requisitos, docs obrigatórios e backlog | `em andamento` |
| **Fase 1** | Fundação funcional | Docker Compose de teste, estrutura BFF + Web, login, listagem/seleção real e 1ª ação autorizada | `pendente` |
| **Fase 2** | Interface unificada (Paridade Crafty) | Dashboard, console WS, arquivos, configs, backups e demais itens de `CRAFTY_PARITY.md` | `pendente` |
| **Fase 3** | Gerenciador de mods e plugins | Modrinth API v2, detecção, hash, dependências, instalação segura, atualização e remoção | `pendente` |
| **Fase 4** | Loaders e modpacks | Gestão dos 7 loaders com pré-check/backup e importação `.mrpack` com recuperação | `pendente` |
| **Fase 5** | Integrações, hardening e prontidão | `playit.gg` (leitura/assistido), avaliação AutoModpack, E2E, segurança, deploy e rollback | `pendente` |

---

## Fase 0 — Investigação e documentação

**Entregável:** especificação documentada, decisão arquitetural justificada e repositório preparado para iniciar a Fase 1.

| ID | Tarefa concreta | Dependências | Dono | Apoio / Revisão | Critério de aceitação testável | Estado |
|---|---|---|---|---|---|---|
| `F0-01` | Auditar `crafty-4` (`v4.9.0`), comparar Abordagem A vs. B e registrar `ADR-001` e `ARCHITECTURE.md` | — | Batman | — | `docs/DECISIONS/ADR-001-arquitetura-crafty.md` e `docs/ARCHITECTURE.md` presentes no repo com fontes reais (`v4.9.0`) e diagrama Mermaid | `concluído` |
| `F0-02` | Criar matriz inicial `CRAFTY_PARITY.md`, `INTEGRATIONS.md`, `MOD_MANAGEMENT.md` e `TESTING.md` | `F0-01` | Batman | — | Os 4 arquivos presentes em `docs/` distinguindo fatos verificados de itens não testados | `concluído` |
| `F0-03` | Escrever `PROJECT_VISION.md`, `PROJECT_SCOPE.md`, `REQUIREMENTS.md` e `ROADMAP.md` | `F0-01`, `F0-02` | Ra's | Batman | Os 4 documentos presentes em `docs/`, fiéis à Fase 0, com requisitos rastreáveis (`Dado/Quando/Então`) e decisões abertas listadas | `concluído` (nesta entrega) |
| `F0-04` | Escrever `docs/SECURITY.md` (modelo de ameaças, segredos, RBAC, path traversal, containers) | `F0-01`, `F0-03` | Charada | Batman | `docs/SECURITY.md` cobre todas as restrições de segurança do Prompt §6 e requisitos `RNF-SEG-*` | `pendente` |
| `F0-05` | Escrever `docs/DEPLOYMENT.md` (rascunho inicial Docker Compose Ubuntu, volumes, env, rollback) | `F0-01`, `F0-04` | Alfred | Batman | `docs/DEPLOYMENT.md` documenta estrutura isolada de teste e pré-requisitos de futura produção sem presumir dados não verificados | `pendente` |
| `F0-06` | Criar `README.md`, `AGENTS.md` e `CHANGELOG.md` na raiz do repositório | `F0-03`–`F0-05` | Pinguim | Batman | Os 3 arquivos presentes na raiz refletindo exclusivamente o estado real do repositório | `pendente` |
| `F0-07` | Definir identidade visual, navegação por servidor e wireframes/estados da Fase 1–2 (`DESIGN.md`) | `F0-03` | Selina | Ra's | Especificação cobrindo tema escuro, desktop + mobile, estados vazio/erro/carregamento e confirmação de ações perigosas | `pendente` |

**Gate de saída da Fase 0:** todos os documentos obrigatórios do Prompt §7 criados e consistentes entre si; nenhum código de produção tocado; commit inicial organizado aprovado pelo Batman.

---

## Fase 1 — Fundação funcional

**Entregável:** primeiro painel funcional conectado a uma instância Crafty de testes em Docker isolado, listando servidores reais e executando a primeira ação administrativa autorizada, sem dados fictícios.

| ID | Tarefa concreta | Dependências | Dono | Apoio / Revisão | Critério de aceitação testável | Estado |
|---|---|---|---|---|---|---|
| `F1-01` | Criar `docker/docker-compose.dev.yml` com Crafty 4 isolado (volumes descartáveis), BFF FastAPI, Frontend Vite e health checks (sem `docker.sock`, não-root nos serviços próprios) | `F0-05` | Alfred | Charada | `docker compose up` sobe Crafty + BFF + Web limpos; recriar containers preserva volumes de teste (`RNF-ISO-02`); `/api/health` responde `200` | `pendente` |
| `F1-02` | Implementar núcleo do BFF FastAPI (`apps/api`): `/api/health`, `/api/auth/login`, `/api/auth/logout`, `/api/auth/me` com sessão `HttpOnly` e proxy de credenciais ao Crafty | `F1-01` | Bane | Duas-Caras, Charada | Login válido abre sessão `HttpOnly` sem expor token Crafty; credencial inválida retorna `401`; logout invalida sessão (`RF-SRV-01`, `RNF-SEG-01`) | `pendente` |
| `F1-03` | Implementar endpoints `/api/servers`, `/api/servers/{id}` e `/api/servers/{id}/action/{action}` (start/stop/restart) respeitando RBAC do Crafty + logs estruturados | `F1-02` | Bane | Duas-Caras, Charada | Lista servidores reais do Crafty de teste, executa ação autorizada e bloqueia usuário sem permissão com `403` (`RF-SRV-02`, `RF-SRV-03`, `RNF-SEG-02`) | `pendente` |
| `F1-04` | Implementar casca do Frontend React/TS/Tailwind/Vite (`apps/web`): tela de login, layout com seletor de servidor sempre visível, dashboard inicial com status real e botões iniciar/parar/reiniciar | `F0-07`, `F1-02`, `F1-03` | Hera | Selina, Duas-Caras | Usuário autentica, seleciona servidor real, vê status atualizado e executa ação com feedback visual em desktop e mobile (`RNF-USA-01`) | `pendente` |
| `F1-05` | Criar suítes automatizadas da Fase 1 (pytest unitário/integração + Vitest) e validar ponta a ponta no Crafty de teste | `F1-03`, `F1-04` | Harley | Bane, Hera | Todos os testes da Fase 1 passam com evidência registrada; `CP-01`, `CP-02` e parte de `CP-05` atualizados em `CRAFTY_PARITY.md` | `pendente` |

**Gate de saída da Fase 1:** painel funcional operando contra Crafty de teste real (zero mock disfarçado de dado real), revisão Duas-Caras + Charada (auth/RBAC) + validação Harley aprovadas.

---

## Fase 2 — Interface unificada (Paridade Crafty)

**Entregável:** interface progressivamente equivalente ao Crafty v4.9.0, seguindo `docs/CRAFTY_PARITY.md`.

| ID | Tarefa concreta | Dependências | Dono | Apoio / Revisão | Critério de aceitação testável | Estado |
|---|---|---|---|---|---|---|
| `F2-01` | Dashboard de servidor completo: métricas CPU/RAM, histórico e lista de jogadores (`CP-03`) | `F1-05` | Bane + Hera | Selina, Duas-Caras | Dados de `/stats` e `/history` refletidos corretamente na UI, incluindo estado offline (`RF-SRV-04`) | `pendente` |
| `F2-02` | Ponte WebSocket no BFF + aba de console interativo em tempo real e envio de comandos (`CP-06`) | `F1-05` | Bane + Hera | Duas-Caras, Charada | Stream de logs ao vivo funciona sem expor cookie do Crafty ao navegador; comando enviado chega ao `stdin`; usuário sem permissão recebe `403` (`RF-SRV-05`) | `pendente` |
| `F2-03` | Gerenciador de arquivos e editor de configurações (`server.properties`, parâmetros Java) com proteção anti path traversal (`CP-07`, `CP-08`) | `F1-05` | Bane + Hera | Duas-Caras, Charada | CRUD/upload/download/zip funcionam dentro da pasta do servidor; `../` e caminhos externos retornam `400`/`403` (`RF-SRV-06`, `RNF-SEG-03`) | `pendente` |
| `F2-04` | Gestão de backups (listar, configurar, criar, baixar, restaurar, excluir) com progresso e confirmação (`CP-09`) | `F1-05` | Bane + Hera | Duas-Caras, Harley | Backup criado e restaurado com sucesso comprovado em servidor descartável; erro na restauração não anuncia sucesso (`RF-SRV-07`, `RNF-CON-02`) | `pendente` |
| `F2-05` | Criação, importação, clonagem e remoção de servidores com confirmação reforçada (`CP-04`) | `F2-01` | Bane + Hera | Duas-Caras | Criar/clonar/remover servidor descartável funciona e bloqueia não autorizados (`RF-SRV-08`) | `pendente` |
| `F2-06` | Tarefas agendadas, usuários/papéis/permissões, webhooks, host stats/logs e perfil público (`CP-10` a `CP-14`) | `F2-01` | Bane + Hera | Duas-Caras, Charada | Operações administrativas respeitam RBAC (testes positivos e negativos `403`) (`RF-SRV-09`) | `pendente` |
| `F2-07` | Regressão E2E da Fase 2 (desktop e mobile) e atualização da `CRAFTY_PARITY.md` | `F2-01`–`F2-06` | Harley | Selina, Pinguim | Itens `CP-01` a `CP-14` validados com evidência ou lacuna formalmente documentada | `pendente` |

**Gate de saída da Fase 2:** paridade prioritária (`CP-01`–`CP-09`) 100% validada e demais itens (`CP-10`–`CP-14`) validados ou com exceção aprovada pelo Lucca.

---

## Fase 3 — Gerenciador de mods e plugins (Fecha o MVP)

**Entregável:** instalar, listar por hash, atualizar e remover mods e plugins compatíveis em servidores descartáveis com isolamento comprovado.

| ID | Tarefa concreta | Dependências | Dono | Apoio / Revisão | Critério de aceitação testável | Estado |
|---|---|---|---|---|---|---|
| `F3-01` | Persistência SQLite do Hub (inventário de metadados/hashes, histórico de operações e trava lógica por `server_id`) | `F1-05` | Bane | Duas-Caras | Operações simultâneas no mesmo `server_id` retornam `409`; dados persistem ao recriar container (`RNF-SEG-04`, `RNF-ISO-02`) | `pendente` |
| `F3-02` | Cliente Modrinth API v2 no BFF (`search`, `versions`, `version_files` por hash `SHA-512`/`SHA-1`) com `User-Agent` e validação de domínio/hash | `F3-01` | Bane | Duas-Caras, Charada | Busca aplica filtros de versão/loader/`server_side`; `server_side: unsupported` retorna `422`; hash inválido ou domínio não oficial aborta download (`RF-MOD-01`, `RF-MOD-02`, `RF-MOD-04`) | `pendente` |
| `F3-03` | Resolvedor de dependências (`required`, `optional`, `incompatible`), instalação atômica, atualização e remoção de mods + detecção de arquivos manuais | `F3-02` | Bane | Duas-Caras | Dependências obrigatórias incluídas no plano, opcionais alertadas, incompatíveis bloqueadas; arquivo sem hash no Modrinth marcado como `origem manual / não verificada` (`RF-MOD-03`, `RF-MOD-05`) | `pendente` |
| `F3-04` | Fluxo dedicado de plugins (`plugins/`) para Paper, Purpur e Spigot, separado de mods | `F3-02`, `F3-03` | Bane | Duas-Caras | Plugin instalado em servidor Paper/Purpur; bloqueado instalar mod Fabric/Forge em `plugins/` e vice-versa (`RF-PLG-01`) | `pendente` |
| `F3-05` | Interface de Mods e Plugins (busca, filtros, plano de dependências, progresso, inventário, atualizações, histórico e confirmação de remoção) | `F0-07`, `F3-03`, `F3-04` | Hera | Selina, Duas-Caras | Fluxo completo executável em poucos cliques, com progresso em tempo real e alertas de risco claros (`RNF-USA-03`) | `pendente` |
| `F3-06` | Validação de isolamento (servidor A vs. B), segurança de download e E2E do MVP | `F3-05` | Harley | Charada, Pinguim | Instalar/atualizar/remover mod no servidor A mantém 100% dos hashes do servidor B inalterados (`RNF-ISO-01`); suíte de segurança aprovada | `pendente` |

**Gate de saída da Fase 3 (Marco MVP):** fluxo completo de paridade prioritária + mods/plugins validado em ambiente isolado; apresentação opcional ao Lucca para validação do MVP (conforme `D-MH-01`).

---

## Fase 4 — Loaders e modpacks

**Entregável:** fluxo validado de detecção, instalação/atualização nos 7 loaders alvo e importação de modpacks `.mrpack` com pré-verificação e recuperação testada.

| ID | Tarefa concreta | Dependências | Dono | Apoio / Revisão | Critério de aceitação testável | Estado |
|---|---|---|---|---|---|---|
| `F4-01` | Detector de software/loader e versão (`Vanilla`, `Fabric`, `Forge`, `NeoForge`, `Paper`, `Purpur`, `Spigot`) + mapa de requisitos de Java | `F3-01` | Bane | Duas-Caras | Testes comprovam identificação correta dos 7 softwares e marcação `desconhecido / manual` quando ambíguo (`RF-LDR-01`) | `pendente` |
| `F4-02` | Motor de pré-verificação e atualização de loader (servidor parado, Java, varredura de mods incompatíveis, backup obrigatório via Crafty, bloqueio de conversão cruzada) | `F4-01`, `F2-04`, `F3-03` | Bane | Duas-Caras, Charada | Atualiza loader suportado em servidor descartável; bloqueia se ligado ou sem backup; recusa conversão Forge↔Fabric/NeoForge; falha oferece restauração testada (`RF-LDR-02`, `RF-LDR-03`) | `pendente` |
| `F4-03` | Parser e importador `.mrpack` (`modrinth.index.json`, `env.server`, anti path traversal, validação de hashes, progresso e relatório de falhas) | `F4-01`, `F4-02`, `F3-02` | Bane | Duas-Caras, Charada | Importa `.mrpack` válido em servidor descartável; ignora `env.server == unsupported`; bloqueia path traversal no ZIP; falha parcial não declara sucesso e oferece rollback (`RF-MPK-01`) | `pendente` |
| `F4-04` | Interface de Loaders e Importação de Modpacks (pré-check visual, lista de riscos/incompatibilidades, progresso e fluxo de recuperação) | `F4-02`, `F4-03` | Hera | Selina, Duas-Caras | Usuário visualiza riscos e incompatibilidades antes de confirmar e acompanha progresso/erros em tempo real | `pendente` |
| `F4-05` | Testes de recuperação de falha e validação ponta a ponta dos loaders e `.mrpack` | `F4-04` | Harley | Charada | Falha simulada em atualização/importação recuperada com comprovação real do estado restaurado (`RNF-CON-02`) | `pendente` |

**Gate de saída da Fase 4:** loaders suportados e importação `.mrpack` validados com recuperação real comprovada em ambiente descartável.

---

## Fase 5 — Integrações, hardening e prontidão para implantação

**Entregável:** versão v1 candidata à implantação em Ubuntu Server, acompanhada de relatório de segurança, regressão completa e documentação de migração e rollback.

| ID | Tarefa concreta | Dependências | Dono | Apoio / Revisão | Critério de aceitação testável | Estado |
|---|---|---|---|---|---|---|
| `F5-01` | Investigar suporte oficial do `playit.gg` e implementar exibição/associação assistida de endereço externo por servidor (somente leitura na v1) | `F2-01` | Bane + Hera | Batman, Charada | Endereço `playit.gg` exibido no servidor correto; nenhum túnel recriado, nenhuma porta alterada e painel admin nunca exposto pelo túnel Minecraft (`RF-PLY-01`) | `pendente` |
| `F5-02` | Avaliar sincronização opcional de mods para jogadores (ex.: AutoModpack) e documentar/implementar o que for comprovadamente seguro | `F4-05` | Batman + Bane | Ra's | Relatório de compatibilidade por loader em `docs/INTEGRATIONS.md`; se implementado, respeita `RF-PLY-02` sem instalar nada no PC do jogador | `pendente` |
| `F5-03` | Auditoria final de segurança (OWASP, RBAC, segredos, headers, containers não-root, estratégia de acesso externo `D-MH-02`) | `F4-05`, `F5-01` | Charada | Alfred, Bane | Relatório em `docs/SECURITY.md` sem achados críticos ou altos em aberto (`RNF-SEG-01`–`06`) | `pendente` |
| `F5-04` | Finalizar `docker-compose.yml` de produção, `docs/DEPLOYMENT.md` (migração, backup, atualização e rollback) e testar subida limpa em Ubuntu/Docker isolado | `F5-03` | Alfred | Harley | Subida limpa e rollback testados em ambiente isolado sem tocar na produção (`RNF-IMP-01`, `RNF-IMP-02`) | `pendente` |
| `F5-05` | Suíte completa de regressão (unitário, integração, isolamento, segurança, E2E desktop/mobile) | `F5-01`–`F5-04` | Harley | Duas-Caras, Selina | Relatório final com todos os critérios da v1 marcados como `comprovado` ou exceção explícita | `pendente` |
| `F5-06` | Revisão final de documentação (`README.md`, `AGENTS.md`, `CHANGELOG.md`, `CRAFTY_PARITY.md`, `ROADMAP.md`) e dossiê de aprovação para o Lucca | `F5-05` | Pinguim | Ra's, Batman | Todos os documentos 100% fiéis ao código final; checklist de informações necessárias para conectar ao Ubuntu de produção pronto para aprovação do Lucca | `pendente` |

**Gate de saída da Fase 5 (Conclusão v1):** aprovação de Duas-Caras, Charada, Harley e autorização explícita do Lucca antes de qualquer operação no servidor Ubuntu de produção.

---

## Dependências externas e bloqueios conhecidos

- **Inspeção do servidor Ubuntu de produção:** bloqueada até autorização explícita do Lucca (não bloqueia Fases 0 a 4 nem testes isolados da Fase 5).
- **Decisões de produto em aberto (`D-MH-01` a `D-MH-04`):** registradas em [PROJECT_SCOPE.md](PROJECT_SCOPE.md#8-decisões-de-produto-em-aberto-para-o-lucca); nenhuma bloqueia o início da Fase 1.