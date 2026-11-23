# Requisitos — Minecraft Hub

- **Estado atual:** Fase 0 (especificação inicial; nenhuma funcionalidade implementada).
- **Status de verificação de todos os requisitos:** `não verificado` (nenhum requisito passa a `comprovado` sem teste executado e evidência registrada).
- **Referências:** [PROJECT_SCOPE.md](PROJECT_SCOPE.md), [CRAFTY_PARITY.md](CRAFTY_PARITY.md), [MOD_MANAGEMENT.md](MOD_MANAGEMENT.md), [ARCHITECTURE.md](ARCHITECTURE.md), [TESTING.md](TESTING.md).

---

## Convenções

- **Prioridade:** `P0` (obrigatório para fundação/MVP), `P1` (obrigatório para v1 completa), `P2` (complementar na v1).
- **Limites numéricos:** valores de desempenho ou tempo sem validação prévia aparecem marcados como `[proposta — validar com Lucca]`.
- **Formato:** cada requisito traz identificador único, rastreabilidade, cenário testável (`Dado / Quando / Então`) e casos de erro ou permissão relevantes.

---

## 1. Requisitos Funcionais (RF)

### 1.1. Autenticação, servidores e paridade Crafty (`RF-SRV`)

#### `RF-SRV-01` — Autenticação e sessão segura via BFF (`P0` | Fase 1 | `CP-01`)
- **Dado** um usuário com credenciais válidas no Crafty Controller.
- **Quando** realiza login no Minecraft Hub.
- **Então** o BFF autentica no Crafty, cria sessão segura (cookie `HttpOnly`) para o navegador sem expor o token do Crafty ao cliente, e carrega o perfil e permissões do usuário.
- **Erro/permissão:** credenciais inválidas retornam `401` sem criar sessão; logout invalida a sessão no BFF e impede reuso; requisições sem sessão válida a rotas protegidas retornam `401`.

#### `RF-SRV-02` — Listagem e seleção de servidores reais (`P0` | Fase 1 | `CP-02`)
- **Dado** um usuário autenticado conectado a uma instância Crafty.
- **Quando** acessa o painel inicial.
- **Então** visualiza exclusivamente os servidores registrados no Crafty aos quais tem permissão, com status real (online/offline/iniciando), e consegue selecionar qualquer um mantendo o servidor selecionado visível no contexto de navegação.
- **Erro/permissão:** se o Crafty estiver indisponível, exibir estado de erro claro sem substituir por dados fictícios; se não houver servidores, exibir estado vazio explícito.

#### `RF-SRV-03` — Ciclo de vida do servidor (`P0` | Fase 1/2 | `CP-05`)
- **Dado** um usuário autenticado com permissão de controle no servidor alvo.
- **Quando** aciona iniciar, parar, reiniciar, encerrar processo (`kill`) ou aceitar EULA.
- **Então** o comando é encaminhado ao Crafty para o `server_id` selecionado, a interface exibe feedback imediato de andamento e atualiza o status real após resposta.
- **Erro/permissão:** usuário sem permissão recebe `403` mesmo em chamada direta à API; ações destrutivas (`kill`) exigem confirmação explícita na interface.

#### `RF-SRV-04` — Métricas, histórico e jogadores conectados (`P0` | Fase 1/2 | `CP-03`)
- **Dado** um servidor selecionado.
- **Quando** o usuário abre o dashboard do servidor.
- **Então** visualiza CPU, RAM, versão/tipo detectado, histórico de telemetria disponível no Crafty e lista de jogadores conectados.
- **Erro/permissão:** com servidor offline, métricas indisponíveis aparecem como inativas/zeradas conforme dado real, nunca inventadas.

#### `RF-SRV-05` — Console em tempo real e envio de comandos (`P0` | Fase 2 | `CP-06`)
- **Dado** um usuário autorizado no servidor alvo.
- **Quando** abre a aba de console e envia um comando válido.
- **Então** recebe o stream de logs em tempo real via ponte WebSocket do BFF e o comando é entregue ao `stdin` do servidor no Crafty com saída refletida no console.
- **Erro/permissão:** reconexão controlada em queda temporária do WebSocket com aviso visual; usuário somente leitura pode ver logs apenas se autorizado e não pode enviar comandos (`403`).

#### `RF-SRV-06` — Gerenciador de arquivos e configurações (`P0` | Fase 2 | `CP-07`, `CP-08`)
- **Dado** um usuário autorizado a gerenciar arquivos/configurações do servidor alvo.
- **Quando** navega em diretórios, lê, edita (incluindo `server.properties` e parâmetros Java), faz upload, download, compacta/descompacta, move, copia ou exclui arquivos.
- **Então** a operação ocorre exclusivamente dentro do diretório raiz do `server_id` selecionado, com confirmação explícita antes de exclusões.
- **Erro/permissão:** qualquer tentativa de escapar do diretório do servidor (`../`, symlink inválido ou caminho absoluto externo) é bloqueada com `400`/`403` e registrada em log.

#### `RF-SRV-07` — Backups manuais, agendados e restauração (`P0` | Fase 2 | `CP-09`)
- **Dado** um usuário autorizado a operar backups no servidor alvo.
- **Quando** lista, configura, cria, baixa, exclui ou restaura um backup via Crafty.
- **Então** o sistema exibe progresso durante criação/restauração, exige confirmação explícita antes de restaurar ou excluir e só informa sucesso após confirmação real do Crafty.
- **Erro/permissão:** em caso de falha na restauração, exibir o erro real e nunca marcar o servidor como recuperado sem confirmação.

#### `RF-SRV-08` — Criação, importação, clonagem e remoção de servidores (`P1` | Fase 2 | `CP-04`)
- **Dado** um usuário com permissão administrativa para criar/remover servidores.
- **Quando** cria, importa, clona ou remove um servidor.
- **Então** a operação é executada no Crafty com confirmação explícita (incluindo digitação do nome do servidor para remoção) e atualiza a lista de servidores.
- **Erro/permissão:** usuário sem permissão recebe `403`.

#### `RF-SRV-09` — Tarefas agendadas, usuários/papéis, webhooks e administração do host (`P1` | Fase 2 | `CP-10` a `CP-14`)
- **Dado** um administrador autorizado no Crafty.
- **Quando** gerencia tarefas agendadas (`CP-10`), usuários/papéis/permissões (`CP-11`), webhooks (`CP-12`), métricas/logs do host (`CP-13`) e perfil público/avatares (`CP-14`, `P2`).
- **Então** todas as operações refletem o estado real do Crafty respeitando integralmente seu RBAC.
- **Erro/permissão:** usuários não administradores recebem `403` em rotas administrativas do host e gestão de usuários/papéis.

---

### 1.2. Gerenciamento de mods (`RF-MOD`)

#### `RF-MOD-01` — Detecção do contexto do servidor e busca filtrada no Modrinth (`P0` | Fase 3)
- **Dado** um servidor modded (`Fabric`, `Forge` ou `NeoForge`) com versão do Minecraft identificada.
- **Quando** o usuário pesquisa mods pelo nome.
- **Então** o BFF consulta a API v2 do Modrinth aplicando automaticamente os filtros de versão do Minecraft, loader do servidor, `project_type=mod` e compatibilidade `server_side`, exibindo descrição, versões compatíveis e metadados.
- **Erro/permissão:** nunca marcar como compatível um mod cuja compatibilidade com versão/loader não foi verificada; se o Modrinth estiver indisponível ou em rate limit, informar claramente sem quebrar o painel.

#### `RF-MOD-02` — Bloqueio de mods exclusivos de cliente (`P0` | Fase 3)
- **Dado** um mod no Modrinth com `server_side: "unsupported"`.
- **Quando** o usuário busca ou tenta instalar esse mod no servidor.
- **Então** o sistema bloqueia a instalação automática e informa que o mod é exclusivo de cliente.
- **Erro/permissão:** tentativa direta via API do BFF de instalar versão `server_side: "unsupported"` é recusada com `422`.

#### `RF-MOD-03` — Resolução de dependências e incompatibilidades (`P0` | Fase 3)
- **Dado** uma versão de mod selecionada para instalação.
- **Quando** o usuário inicia a instalação.
- **Então** o sistema analisa as dependências declaradas no Modrinth e apresenta um plano antes da confirmação: inclui dependências `required` no plano, alerta sobre `optional` sem instalar à força, e bloqueia quando detectar dependência `incompatible` com mod já instalado.
- **Erro/permissão:** se uma dependência obrigatória não tiver versão compatível para o servidor, bloquear a instalação e detalhar o motivo.

#### `RF-MOD-04` — Instalação segura com validação de origem e hash (`P0` | Fase 3)
- **Dado** um plano de instalação confirmado pelo usuário.
- **Quando** o BFF baixa os arquivos `.jar`.
- **Então** valida que a URL pertence aos domínios oficiais do Modrinth, baixa para área temporária, confere o hash `SHA-512` (ou `SHA-1` se único disponível), move atomicamente para `mods/` do servidor alvo com barra de progresso e registra a operação (usuário, data/hora, arquivo, hash, versão) no SQLite do Hub.
- **Erro/permissão:** divergência de hash ou domínio não autorizado aborta a instalação, descarta o arquivo temporário e não altera `mods/`.

#### `RF-MOD-05` — Inventário por hash, origem manual, atualização e remoção (`P0` | Fase 3)
- **Dado** um servidor com arquivos `.jar` na pasta `mods/`.
- **Quando** o usuário abre o inventário de mods instalados.
- **Então** o BFF calcula os hashes `SHA-512`/`SHA-1` e consulta `POST /v2/version_files` no Modrinth, exibindo projeto, versão, origem verificada e se há atualização compatível disponível; arquivos sem correspondência aparecem como `origem manual / não verificada`. O usuário pode atualizar (substituição atômica com registro da versão anterior) ou remover com confirmação explícita.
- **Erro/permissão:** nunca depender apenas do nome do arquivo para identificar versão; remoção de mod exige confirmação explícita com alerta de possível impacto em dados persistentes do mundo.

---

### 1.3. Gerenciamento de plugins (`RF-PLG`)

#### `RF-PLG-01` — Gestão de plugins isolada de mods (`P0` | Fase 3)
- **Dado** um servidor `Paper`, `Purpur` ou `Spigot`.
- **Quando** o usuário acessa a aba de plugins.
- **Então** pode pesquisar (Modrinth `project_type=plugin` filtrado por versão/software), ver versões compatíveis, instalar com validação de hash na pasta `plugins/`, listar instalados por hash, identificar atualizações e remover.
- **Erro/permissão:** servidores `Fabric`/`Forge`/`NeoForge` não exibem fluxo de plugins Bukkit/Paper como equivalente a mods, e servidores `Paper`/`Purpur`/`Spigot` não instalam mods Fabric/Forge em `plugins/`.

---

### 1.4. Gerenciamento de loaders (`RF-LDR`)

#### `RF-LDR-01` — Reconhecimento de software e loader do servidor (`P1` | Fase 4)
- **Dado** qualquer servidor registrado no Crafty.
- **Quando** o Hub inspeciona a configuração e arquivos do servidor.
- **Então** identifica e exibe o software/loader entre os 7 alvos suportados (`Vanilla`, `Fabric`, `Forge`, `NeoForge`, `Paper`, `Purpur`, `Spigot`), sua versão e o requisito de Java conhecido; quando não identificável com segurança, marca como `desconhecido / manual`.

#### `RF-LDR-02` — Atualização de loader com pré-verificação e backup obrigatório (`P1` | Fase 4)
- **Dado** um servidor com loader suportado.
- **Quando** o usuário solicita instalar ou atualizar a versão do loader (ou versão do Minecraft dentro do mesmo loader).
- **Então** o sistema executa pré-verificações obrigatórias — (1) servidor parado, (2) versão do Java compatível, (3) varredura dos mods/plugins instalados listando incompatibilidades, (4) exibição explícita de riscos —, cria e valida um backup no Crafty antes de aplicar a mudança, atualiza scripts/bibliotecas/parâmetros necessários e registra o histórico.
- **Erro/permissão:** bloquear a execução se o servidor estiver ligado ou se o backup prévio falhar; em caso de falha durante a atualização, registrar o erro e disponibilizar recuperação pelo backup validado sem declarar sucesso ou rollback automático não verificado.

#### `RF-LDR-03` — Proibição de conversão automática entre loaders incompatíveis (`P1` | Fase 4)
- **Dado** um servidor configurado com um loader (ex.: `Forge`).
- **Quando** o usuário tenta convertê-lo automaticamente para outro loader incompatível (ex.: `Fabric` ou `NeoForge`).
- **Então** o sistema bloqueia a conversão automática e informa que a troca exige criação de novo servidor ou migração manual controlada.

---

### 1.5. Modpacks `.mrpack` (`RF-MPK`)

#### `RF-MPK-01` — Importação validada de modpacks `.mrpack` (`P1` | Fase 4)
- **Dado** um arquivo `.mrpack` válido (ou seleção via Modrinth) enviado para um servidor alvo.
- **Quando** o usuário inicia a importação.
- **Então** o sistema lê `modrinth.index.json`, exibe versão do Minecraft, loader, dependências e alertas de licença/distribuição antes de confirmar; se o servidor já tiver dados, exige backup prévio validado no Crafty; ignora entradas com `env.server == "unsupported"`, valida path traversal em todos os caminhos do ZIP (`overrides/` e `server-overrides/`), baixa arquivos com barra de progresso e validação de hash `SHA-512`/`SHA-1`, e registra erros por arquivo.
- **Erro/permissão:** qualquer arquivo com falha de download ou hash inválido impede declarar a importação como concluída com sucesso; o relatório lista os arquivos pendentes/falhos e oferece recuperação via backup prévio.

---

### 1.6. `playit.gg` e compatibilidade dos jogadores (`RF-PLY`)

#### `RF-PLY-01` — Consulta de endereço externo `playit.gg` (`P1` | Fase 5)
- **Dado** um servidor cadastrado no Minecraft Hub.
- **Quando** o usuário visualiza o resumo/rede do servidor.
- **Então** vê o endereço de conexão `playit.gg` associado ao servidor (obtido por leitura suportada ou associação manual assistida salva no Hub) e eventual alerta de configuração inconsistente quando verificável.
- **Erro/permissão:** o sistema nunca recria túneis existentes automaticamente, nunca altera portas/configurações de rede sem autorização explícita e nunca configura o túnel Minecraft como acesso administrativo do painel.

#### `RF-PLY-02` — Avaliação e suporte opcional à sincronização de mods para clientes (`P2` | Fase 5)
- **Dado** um servidor modded cujo loader possua solução compatível verificada (ex.: avaliação de AutoModpack na Fase 5).
- **Quando** o administrador consulta a opção de sincronização de clientes.
- **Então** o sistema informa claramente se o loader/modpack é compatível ou não e, se viável e habilitado, orienta a configuração no servidor sem instalar programas automaticamente nos computadores dos jogadores.

---

## 2. Requisitos Não Funcionais (RNF)

### 2.1. Segurança (`RNF-SEG`)
- **`RNF-SEG-01` (Segredos no backend):** tokens do Crafty, chaves de API e credenciais nunca são enviados ao frontend, armazenados em `localStorage`/`sessionStorage`, commitados no Git ou gravados em logs.
- **`RNF-SEG-02` (Autorização espelhada):** toda operação administrativa valida permissão no servidor (BFF + RBAC do Crafty); chamadas diretas não autorizadas retornam `401` ou `403`.
- **`RNF-SEG-03` (Proteção de arquivos e downloads):** proteção contra path traversal em gerenciador de arquivos e extração `.mrpack`; downloads restritos a domínios oficiais autorizados com validação de hash.
- **`RNF-SEG-04` (Trava de concorrência):** no máximo uma operação mutável/destrutiva (instalação/remoção de mod/plugin, atualização de loader, importação `.mrpack`, restauração de backup) em execução simultânea por `server_id`; segunda tentativa retorna `409 Conflict`.
- **`RNF-SEG-05` (Auditoria):** operações sensíveis (login/logout, ações de ciclo de vida, alterações de arquivos, mods/plugins, loaders, backups/restaurações) geram registro de auditoria com usuário, `server_id`, ação, timestamp e resultado.
- **`RNF-SEG-06` (Hardening de container e rede):** proibido montar `/var/run/docker.sock`; novos serviços não executam como `root` sem justificativa documentada; interface administrativa não é exposta à internet sem autenticação obrigatória, HTTPS e controle de acesso aprovado (ver `D-MH-02`).

### 2.2. Isolamento e persistência (`RNF-ISO`)
- **`RNF-ISO-01` (Isolamento entre servidores):** qualquer escrita em arquivos, mods, plugins, loaders, backups ou histórico afeta exclusivamente o `server_id` alvo, comprovado por teste comparando hashes de outro servidor na mesma instância.
- **`RNF-ISO-02` (Persistência em volumes):** recriar containers do Docker Compose de teste não apaga servidores, mundos, backups nem o banco SQLite de metadados do Hub.

### 2.3. Usabilidade e acessibilidade (`RNF-USA`)
- **`RNF-USA-01` (Responsividade e tema):** suporte a tema escuro como padrão (com contraste legível) e layout funcional em desktop (`>= 1280px`) e mobile (`360px–430px`) sem overflow horizontal quebrado.
- **`RNF-USA-02` (Acessibilidade base):** uso de biblioteca de componentes acessíveis, navegação por teclado nos fluxos principais e rótulos semânticos em botões/modais.
- **`RNF-USA-03` (Clareza de risco e progresso):** toda operação destrutiva exige modal de confirmação descrevendo o impacto; operações longas (download, modpack, backup, restauração) exibem estado e progresso em tempo real.

### 2.4. Confiabilidade, observabilidade e desempenho (`RNF-CON`)
- **`RNF-CON-01` (Saúde e logs estruturados):** endpoint `/api/health` e health checks de container no Docker Compose; logs estruturados (JSON) sem vazar segredos.
- **`RNF-CON-02` (Recuperação verificada):** nenhuma estratégia de rollback é considerada válida sem teste real de restauração em ambiente isolado.
- **`RNF-CON-03` (Metas de resposta — `[proposta — validar com Lucca]`):**
  - Listagem de servidores e leitura de status em rede local Docker: `< 1s` em P95.
  - Entrega de linhas do console via WebSocket em rede local: `< 500ms` após emissão no Crafty.
  - Retorno da busca de mods no Modrinth (dependente de rede externa): feedback de carregamento imediato (`< 100ms`) e timeout controlado com mensagem clara em falha.

### 2.5. Implantação e compatibilidade (`RNF-IMP`)
- **`RNF-IMP-01` (Ubuntu Server + Docker Compose):** build e execução reproduzíveis em Ubuntu Server via Docker Compose com configuração por variáveis de ambiente e estratégia documentada de atualização e rollback.
- **`RNF-IMP-02` (Proteção da produção):** desenvolvimento e testes rodam 100% em ambiente isolado (Crafty de teste + servidores fictícios); zero modificação, reinício ou substituição da produção sem autorização explícita do proprietário.

---

## 3. Matriz de Rastreabilidade (Requisito → Evidência Esperada)

| ID | Prioridade | Fase | Origem / Paridade | Evidência esperada para aprovação | Estado atual |
|---|---|---|---|---|---|
| `RF-SRV-01` | P0 | 1 | `CP-01` | Teste unitário + integração login/logout/401/HttpOnly contra Crafty de teste | `não verificado` |
| `RF-SRV-02` | P0 | 1 | `CP-02` | Integração listando servidor real do Crafty de teste + UI sem dados fictícios | `não verificado` |
| `RF-SRV-03` | P0 | 1–2 | `CP-05` | Integração start/stop/restart + teste negativo `403` sem permissão | `não verificado` |
| `RF-SRV-04` | P0 | 1–2 | `CP-03` | Integração `/stats` e `/history` + verificação em tela | `não verificado` |
| `RF-SRV-05` | P0 | 2 | `CP-06` | Teste WebSocket recebendo log real e enviando comando ao `stdin` | `não verificado` |
| `RF-SRV-06` | P0 | 2 | `CP-07`, `CP-08` | Integração CRUD de arquivos/configs + teste bloqueando path traversal | `não verificado` |
| `RF-SRV-07` | P0 | 2 | `CP-09` | Teste real de criação e restauração de backup em servidor descartável | `não verificado` |
| `RF-SRV-08` | P1 | 2 | `CP-04` | Integração criar/clonar/remover servidor descartável + `403` sem permissão | `não verificado` |
| `RF-SRV-09` | P1/P2 | 2 | `CP-10`–`CP-14` | Testes de integração e RBAC (admin vs. não admin) por módulo | `não verificado` |
| `RF-MOD-01` | P0 | 3 | Prompt §5.2 | Integração busca Modrinth com facets e verificação de filtros aplicados | `não verificado` |
| `RF-MOD-02` | P0 | 3 | Prompt §5.2 | Teste unitário + API recusando `server_side: unsupported` (`422`) | `não verificado` |
| `RF-MOD-03` | P0 | 3 | Prompt §5.2 | Testes unitários/integração para `required`, `optional` e `incompatible` | `não verificado` |
| `RF-MOD-04` | P0 | 3 | Prompt §5.2 | Teste instalando mod real em servidor descartável + teste rejeitando hash inválido e URL não oficial | `não verificado` |
| `RF-MOD-05` | P0 | 3 | Prompt §5.2 | Teste identificando `.jar` via hash, arquivo manual não verificado, update e remoção | `não verificado` |
| `RF-PLG-01` | P0 | 3 | Prompt §5.4 | Teste instalando/atualizando/removendo plugin em Paper/Purpur + bloqueio cruzado mod/plugin | `não verificado` |
| `RF-LDR-01` | P1 | 4 | Prompt §5.3 | Testes de detecção para os 7 softwares/loaders + caso desconhecido | `não verificado` |
| `RF-LDR-02` | P1 | 4 | Prompt §5.3 | Fluxo completo em servidor descartável com pré-check, backup, update e teste de falha/recuperação | `não verificado` |
| `RF-LDR-03` | P1 | 4 | Prompt §5.3 | Teste recusando conversão automática Forge↔Fabric/NeoForge | `não verificado` |
| `RF-MPK-01` | P1 | 4 | Prompt §5.5 | Importação `.mrpack` em servidor descartável + testes de `env.server`, path traversal, hash inválido e rollback | `não verificado` |
| `RF-PLY-01` | P1 | 5 | Prompt §5.7 | Verificação de exibição/associação de endereço `playit.gg` sem alterar túneis/portas | `não verificado` |
| `RF-PLY-02` | P2 | 5 | Prompt §5.6 | Relatório técnico de viabilidade + validação do fluxo suportado (se aplicável) | `não verificado` |
| `RNF-SEG-01`–`06` | P0 | 1–5 | Prompt §6 | Revisão Charada + testes automatizados de segurança (`TESTING.md`) | `não verificado` |
| `RNF-ISO-01`–`02` | P0 | 1–3 | Prompt §10 | Teste de isolamento servidor A vs. B + teste de recriação de containers Docker | `não verificado` |
| `RNF-USA-01`–`03` | P0 | 1–5 | Prompt §3 | Revisão visual Selina + testes E2E Playwright (Harley) em desktop e mobile | `não verificado` |
| `RNF-CON-01`–`03` | P0 | 1–5 | Prompt §6 | Verificação de `/api/health`, logs JSON e medições em ambiente de teste | `não verificado` |
| `RNF-IMP-01`–`02` | P0 | 1, 5 | Prompt §2, §6 | Subida limpa via Docker Compose + revisão `DEPLOYMENT.md` e procedimento de rollback | `não verificado` |