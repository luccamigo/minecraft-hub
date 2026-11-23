# Matriz de Paridade — Crafty Controller v4.9.0

Auditoria baseada no código-fonte oficial `crafty-controller/crafty-4` tag `v4.9.0` (`app/classes/web/routes/api/api_handlers.py` e `app/classes/web/websocket_handler.py`).

Estados: `não investigado`, `identificado`, `em desenvolvimento`, `implementado`, `validado`, `bloqueado`.

| ID | Funcionalidade | Comportamento esperado | Origem no Crafty v4.9.0 | Estratégia | Estado | Testes necessários | Evidência |
|---|---|---|---|---|---|---|---|
| CP-01 | Autenticação (login/tokens) | Login com usuário/senha, invalidação de tokens, suporte a TOTP e Passkey | `/api/v2/auth/login`, `/invalidate_tokens`, `/auth/passkey/*`, `/users/*/totp/*` | Proxy BFF com sessão HttpOnly | identificado | Unitário + integração com Crafty teste | — |
| CP-02 | Listagem e status de servidores | Listar servidores visíveis ao usuário e status online/offline | `GET /api/v2/servers`, `GET /api/v2/servers/status` | Proxy BFF | identificado | Integração com servidor fictício | — |
| CP-03 | Detalhes, métricas e histórico | CPU, RAM, jogadores, versão e histórico de telemetria | `GET /api/v2/servers/{id}`, `/stats`, `/history` | Proxy BFF | identificado | Integração | — |
| CP-04 | Criação, importação, clonagem e remoção | Criar/importar/clonar/remover servidor com confirmação explícita | `POST/DELETE /api/v2/servers/*`, `/action/clone_server`, `/import/archive/select` | Proxy BFF | identificado | Integração em servidor descartável | — |
| CP-05 | Ciclo de vida (iniciar/parar/reiniciar/EULA) | Iniciar, parar, reiniciar, matar processo e aceitar EULA | `POST /api/v2/servers/{id}/action/{action}` | Proxy BFF | identificado | Integração + verificação de permissão | — |
| CP-06 | Console interativo e envio de comandos | Stream de logs em tempo real e envio de comandos stdin | `GET /api/v2/servers/{id}/logs`, `POST /stdin`, WebSocket (`websocket_handler.py`) | Ponte WS no BFF + proxy REST | identificado | Integração WS + comando real | — |
| CP-07 | Configurações e parâmetros Java | Ler/editar comando de execução, memória, porta e propriedades | `PATCH /api/v2/servers/{id}`, `PATCH /files` (`server.properties`) | Proxy BFF | identificado | Integração | — |
| CP-08 | Gerenciador de arquivos | Listar, ler, criar, editar, upload, download, zip/unzip, mover, copiar, excluir | `/api/v2/servers/{id}/files/*`, `/files/upload` | Proxy BFF com proteção contra path traversal | identificado | Integração + testes de segurança | — |
| CP-09 | Backups e restauração | Listar, criar, configurar, baixar, restaurar e excluir backups | `/api/v2/servers/{id}/backups/*` | Proxy BFF + integração com política de segurança | identificado | Integração + teste real de restauração | — |
| CP-10 | Tarefas agendadas | Criar, listar, editar, encadear e remover agendamentos | `/api/v2/servers/{id}/tasks/*` | Proxy BFF | identificado | Integração | — |
| CP-11 | Usuários, papéis e permissões | Gerenciar usuários, roles, permissões por servidor e chaves de API | `/api/v2/users/*`, `/api/v2/roles/*`, `/servers/{id}/users` | Proxy BFF respeitando RBAC do Crafty | identificado | Teste de autorização (negativo e positivo) | — |
| CP-12 | Webhooks e notificações | Configurar webhooks por servidor | `/api/v2/servers/{id}/webhook/*` | Proxy BFF | identificado | Integração | — |
| CP-13 | Estatísticas do host e logs do Crafty | CPU/RAM/disco do host, logs internos e cache de JARs | `/api/v2/crafty/stats`, `/logs/*`, `/JarCache`, `/config` | Proxy BFF (somente admin) | identificado | Integração + verificação de permissão | — |
| CP-14 | Perfil público e avatares | Visualização pública do servidor e foto de perfil | `/servers/{id}/public`, `/users/*/pfp`, `/public` | Proxy BFF | identificado | Baixa prioridade (Fase 2 final) | — |
