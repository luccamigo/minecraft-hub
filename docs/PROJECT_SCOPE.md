# Escopo do Produto — Minecraft Hub

- **Estado atual:** Fase 0 (documentação e especificação; nenhuma funcionalidade implementada).
- **Referências:** [PROJECT_VISION.md](PROJECT_VISION.md), [ADR-001](DECISIONS/ADR-001-arquitetura-crafty.md), [CRAFTY_PARITY.md](CRAFTY_PARITY.md), [MOD_MANAGEMENT.md](MOD_MANAGEMENT.md), [INTEGRATIONS.md](INTEGRATIONS.md).

---

## 1. Funcionalidades incluídas (v1 completa — Fases 1 a 5)

### 1.1. Gerenciamento de servidores (Paridade Crafty v4.9.0)
Todas as funcionalidades auditadas em [CRAFTY_PARITY.md](CRAFTY_PARITY.md) (`CP-01` a `CP-14`), integradas via BFF FastAPI sobre a API v2 e WebSocket do Crafty:
- Autenticação, sessão segura no BFF, usuários, papéis e permissões por servidor (`CP-01`, `CP-11`).
- Listagem, seleção, status, métricas de CPU/RAM, histórico e jogadores conectados (`CP-02`, `CP-03`).
- Criação, importação, clonagem e remoção de servidores (`CP-04`).
- Ciclo de vida: iniciar, parar, reiniciar, encerrar processo e aceitar EULA (`CP-05`).
- Console interativo em tempo real e envio de comandos (`CP-06`).
- Configurações do servidor, propriedades (`server.properties`) e parâmetros Java (`CP-07`).
- Gerenciador de arquivos com upload, download, edição, compactação/descompactação, movimentação e exclusão, protegido contra path traversal (`CP-08`).
- Backups manuais/agendados, download e restauração validada (`CP-09`).
- Tarefas agendadas e encadeamento (`CP-10`).
- Webhooks/notificações, estatísticas do host e logs do Crafty para administradores (`CP-12`, `CP-13`).
- Perfil público e avatares (`CP-14`, baixa prioridade no fechamento da Fase 2).

### 1.2. Gerenciamento de mods (Modrinth)
- Pesquisa na API pública v2 do Modrinth com filtro automático por versão do Minecraft, loader do servidor (`Fabric`, `Forge`, `NeoForge`) e compatibilidade `server_side`.
- Visualização de descrição, versões compatíveis e metadados do projeto.
- Resolução de dependências obrigatórias (incluídas no plano antes da confirmação), alerta de opcionais e bloqueio de incompatibilidades conhecidas.
- Bloqueio de instalação automática de mods exclusivos de cliente (`server_side: unsupported`).
- Instalação com validação de domínio oficial e hash `SHA-512`/`SHA-1`, atualização e remoção por servidor.
- Inventário dos mods instalados identificados por hash, distinguindo arquivos de origem manual/não verificada e apontando atualizações disponíveis.
- Histórico de operações por servidor.

### 1.3. Gerenciamento de plugins (Modrinth)
- Disponível exclusivamente para servidores compatíveis (`Paper`, `Purpur`, `Spigot`), operando na pasta `plugins/` sem misturar com mods.
- Pesquisa, listagem de versões compatíveis, instalação validada por hash, atualização, remoção e inventário de plugins instalados.

### 1.4. Gerenciamento de loaders
- Reconhecimento dos 7 softwares/loaders alvo: **Vanilla, Fabric, Forge, NeoForge, Paper, Purpur, Spigot**.
- Consulta do loader e versão instalados, versões compatíveis e requisitos de Java.
- Instalação e atualização de loader com pré-verificações obrigatórias (servidor parado, requisito de Java, varredura de compatibilidade de mods instalados) e backup prévio validado no Crafty.
- Exibição explícita de riscos antes de qualquer alteração estrutural.

### 1.5. Importação de modpacks (`.mrpack`)
- Importação de modpacks no formato `.mrpack` (Modrinth), lendo `modrinth.index.json`, `overrides/` e `server-overrides/`.
- Detecção de versão do Minecraft e loader necessários, resolução de dependências, filtro de arquivos `env.server == "unsupported"`, validação de hashes e proteção contra path traversal.
- Progresso em tempo real, registro de falhas sem anunciar sucesso parcial como completo e opção de recuperação via backup prévio.

### 1.6. `playit.gg` e compatibilidade de jogadores
- Exibição do endereço externo de acesso (`playit.gg`) associado a cada servidor (na v1: somente leitura ou mapeamento manual assistido, sem alterar túneis ou portas automaticamente).
- Avaliação técnica de sincronização opcional de mods para jogadores (ex.: AutoModpack), implementando apenas o que for comprovadamente seguro e compatível com os loaders suportados.

### 1.7. Backups, isolamento e segurança
- Política explícita de backup antes de operações destrutivas, usando mecanismos do Crafty, com restauração testada em ambiente isolado.
- Isolamento total por `server_id` com trava contra operações simultâneas destrutivas no mesmo servidor.
- Autenticação obrigatória, autorização espelhada do Crafty, segredos exclusivamente no backend, auditoria de ações sensíveis, sem `docker.sock` e sem execução como root sem justificativa.

---

## 2. Funcionalidades explicitamente excluídas (Fora do escopo inicial)

Conforme Prompt Mestre §11 e [MOD_MANAGEMENT.md](MOD_MANAGEMENT.md), **não entram na v1**:

- Hospedagem comercial multiempresa (multi-tenant comercial) ou sistema de pagamentos/cobrança.
- Marketplace próprio de mods ou hospedagem própria de binários de terceiros.
- Desenvolvimento de um launcher Minecraft completo.
- Substituição do Docker ou do Ubuntu Server.
- Reimplementação do motor de servidores do Crafty sem lacuna técnica comprovada.
- Conversão automática entre loaders incompatíveis (ex.: Forge ↔ Fabric, Forge ↔ NeoForge).
- Conversão automática de mundos entre versões incompatíveis do Minecraft.
- Instalação automática de programas nos computadores dos jogadores.
- Download por scraping de plataformas de mods/modpacks.
- Integração com **CurseForge** no MVP imediato (avaliada apenas pós-v1, com API key oficial e respeito às licenças).
- Suporte obrigatório a **Quilt** na primeira versão (apenas considerado na investigação técnica).
- Recriação automática de túneis `playit.gg`, alteração automática de portas/rede ou uso do túnel Minecraft como túnel do painel administrativo.
- Administração de infraestrutura de terceiros ou introdução de PostgreSQL sem necessidade comprovada.

---

## 3. Recorte: MVP vs. Funcionalidades posteriores

| Etapa | Escopo | Resultado entregável |
|---|---|---|
| **MVP (Fases 1 a 3)** | Fundação conectada a Crafty de teste + interface unificada com paridade prioritária (`CP-01` a `CP-09`: login, servidores, dashboard, status, console, arquivos, configs, backups) + gerenciador de mods e plugins via Modrinth com isolamento, hash e dependências. | Painel funcional e seguro para operar servidores e gerenciar mods/plugins em ambiente isolado de teste. |
| **Complemento v1 (Fases 4 e 5)** | Demais itens da paridade (`CP-10` a `CP-14`: tarefas, usuários/papéis, webhooks, host stats, perfil público) + gerenciador de loaders + importação `.mrpack` + `playit.gg` (leitura/assistido) + avaliação de sincronização de clientes + testes E2E, segurança e documentação de deploy/rollback. | Versão v1 candidata à implantação no Ubuntu Server. |
| **Pós-v1 (Futuro)** | Integração oficial CurseForge, suporte a Quilt e outros loaders, melhorias de automação após validação em uso real. | Evolução incremental sem bloquear a v1. |

---

## 4. Limitações técnicas conhecidas

1. **Dependência da API v2/WebSocket do Crafty:** o BFF opera sobre o que o Crafty v4.9.0 expõe. Qualquer recurso administrativo ausente na API v2 precisa ser registrado como lacuna antes de decidir complemento.
2. **Produção ainda não inspecionada:** versão real do Crafty, caminhos de volumes, compose atual e loaders usados no Ubuntu Server do proprietário são desconhecidos na Fase 0 e não podem ser presumidos.
3. **Arquivos instalados manualmente:** `.jar` cujo hash não existe no Modrinth não podem ter versão ou compatibilidade verificadas automaticamente; serão exibidos como `origem manual / não verificada`.
4. **Limites de compatibilidade de loaders:** trocar loader ou versão de Minecraft pode quebrar mundos e mods existentes; o sistema não promete compatibilidade universal nem conversão automática.
5. **Limites externos (`playit.gg` e AutoModpack):** ainda não verificado se o `playit.gg` possui API oficial de leitura sem scraping, nem quais loaders suportam sincronização de clientes sem atrito.

---

## 5. Dependências externas

| Dependência | Papel | Risco / Observação |
|---|---|---|
| **Crafty Controller 4** (`v4.9.0+`) | Motor de servidores, processos Java, backups e RBAC | Mudanças de contrato da API v2 em versões futuras; mitigado por testes de integração contra imagem pinada. |
| **Modrinth API v2** | Busca, versões, hashes e metadados de mods, plugins e `.mrpack` | Rate limits e disponibilidade externa; obrigatório enviar `User-Agent` próprio e validar hashes. |
| **Docker / Docker Compose em Ubuntu Server** | Ambiente de execução isolado (teste e futura implantação) | Volumes persistentes devem ser configurados sem tocar na produção até aprovação. |
| **Autorização e dados do proprietário (Lucca)** | Inspeção futura do servidor Ubuntu, decisões de acesso externo e aprovação de implantação | Bloqueia apenas a etapa de migração para produção, não o desenvolvimento local isolado. |
| **`playit.gg`** | Endereços externos dos servidores | Escopo v1 restrito a leitura/associação assistida. |

---

## 6. Critérios globais de aceitação do escopo

Baseados no Prompt Mestre §10 e detalhados em [REQUIREMENTS.md](REQUIREMENTS.md):

1. **Isolamento:** instalar, atualizar ou remover um mod/plugin no servidor A não altera nenhum arquivo ou metadado do servidor B.
2. **Compatibilidade:** a busca não sugere automaticamente versão incompatível com o Minecraft/loader do servidor, nem instala mod `server_side: unsupported`.
3. **Segurança:** downloads validam domínio oficial e hash antes da instalação; chamadas sem autorização à API retornam erro de permissão (`401`/`403`); tentativas de path traversal são bloqueadas.
4. **Recuperação:** falha em atualização/importação registra erro explícito e oferece restauração testada via backup do Crafty; nenhuma operação é anunciada como revertida sem confirmação real.
5. **Paridade:** cada item marcado como `validado` em [CRAFTY_PARITY.md](CRAFTY_PARITY.md) reproduz o comportamento esperado do Crafty com evidência de teste.
6. **Persistência:** recriar os containers do Docker Compose de teste preserva os dados nos volumes persistentes.
7. **Fidelidade:** nenhum dado fictício é exibido como dado real do servidor; toda documentação reflete o estado real do código.

---

## 7. Definição de "Projeto Concluído" (v1)

O projeto será considerado concluído na versão v1 (candidata à implantação) quando, **cumulativamente**:

- Todas as Fases 0 a 5 do [ROADMAP.md](ROADMAP.md) tiverem seus gates de saída cumpridos com evidência reproduzível.
- A matriz [CRAFTY_PARITY.md](CRAFTY_PARITY.md) tiver os itens do escopo v1 com estado `validado` (ou exceção explicitamente aprovada pelo proprietário).
- As suítes de testes unitários, integração (Crafty de teste), isolamento, segurança, recuperação e E2E (desktop e mobile) descritas em [TESTING.md](TESTING.md) tiverem passado sem defeito grave aberto.
- A revisão de código (Duas-Caras) e a revisão de segurança (Charada) tiverem emitido aprovação.
- Os documentos de implantação (`docs/DEPLOYMENT.md`), segurança (`docs/SECURITY.md`), operação (`README.md`, `AGENTS.md`, `CHANGELOG.md`) e o procedimento de migração e rollback estiverem atualizados e revisados (Pinguim).
- O proprietário (Lucca) tiver recebido o relatório final com evidências e **aprovado explicitamente** a implantação em produção (nenhuma alteração na produção ocorre antes dessa aprovação).

---

## 8. Decisões de produto em aberto para o Lucca

| ID | Pergunta | Opções | Recomendação de Produto (Ra's) | Impacto |
|---|---|---|---|---|
| **D-MH-01** | O MVP das Fases 1–3 (paridade prioritária do Crafty + mods/plugins Modrinth) já deve ser validado com você em ambiente de teste antes de iniciar Loaders/Modpacks (Fase 4)? | A) Sim, validar MVP na Fase 3 antes da Fase 4. B) Seguir direto até a Fase 5 antes da primeira validação. | **Opção A.** Antecipa feedback real sobre UX e fluxo de mods antes da complexidade de troca de loaders. | Não bloqueia Fases 1–3. |
| **D-MH-02** | Como você pretende acessar o painel administrativo do Minecraft Hub fora da rede local? | A) Apenas rede local + VPN privada (ex.: Tailscale/WireGuard). B) Domínio próprio com HTTPS via reverse proxy + autenticação forte. | **Opção A na v1.** Elimina superfície de ataque pública mantendo acesso remoto seguro; nunca usar túnel `playit.gg` para o painel. | Define desenho final de `docs/SECURITY.md` e `docs/DEPLOYMENT.md` (Fase 5). |
| **D-MH-03** | Antes de instalar/remover um **mod avulso**, o backup automático do Crafty deve ser obrigatório ou opcional pré-marcado? | A) Obrigatório em operações estruturais (loader, modpack, migração) e opcional pré-marcado para mod avulso. B) Obrigatório inclusive para cada mod avulso. | **Opção A.** Protege mundos grandes sem tornar demorada a instalação de múltiplos mods pequenos, mantendo proteção obrigatória onde o risco é alto. | Define comportamento do fluxo na Fase 3. |
| **D-MH-04** | Na Fase 1/2, `CP-14` (perfil público/avatares) e login por Passkey podem ficar para o final da Fase 2/pós-MVP, priorizando usuário/senha + TOTP? | A) Sim, priorizar usuário/senha + TOTP primeiro. B) Exigir Passkey e perfil público já na Fase 1. | **Opção A.** Acelera entrega funcional segura na Fase 1 sem abrir mão de autenticação forte. | Define ordem da Fase 1/2. |