# Implantação e Operação — Minecraft Hub

Estado: **Fase 0/1 (especificação da implantação alvo e ambiente local; nenhuma conexão ou alteração realizada no Ubuntu Server de produção)**.
Decisão arquitetural de referência: [ADR-001](DECISIONS/ADR-001-arquitetura-crafty.md) e [ARCHITECTURE.md](ARCHITECTURE.md).

---

## 1. Princípios obrigatórios de operação

1. **Produção intacta por padrão:** a instância atual do Crafty Controller no Ubuntu Server não deve ser modificada, reiniciada, atualizada ou substituída sem autorização explícita do proprietário.
2. **Abordagem B (acoplamento não destrutivo):** o Crafty 4 oficial permanece como motor dos servidores Minecraft e como fallback operacional independente. O Minecraft Hub adiciona apenas o BFF (`apps/api`, FastAPI) e o frontend (`apps/web`, React/Vite).
3. **Privilégio mínimo:**
   - **Nunca** montar `/var/run/docker.sock` nos containers do Minecraft Hub.
   - Os novos serviços (`api` e `web`) devem rodar como usuário não-root.
   - Credenciais e tokens do Crafty ficam exclusivamente no backend (`api`), nunca no navegador.
4. **Exposição segura:**
   - Não expor o painel administrativo diretamente à internet sem HTTPS, autenticação obrigatória e controle de acesso (ex.: reverse proxy com TLS + VPN/Tailscale ou lista de permissão).
   - O túnel `playit.gg` usado pelos jogadores para entrar no Minecraft **não** deve ser tratado nem reutilizado como túnel de administração do Hub.

---

## 2. Ambiente local de desenvolvimento

O arquivo [docker/docker-compose.dev.yml](../docker/docker-compose.dev.yml) sobe uma instância **isolada e descartável** do Crafty 4 para desenvolvimento e testes locais:

- **Imagem oficial:** `registry.gitlab.com/crafty-controller/crafty-4:4.9.0` (tag `4.9.0` confirmada no GitLab Container Registry; pode ser sobrescrita por `CRAFTY_IMAGE`).
- **Portas locais (bind apenas em `127.0.0.1`):**
  - `127.0.0.1:18443 -> 8443` (HTTPS: interface Crafty, API v2 e WebSocket)
  - `127.0.0.1:18000 -> 8000` (HTTP)
  - `127.0.0.1:25565 -> 25565` (porta de teste para servidor Minecraft fictício)
- **Volumes descartáveis:** todos mapeados em `docker/dev-data/crafty/...`, diretório já ignorado em `.gitignore`.
- **Healthcheck:** verifica `https://127.0.0.1:8443/login` usando `python3` presente na imagem oficial (o `Dockerfile` do Crafty 4 não instala `curl`).

### Comandos locais

```bash
# 1. Preparar variáveis locais (sem segredos de produção)
cp .env.example .env

# 2. Validar sintaxe e interpolação do Compose
docker compose -f docker/docker-compose.dev.yml config

# 3. Subir o Crafty isolado de desenvolvimento
docker compose -f docker/docker-compose.dev.yml up -d crafty

# 4. Acompanhar saúde e logs iniciais (inclui senha inicial gerada pelo Crafty)
docker compose -f docker/docker-compose.dev.yml ps
docker compose -f docker/docker-compose.dev.yml logs -f crafty

# 5. Encerrar mantendo dados de teste
docker compose -f docker/docker-compose.dev.yml down

# 6. Limpar completamente o ambiente descartável (NUNCA usar em produção)
docker compose -f docker/docker-compose.dev.yml down
rm -rf docker/dev-data
```

Na Fase 1, os serviços `api` e `web` (hoje comentados como placeholders com `profiles: ["app"]`) serão ativados para integração ponta a ponta com este Crafty de teste.

---

## 3. Implantação alvo no Ubuntu Server (Docker Compose)

Quando o projeto atingir estágio candidato à implantação e o proprietário autorizar:

1. **Integração com o Crafty existente (sem substituir):**
   - Criar um `docker-compose.prod.yml` dedicado ao Minecraft Hub (`api` e `web`), conectado à mesma rede Docker bridge onde o container do Crafty já opera (via `networks.<rede_crafty>: external: true`), alcançando o Crafty por nome de serviço interno (ex.: `https://crafty:8443`).
   - O container de produção do Crafty não precisa ser recriado, a menos que hoje esteja em rede `host` ou sem rede bridge compartilhável — ponto a verificar no levantamento autorizado (seção 8).
2. **Reverse proxy e TLS:**
   - Publicar apenas o frontend/proxy na rede interna ou atrás de proxy reverso com TLS (ex.: Caddy ou Nginx).
   - O BFF (`api`) não precisa expor porta pública no host; o proxy reverso encaminha `/api/*` e `/ws/*` para `api:8080` e os arquivos estáticos para `web`.
   - Configurar cabeçalhos de proxy (`X-Forwarded-Proto`, `X-Forwarded-For`, upgrade WebSocket) para que cookies `Secure` e conexões `/ws/*` funcionem corretamente.
3. **Política de reinício e saúde:**
   - `restart: unless-stopped` para `api` e `web`.
   - Healthchecks ativos em `/api/health` (BFF) e no Crafty, com monitoramento periódico de logs estruturados.

---

## 4. Volumes persistentes

| Componente | Caminho no container | Tipo / destino alvo no host | Finalidade |
|---|---|---|---|
| Crafty (já existente) | `/crafty/servers` | Volume/bind existente do Ubuntu Server | Mundos, JARs, mods, plugins e configs dos servidores Minecraft |
| Crafty (já existente) | `/crafty/backups` | Volume/bind existente do Ubuntu Server | Backups gerados pelo Crafty |
| Crafty (já existente) | `/crafty/app/config` | Volume/bind existente do Ubuntu Server | Banco SQLite do Crafty, certificados e configuração |
| Crafty (já existente) | `/crafty/logs` | Volume/bind existente do Ubuntu Server | Logs do Crafty |
| Crafty (já existente) | `/crafty/import` | Volume/bind existente do Ubuntu Server | Importação de servidores |
| Minecraft Hub BFF (`api`) | `/app/data` | Volume local dedicado (ex.: `/srv/minecraft-hub/data`) | Banco `hub.sqlite3` (modo WAL) com inventário de mods/hashes, histórico de operações e mapa de túneis |

Regras para volumes:
- O `hub.sqlite3` deve ficar em disco local (nunca em compartilhamento de rede/NFS) para segurança do modo WAL do SQLite.
- Recriar containers `api` ou `web` não pode apagar `/app/data`.
- O BFF só deve escrever em arquivos de servidores via API do Crafty ou, se algum fluxo futuro exigir acesso controlado a diretórios, após validação explícita de caminho (anti path traversal) e trava por `server_id`.

---

## 5. Variáveis de ambiente e segredos

A referência completa de variáveis está em [.env.example](../.env.example).

Regras para produção:
- Manter o `.env` real fora do repositório Git, com permissão restrita no host (`chmod 0600 .env`, dono dedicado).
- Gerar `HUB_SESSION_SECRET` com gerador criptográfico (ex.: `openssl rand -hex 32`).
- Definir `APP_ENV=production` e `HUB_SESSION_COOKIE_SECURE=true`.
- Configurar `CRAFTY_VERIFY_SSL=true` com o certificado/CA do Crafty confiado pelo container `api` (ou documentar explicitamente a exceção caso o Crafty use certificado autoassinado em rede interna fechada).
- Nunca registrar tokens, senhas ou cookies em logs.

---

## 6. Backup e restauração

### O que precisa de backup
1. **Servidores e configuração do Crafty:** utilizar prioritariamente o mecanismo nativo de backup do Crafty antes de qualquer operação destrutiva (atualização de loader, migração de versão, instalação de modpack, remoção de mods ligados a dados persistentes).
2. **Estado do Minecraft Hub (`/app/data/hub.sqlite3`):** realizar cópia consistente a quente via `sqlite3 /srv/minecraft-hub/data/hub.sqlite3 ".backup '/srv/minecraft-hub/backups/hub-YYYYMMDD-HHMM.sqlite3'"` (ou com o container `api` parado), preservando retenção e cópia fora do diretório ativo.

### Validação obrigatória
- Um backup só é considerado válido após verificação de integridade (`sqlite3 <arquivo> "PRAGMA integrity_check;"` para o banco do Hub; conferência do arquivo compactado para backups do Crafty).
- A restauração deve ser testada em ambiente isolado antes de qualquer operação de risco em produção.
- Uma falha de atualização nunca deve ser anunciada como revertida sem confirmação real da restauração.

---

## 7. Atualização (upgrade) e rollback

### Atualização segura
1. Fixar versões explícitas de imagem no `.env` / Compose (evitar `latest` sem controle em produção).
2. Executar backup consistente do `hub.sqlite3` (e dos servidores no Crafty, caso a atualização envolva o Crafty).
3. Baixar novas imagens: `docker compose -f docker-compose.prod.yml pull`.
4. Aplicar atualização: `docker compose -f docker-compose.prod.yml up -d`.
5. Validar:
   - `docker compose -f docker-compose.prod.yml ps` (todos `healthy`).
   - `GET /api/health` retornando status saudável e conectividade com o Crafty.
   - Verificação somente leitura na interface (login, listagem de servidores, status).

### Rollback
1. Restaurar as tags anteriores das imagens `api` e `web` no `.env` / Compose.
2. Recriar apenas os containers do Hub: `docker compose -f docker-compose.prod.yml up -d`.
3. Se houve migração de schema incompatível no `hub.sqlite3`, parar `api`, restaurar o backup pré-atualização validado e subir `api` novamente.
4. Confirmar saúde em `/api/health` e nos logs.
5. **Fallback imediato:** mesmo com o Minecraft Hub parado, o Crafty Controller oficial permanece intacto e operacional de forma independente.

---

## 8. Informações a coletar do Ubuntu Server (quando o Lucca autorizar)

Nenhuma das informações abaixo foi presumida ou consultada nesta fase local. Quando houver autorização explícita para inspeção somente leitura via SSH no Ubuntu Server, precisaremos coletar:

| # | Categoria | O que coletar | Por que é necessário |
|---|---|---|---|
| 1 | Sistema e Docker | Versão do Ubuntu Server, Docker Engine e Docker Compose (`docker version`, `docker compose version`), espaço em disco (`df -h`) e memória livre (`free -h`) | Garantir compatibilidade do Compose e folga para backups e novos containers |
| 2 | Compose atual do Crafty | Caminho e conteúdo do `docker-compose.yml` atual do Crafty (sem expor segredos) | Conectar o Hub sem alterar nem colidir com a stack atual |
| 3 | Versão exata do Crafty | Imagem, tag/digest e versão reportada pelo Crafty em execução | Validar aderência à referência auditada (`v4.9.0`) e à matriz de paridade |
| 4 | Volumes e permissões | Caminhos reais no host para `servers`, `backups`, `config`, `logs`, `import`, além de UID/GID e permissões | Definir política de backup e evitar qualquer conflito de permissão |
| 5 | Rede e portas | Rede(s) Docker do Crafty, portas publicadas no host, firewall (`ufw`/`nftables`) e se já existe reverse proxy/TLS (Nginx, Caddy, Traefik) | Definir comunicação interna `api -> crafty` e acesso HTTPS seguro ao Hub |
| 6 | Servidores Minecraft | Quantidade de servidores, versões do Minecraft e loaders em uso (Vanilla, Fabric, Forge, NeoForge, Paper, Purpur etc.) | Priorizar suporte de mods/plugins/loaders nas Fases 3 e 4 |
| 7 | `playit.gg` | Como o agente `playit.gg` roda (container Docker, serviço `systemd`, binário) e quais portas/túneis encaminha | Planejar a integração somente leitura da Fase 5 sem risco aos túneis existentes |
| 8 | Backups atuais | Política atual de backup do host/Crafty (frequência, destino, retenção, criptografia) | Alinhar o backup do `hub.sqlite3` e não conflitar com rotinas existentes |