# Segurança e Modelo de Ameaças — Minecraft Hub

- **Estado:** **Fase 0 — Especificação de desenho (nenhum controle do Hub foi implementado ou testado em execução ainda).**
- **Arquitetura de referência:** [ADR-001](DECISIONS/ADR-001-arquitetura-crafty.md) e [ARCHITECTURE.md](ARCHITECTURE.md) (Abordagem B: Frontend React/TS + Backend FastAPI BFF integrando Crafty Controller 4).
- **Código de referência inspecionado (somente leitura):** `crafty-controller/crafty-4` tag `v4.9.0` (`ae80dabb77f1592afec6e178c8ce0715fe571b1a`).

> **Regra de honestidade técnica:** Este documento separa explicitamente **fatos verificados no código do Crafty v4.9.0**, **requisitos de desenho obrigatórios** para o Minecraft Hub e **itens ainda não testados**. Nenhum controle listado como requisito de desenho deve ser tratado como implementado até que exista código e teste automatizado cobrindo o comportamento.

---

## 1. Modelo de Ameaças (BFF ↔ Crafty, Sessão e Ponte WebSocket)

### 1.1 Superfície de ataque e fronteiras de confiança

```mermaid
flowchart LR
    U[Navegador<br/>Não confiável] -->|HTTPS / WSS<br/>Cookie de sessão do Hub| P[Proxy Reverso / Rede Privada]
    P --> W[Frontend React/TS]
    P --> B[FastAPI BFF<br/>Fronteira de confiança]
    B -->|Rede Docker interna<br/>REST /api/v2/* + WS /ws| C[Crafty Controller 4<br/>Nunca exposto externamente]
    B -->|HTTPS allowlist| M[Modrinth API / CDN]
    B --> DB[(SQLite do Hub)]
```

### 1.2 Fatos verificados no Crafty v4.9.0 que moldam o modelo de ameaças

Inspeção direta do código-fonte de referência (`v4.9.0`):

1. **CORS permissivo e XSRF desabilitado na API v2:** `BaseHandler.set_default_headers` (`app/classes/web/base_handler.py:48-59`) envia `Access-Control-Allow-Origin: *`, e `BaseApiHandler.check_xsrf_cookie` (`app/classes/web/base_api_handler.py:16-17`) desabilita a verificação XSRF nas rotas `/api/v2/*`.
2. **Token aceito em query string e cookie sem flags endurecidas:** `_auth_get_api_token` (`base_handler.py:156-175`) aceita token via query string `?token=`, cabeçalho `Authorization: Bearer` ou cookie `token`. No login (`routes/api/auth/login.py:349-353`), o cookie `token` é gravado sem `HttpOnly`, `Secure` ou `SameSite` explícitos.
3. **WebSocket autenticado apenas por cookie `token`:** `WebSocketHandler.check_auth` (`app/classes/web/websocket_handler.py:106-107`) valida exclusivamente o cookie `token` (não aceita `Authorization: Bearer`). Além disso, `WebSocketHandler.handle` (`websocket_handler.py:70-78`) registra `page` e `page_query_params` da query string sem checar permissões por `server_id` no handshake; o isolamento depende do método de broadcast usado no servidor (`broadcast_user_page_params` vs. `broadcast_page_params` em `websocket_manager.py`).
4. **Cooldown de login por IP do cliente direto:** `ApiAuthLoginHandler` (`routes/api/auth/login.py:42-72`) aplica bloqueio temporário por `self.request.remote_ip` (padrão: 3 falhas em 3 minutos → 5 minutos de cooldown). Atrás de um BFF sem rate-limiting próprio, tentativas de força bruta de um único atacante podem bloquear o IP do contêiner BFF para todos os usuários (DoS de autenticação).
5. **Download de arquivo sem checagem embutida:** `BaseApiHandler.download_file` (`base_api_handler.py:48-50`) documenta explicitamente não possuir detecção de path traversal nem checagem de permissão — ambos dependem exclusivamente dos handlers chamadores.

### 1.3 Ameaças prioritárias e contramedidas (requisitos de desenho)

| ID | Ameaça | Vetor / Impacto | Requisito de desenho (BFF / Hub) |
|---|---|---|---|
| **T-01** | **Exposição de token do Crafty no navegador** | XSS ou inspeção de storage vaza o JWT/API key do Crafty, permitindo acesso direto e persistente à API v2. | Credenciais, cookies e tokens do Crafty existem **exclusivamente no backend (BFF)**. O navegador recebe apenas um cookie de sessão opaco do Hub (`HttpOnly`, `Secure`, `SameSite=Lax` ou `Strict`, TTL definido e rotação no login). Jamais enviar token do Crafty em resposta JSON, cabeçalho para o cliente ou query string. |
| **T-02** | **CSRF em mutações do Hub** | Site externo dispara `POST/PUT/PATCH/DELETE` aproveitando o cookie de sessão do Hub. | Exigir `SameSite=Lax`/`Strict`, validar `Origin`/`Referer` contra a origem configurada do Hub em todas as mutações e usar token anti-CSRF (ou cabeçalho customizado obrigatório validado pelo BFF + CORS restrito à origem exata do Hub, nunca `*`). |
| **T-03** | **Sequestro ou vazamento na ponte WebSocket** | (a) CSWSH via handshake WS cross-origin; (b) uso de conta compartilhada/superuser no WS upstream vazando console de servidores restritos para usuários sem permissão. | (a) Validar sessão do Hub e cabeçalho `Origin` no handshake `WSS` cliente ↔ BFF; (b) abrir a conexão WS upstream ao Crafty **com o cookie `token` do próprio usuário autenticado** (nunca conta global/superuser); (c) validar previamente no BFF que o usuário possui acesso ao `server_id` e permissão `TERMINAL`/`LOGS` antes de encaminhar eventos daquele servidor; (d) encerrar o WS upstream imediatamente ao logout, expiração da sessão ou revogação de permissão. |
| **T-04** | **Escalada de privilégio via conta de serviço no BFF** | BFF usando API key de `superuser` do Crafty contorna o RBAC por usuário/servidor. | **Proibido** usar API key de `superuser` para executar ações de usuários finais. Toda chamada ao Crafty deve carregar a credencial de sessão do próprio usuário autenticado, preservando a checagem nativa do Crafty **mais** validação explícita no BFF. |
| **T-05** | **Força bruta e DoS de login atrás do BFF** | Atacante dispara falhas em `/api/auth/login` e aciona o cooldown do Crafty sobre o IP do contêiner BFF. | Aplicar rate-limiting no BFF por IP real do cliente (de proxy confiável) + `username` antes de encaminhar ao Crafty, com respostas genéricas que não enumerem usuários válidos. |
| **T-06** | **Comandos arbitrários / injeção de shell** | Injeção via parâmetros Java, nome de servidor, argumentos de instalador de loader ou console. | Nunca invocar shell (`shell=True`, `sh -c`) com entrada do usuário. Validar listas permitidas (allowlist) para ações de servidor (`start_server`, `stop_server`, `restart_server`, etc.), flags Java e versões de loader. Enviar comandos ao console exclusivamente pela rota `/api/v2/servers/{id}/stdin` com permissão `COMMANDS`. |
| **T-07** | **Acesso direto ao Crafty contornando o BFF** | Exposição da porta `8443` do Crafty na rede externa permite explorar CORS `*` ou contornar auditoria/travas do Hub. | Manter o Crafty em rede Docker interna sem publicação em `0.0.0.0` (ou restrito a `127.0.0.1` no host apenas para contingência local). |

---

## 2. Privilégio Mínimo, Usuários, Papéis e Permissões por Servidor

### 2.1 Modelo de autorização (Crafty como fonte de verdade + validação no BFF)

No Crafty v4.9.0 (`app/classes/models/server_permissions.py` e `crafty_permissions.py`), o RBAC é composto por:
- **Permissões por servidor (`EnumPermissionsServer`):** `COMMANDS`, `TERMINAL`, `LOGS`, `SCHEDULE`, `BACKUP`, `FILES`, `CONFIG`, `PLAYERS`.
- **Permissões globais (`EnumPermissionsCrafty`):** `SERVER_CREATION`, `USER_CONFIG`, `ROLES_CONFIG` (além da flag `superuser`).

Requisitos de desenho para o Minecraft Hub:
1. **Autenticação obrigatória:** Nenhuma rota administrativa (`/api/*`, `/ws/*`) opera sem sessão válida, exceto `/api/health` (que não deve expor versões detalhadas, credenciais, IPs internos ou lista de servidores) e `/api/auth/login`.
2. **Negação por padrão (fail-closed):** Se o Crafty estiver indisponível ou a permissão não puder ser confirmada, o BFF nega a operação (`403`/`503`).
3. **Mapeamento explícito de permissões para recursos novos do Hub** (verificados no BFF para o `server_id` alvo antes de executar):
   - Consultar mods/plugins instalados: acesso ao `server_id` + `FILES`.
   - Instalar, atualizar ou remover mods/plugins: acesso ao `server_id` + `FILES` (e `BACKUP` quando backup prévio automático for acionado).
   - Atualizar loader ou importar modpack `.mrpack`: acesso ao `server_id` + `FILES` + `CONFIG` + `BACKUP` + `COMMANDS` (exige servidor parado e backup prévio validado).
   - Consultar mapeamento `playit.gg`: acesso ao `server_id` (somente leitura na v1).
   - Gerenciar usuários/papéis: `USER_CONFIG` / `ROLES_CONFIG` (delegado integralmente à API v2 do Crafty).
4. **Suporte a MFA/TOTP:** O fluxo de login do BFF deve preservar TOTP/backup codes do Crafty sem enfraquecer políticas de MFA configuradas (`superMFA` ou MFA obrigatório por papel).

### 2.2 Privilégio mínimo em contêineres e sistema operacional

- **Sem `root` em serviços novos:** As imagens Docker do Frontend (`apps/web`) e do Backend BFF (`apps/api`) devem criar e executar sob usuário não-privilegiado dedicado (`USER` com UID/GID explícitos), compatível com as permissões dos volumes compartilhados sem recorrer a `root`.
- **Endurecimento de contêineres (Docker Compose):**
  - **Proibido montar `/var/run/docker.sock`** em qualquer contêiner do Minecraft Hub (evita escalada trivial para root no host Ubuntu).
  - Aplicar `security_opt: ["no-new-privileges:true"]` e `cap_drop: ["ALL"]` nos serviços novos.
  - Usar filesystem raiz somente leitura (`read_only: true`) com `tmpfs` controlado para `/tmp` nos serviços novos sempre que compatível.
  - Montar volumes de servidores com o menor escopo necessário (idealmente interagindo via API de arquivos do Crafty; se houver montagem direta de volume para hash/extração de mods em fases futuras, restringir estritamente ao diretório de servidores e nunca ao banco/configurações internas do Crafty).
- **Gestão de segredos:** Segredos do Hub (chave de assinatura/cifragem de sessão do BFF, futuras chaves de API) devem vir exclusivamente de variáveis de ambiente ou Docker Secrets fora do repositório Git. Proibido commitar `.env` com segredos, credenciais de teste reais ou dumps do Crafty.

---

## 3. Proteção contra Path Traversal, Validação de URLs/Domínios e Hashes SHA-512

### 3.1 Proteção contra Path Traversal (arquivos, mods, plugins e `.mrpack`)

O BFF deve aplicar validação independente (defesa em profundidade), mesmo quando delega operações de arquivo ao Crafty:

1. **Validação estrita de `server_id`:** Aceitar apenas UUID válido e confirmado na lista de servidores autorizados ao usuário no Crafty.
2. **Confinamento à raiz do servidor:**
   - Rejeitar caminhos absolutos (`/etc/passwd`, `C:\...`), segmentos `..`, bytes nulos (`\x00`), caracteres de controle e separadores inválidos.
   - Resolver o caminho final com `Path.resolve(strict=False)` e exigir `target_path.is_relative_to(server_root.resolve())`.
   - Verificar **todos os componentes intermediários** contra symlinks que apontem para fora de `server_root` (bloqueando escape via symlink pré-existente ou recém-extraído).
3. **Separação estrita de diretórios por tipo:**
   - Mods (`Fabric`/`Forge`/`NeoForge`): restritos a `<server_root>/mods/` e extensão `.jar`.
   - Plugins (`Paper`/`Purpur`/`Spigot`): restritos a `<server_root>/plugins/` e extensão `.jar`.
   - Proibido gravar arquivos de mods/plugins fora da subpasta esperada ou sobrescrever scripts/executáveis do servidor durante instalação de mod/plugin.
4. **Extração segura de modpacks `.mrpack` (Zip Slip e Zip Bomb):**
   - Validar cada entrada do ZIP (`modrinth.index.json`, `overrides/`, `server-overrides/`) antes de extrair: rejeitar caminhos absolutos, `..`, symlinks dentro do ZIP e destinos fora de `server_root`.
   - Ignorar entradas com `env.server == "unsupported"`.
   - Impor limites rígidos contra **Zip Bomb**: tamanho máximo do `.mrpack`, número máximo de arquivos, tamanho máximo total descomprimido e razão máxima de compressão; abortar e limpar a área temporária se excedido.
   - Extrair e baixar primeiro em diretório de staging temporário isolado por operação; só promover para o servidor após validação completa (ou abortar sem deixar estado parcialmente aplicado como "concluído").

### 3.2 Validação de URLs, domínios e proteção contra SSRF

Qualquer download disparado pelo BFF (mods, plugins, dependências, arquivos declarados em `modrinth.index.json`, instaladores de loaders):
- **Esquema obrigatório:** Somente `https://` com verificação de certificado TLS ativa (`verify=True`).
- **Allowlist explícita de domínios:**
  - Fase 3 (Modrinth): somente domínios oficiais do Modrinth (ex.: `api.modrinth.com`, `cdn.modrinth.com`) — e, para `.mrpack`, validar cada URL de `downloads[]` contra a allowlist documentada pelo Modrinth (conforme especificação oficial de hosts permitidos), rejeitando URLs arbitrárias embutidas em `.mrpack` maliciosos.
  - Fase 4 (Loaders): allowlist explícita por loader oficial (ex.: `meta.fabricmc.net`, `maven.fabricmc.net`, `api.papermc.io`, `api.purpurmc.org`, repositórios oficiais Forge/NeoForge), a ser revisada e fixada antes da implementação.
- **Proteção contra SSRF e redirecionamentos:**
  - Revalidar host e IP resolvido a cada redirecionamento HTTP (máximo de redirecionamentos baixo, ex.: 3).
  - Bloquear resolução DNS para endereços privados/reservados (`127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `::1`, `fc00::/7`, `fe80::/10`).
  - Limitar tamanho máximo de resposta e timeout de conexão/leitura.

### 3.3 Verificação de integridade (Hashes SHA-512)

- **Validação obrigatória antes de instalar:** Todo artefato baixado do Modrinth ou `.mrpack` deve ser gravado em arquivo temporário, ter seu hash `SHA-512` (e `SHA-1` quando aplicável para identificação) calculado em streaming e comparado em tempo constante (`hmac.compare_digest`) com o hash esperado nos metadados oficiais.
- **Falha fechada:** Em caso de divergência de hash, excluir o arquivo temporário imediatamente, abortar a operação e registrar o incidente na auditoria.
- **Arquivos locais sem correspondência:** `.jar` presentes no servidor cujo hash não corresponda a nenhuma versão no Modrinth devem ser rotulados como `origem manual / não verificada` — nunca assumir compatibilidade ou autenticidade pelo nome do arquivo.

---

## 4. Isolamento entre Servidores, Controle de Concorrência e Auditoria

### 4.1 Isolamento entre servidores

- Toda operação no BFF exige `server_id` explícito e validado contra o escopo do usuário autenticado.
- Metadados no SQLite do Hub (inventário de mods/plugins, histórico de operações, mapeamentos `playit.gg`) devem ser particionados por `server_id` com chave estrangeira/índice obrigatório, impedindo consultas ou atualizações sem filtro de `server_id`.
- Diretórios de staging temporários devem ser isolados por `(server_id, operation_id)` e limpos no `finally` (tanto em sucesso quanto em falha).
- Ações destrutivas (atualização de loader, importação `.mrpack` em servidor existente, remoção de mod com dados persistentes) exigem backup prévio pelo Crafty específico daquele `server_id` e confirmação explícita do usuário; falhas nunca podem ser anunciadas como revertidas sem confirmação real da restauração.

### 4.2 Limitação de operações simultâneas por servidor

- Implementar trava lógica exclusiva por `server_id` no BFF (lock assíncrono em memória + registro de operação ativa no SQLite do Hub para visibilidade e detecção de travas órfãs em reinício) para toda operação mutável pesada ou destrutiva:
  - instalação, atualização ou remoção de mods/plugins;
  - atualização/troca de loader;
  - importação de modpack `.mrpack`;
  - criação/restauração de backup disparada pelo Hub;
  - operações de escrita/extração em lote no gerenciador de arquivos.
- Requisições concorrentes para o mesmo `server_id` devem receber `409 Conflict` com identificação da operação em andamento, sem interferir em operações de outros servidores.

### 4.3 Auditoria de ações sensíveis

- **Dupla camada:** Preservar a trilha de auditoria nativa do Crafty (`audit_log`) e manter uma tabela dedicada e **append-only** no SQLite do Hub para operações próprias do Hub e do BFF.
- **Eventos obrigatoriamente auditados:** login (sucesso/falha/cooldown), logout, ações de ciclo de vida (`start`/`stop`/`restart`/`kill`), envio de comandos `stdin`, criação/edição/upload/exclusão de arquivos, criação/restauração/exclusão de backups, instalação/atualização/remoção de mods e plugins, operações de loader e `.mrpack`, alterações de usuários/papéis e falhas de autorização ou integridade (hash inválido, tentativa de path traversal, domínio bloqueado).
- **Campos mínimos por evento:** `event_id`, `timestamp_utc`, `user_id` (Crafty), `source_ip`, `server_id` (quando aplicável), `action`, `target` (caminho relativo, projeto/versão, hash SHA-512), `outcome` (`ok` / `denied` / `error`), `reason_code`.
- **Higiene de logs:** Jamais registrar senhas, códigos TOTP, cookies, JWTs, API keys, cabeçalhos `Authorization` ou corpo bruto de login em logs estruturados ou na tabela de auditoria.

---

## 5. Exposição Segura e Política para `playit.gg`

### 5.1 Acesso administrativo (HTTPS + autenticação)

- **HTTPS obrigatório:** O acesso ao Minecraft Hub fora de `localhost` deve ocorrer exclusivamente via HTTPS (`TLS 1.2+` / `WSS`) terminado em proxy reverso dedicado (ex.: Caddy, Nginx ou Traefik) ou sobre rede privada autenticada (ex.: VPN / Tailscale).
- **Sem exposição pública desprotegida:** Não publicar a porta do BFF nem a porta do Crafty diretamente em `0.0.0.0` na internet. Caso o proprietário opte futuramente por expor o Hub via domínio público, exigir proxy reverso com TLS válido, cabeçalhos de segurança (`Strict-Transport-Security`, `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`), rate-limiting na borda e MFA/TOTP habilitado para administradores no Crafty.
- **Ambiente de produção protegido:** Proibido conectar, modificar, reiniciar ou montar volumes da instância de produção do Crafty durante desenvolvimento e testes sem autorização explícita do proprietário.

### 5.2 Túnel `playit.gg`

- **Separação estrita de planos (dados do jogo ≠ plano administrativo):** O túnel `playit.gg` utilizado para jogadores acessarem os servidores Minecraft **NUNCA** deve ser tratado, reutilizado ou sugerido como túnel administrativo para o Minecraft Hub ou para o Crafty Controller.
- **Escopo seguro na v1 (Fase 5):** A integração com `playit.gg` será apenas de leitura ou associação manual assistida (exibição do endereço de conexão do jogo no dashboard). É proibido recriar túneis automaticamente ou alterar portas/regras de rede sem autorização explícita.

---

## 6. Matriz: Verificado vs. Requisito de Desenho vs. Ainda Não Testado

| Área / Controle | Estado atual | Evidência / Pendência |
|---|---|---|
| Modelo de permissões (`EnumPermissionsServer`, `EnumPermissionsCrafty`) e API v2 do Crafty | **Verificado em código-fonte** | Inspecionado em `ref-crafty-4` (`v4.9.0`: `server_permissions.py`, `crafty_permissions.py`, `files.py`, `stdin.py`). |
| Comportamento de auth/CORS/XSRF/WS/cooldown do Crafty v4.9.0 | **Verificado em código-fonte** | Inspecionado em `base_handler.py`, `base_api_handler.py`, `login.py`, `websocket_handler.py`, `websocket_manager.py`. |
| Sessão BFF (`HttpOnly`/`Secure`/`SameSite`), armazenamento de token só no backend e proteção CSRF | **Requisito de desenho — Não testado** | Implementar e testar na Fase 1 (incluindo teste de ausência do token do Crafty no cliente e bloqueio CSRF). |
| Ponte WebSocket por sessão de usuário com validação de `Origin` e permissão por `server_id` | **Requisito de desenho — Não testado** | Implementar e testar na Fase 1/2 contra instância Crafty de testes em Docker. |
| Rate-limiting no BFF contra força bruta e DoS de cooldown no Crafty | **Requisito de desenho — Não testado** | Implementar e testar na Fase 1. |
| Execução não-root, ausência de `/var/run/docker.sock`, `cap_drop: [ALL]` e rede Docker interna | **Requisito de desenho — Não testado** | Definir e validar nos Dockerfiles e `docker-compose` de teste na Fase 1. |
| Proteção contra path traversal, symlinks e separação `mods/` vs `plugins/` | **Requisito de desenho — Não testado** | Implementar e validar com testes negativos dedicados na Fase 2/3. |
| Allowlist de domínios, anti-SSRF, verificação de hash `SHA-512` e proteção contra Zip Slip / Zip Bomb em `.mrpack` | **Requisito de desenho — Não testado** | Implementar e validar com fixtures maliciosas controladas na Fase 3/4. |
| Trava de concorrência por `server_id` e trilha de auditoria append-only no SQLite do Hub | **Requisito de desenho — Não testado** | Implementar e testar concorrência e cobertura de auditoria na Fase 1–3. |
| Implantação HTTPS, firewall e configuração real no Ubuntu Server de produção (versão real do Crafty, volumes e `playit.gg`) | **Não investigado / Não testado** | Fora do escopo local da Fase 0; depende de inspeção autorizada do servidor Ubuntu antes da Fase 5. |

---

## 7. Riscos Iniciais para Acompanhamento nas Próximas Fases

1. **Risco Alto — Ponte WebSocket sem isolamento de usuário:** Se a Fase 1/2 abrir um único WS upstream compartilhado ou não validar permissão `TERMINAL`/`LOGS` por `server_id`, usuários sem permissão podem ler logs/console de outros servidores.
2. **Risco Alto — DoS de login no Crafty via IP do BFF:** Sem rate-limiting por IP real no BFF, 3 tentativas inválidas em 3 minutos podem acionar o cooldown do Crafty para todo o Hub.
3. **Risco Alto — Extração `.mrpack` e downloads externos (Fase 3/4):** URLs arbitrárias em `modrinth.index.json`, redirecionamentos para rede interna (SSRF), Zip Slip e Zip Bomb são vetores críticos se não forem bloqueados desde a primeira versão do downloader.
4. **Risco Médio — Divergência entre Crafty `v4.9.0` e a versão real de produção:** A versão instalada no Ubuntu Server ainda não foi inspecionada; diferenças de endpoint, formato de cookie ou permissões precisarão ser revalidadas antes da implantação.
5. **Risco Médio — Permissão de volumes sem `root`:** Se o Hub precisar ler/gravar arquivos diretamente em volumes compartilhados com o Crafty (em vez de usar 100% a API de arquivos do Crafty), o mapeamento de UID/GID precisará ser desenhado com cuidado para não incentivar execução como `root`.