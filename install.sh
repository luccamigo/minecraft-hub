#!/usr/bin/env bash
# =============================================================================
# Minecraft Hub — Instalador interativo (Linux / macOS / Servidor)
# =============================================================================
set -euo pipefail

cd "$(dirname "$0")"

BOLD='\033[1m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
RED='\033[0;31m'
NC='\033[0m'

info()  { printf "${CYAN}[info]${NC} %s\n" "$1"; }
ok()    { printf "${GREEN}[ok]${NC} %s\n" "$1"; }
warn()  { printf "${YELLOW}[aviso]${NC} %s\n" "$1"; }
fail()  { printf "${RED}[erro]${NC} %s\n" "$1" >&2; exit 1; }

printf "\n${BOLD}=== Instalador do Minecraft Hub ===${NC}\n\n"

# 1. Verificar Docker e Docker Compose
if ! command -v docker >/dev/null 2>&1; then
  fail "Docker não encontrado. Instale o Docker primeiro: https://docs.docker.com/engine/install/"
fi
if ! docker compose version >/dev/null 2>&1; then
  fail "Docker Compose v2 não encontrado. Atualize o Docker para usar 'docker compose'."
fi
if ! docker info >/dev/null 2>&1; then
  fail "O daemon do Docker não está respondendo. Inicie o serviço do Docker e tente novamente."
fi
ok "Docker e Docker Compose prontos."

# 2. Backup de .env anterior, se existir
if [ -f .env ]; then
  warn "Já existe um arquivo .env nesta pasta."
  read -r -p "Deseja reconfigurar (o atual será salvo em .env.bak)? [s/N]: " OVERWRITE
  case "${OVERWRITE:-N}" in
    s|S|sim|SIM)
      cp .env .env.bak
      ok "Backup salvo em .env.bak"
      ;;
    *)
      info "Mantendo .env atual e subindo os containers..."
      docker compose up -d --build
      ok "Minecraft Hub atualizado e iniciado!"
      exit 0
      ;;
  esac
fi

# 3. Escolher modo de instalação
printf "\n${BOLD}Como você deseja rodar o Minecraft Hub?${NC}\n"
printf "  1) Tudo pronto — instalar Crafty Controller 4 + Minecraft Hub juntos (recomendado para começar)\n"
printf "  2) Conectar a um Crafty Controller 4 já existente\n"
read -r -p "Escolha [1/2] (padrão: 1): " MODE
MODE="${MODE:-1}"

COMPOSE_PROFILES=""
CRAFTY_BASE_URL="https://crafty:8443"
CRAFTY_VERIFY_TLS="false"
CRAFTY_MC_PORT="25565"

if [ "$MODE" = "1" ]; then
  COMPOSE_PROFILES="crafty"
  CRAFTY_BASE_URL="https://crafty:8443"
  read -r -p "Porta do servidor Minecraft [25565]: " INPUT_MC_PORT
  CRAFTY_MC_PORT="${INPUT_MC_PORT:-25565}"
elif [ "$MODE" = "2" ]; then
  printf "\nInforme a URL do seu Crafty Controller 4.\n"
  printf "  Exemplos: https://host.docker.internal:8443 (mesma máquina) ou https://192.168.1.50:8443\n"
  read -r -p "CRAFTY_BASE_URL [https://host.docker.internal:8443]: " INPUT_URL
  CRAFTY_BASE_URL="${INPUT_URL:-https://host.docker.internal:8443}"
  read -r -p "Validar certificado TLS/HTTPS do Crafty? (marque 'n' se for autoassinado) [s/N]: " INPUT_TLS
  case "${INPUT_TLS:-N}" in
    s|S|sim|SIM) CRAFTY_VERIFY_TLS="true" ;;
    *) CRAFTY_VERIFY_TLS="false" ;;
  esac
else
  fail "Opção inválida: $MODE (use 1 ou 2)."
fi

# 4. Rede e porta do painel
printf "\n${BOLD}Acesso ao painel web:${NC}\n"
printf "  1) Apenas nesta máquina (127.0.0.1 — mais seguro para testes locais)\n"
printf "  2) Rede local / servidor (0.0.0.0 — acessível por outros dispositivos na LAN/Tailscale)\n"
read -r -p "Escolha [1/2] (padrão: 1): " NET_CHOICE
if [ "${NET_CHOICE:-1}" = "2" ]; then
  HUB_BIND="0.0.0.0"
else
  HUB_BIND="127.0.0.1"
fi

read -r -p "Porta do Minecraft Hub [8080]: " INPUT_PORT
HUB_PORT="${INPUT_PORT:-8080}"

read -r -p "Fuso horário (TZ) [America/Sao_Paulo]: " INPUT_TZ
TZ_VALUE="${INPUT_TZ:-America/Sao_Paulo}"

# 5. Gerar arquivo .env
cat > .env <<EOF
# Gerado por install.sh
COMPOSE_PROFILES=${COMPOSE_PROFILES}
HUB_BIND=${HUB_BIND}
HUB_PORT=${HUB_PORT}
TZ=${TZ_VALUE}

CRAFTY_BASE_URL=${CRAFTY_BASE_URL}
CRAFTY_VERIFY_TLS=${CRAFTY_VERIFY_TLS}
HUB_COOKIE_SECURE=false
HUB_SESSION_TTL_SECONDS=28800
HUB_CORS_ORIGINS=http://127.0.0.1:${HUB_PORT},http://localhost:${HUB_PORT}

CRAFTY_IMAGE=registry.gitlab.com/crafty-controller/crafty-4:4.9.0
CRAFTY_BIND=127.0.0.1
CRAFTY_HTTP_PORT=18000
CRAFTY_HTTPS_PORT=18443
CRAFTY_MC_PORT=${CRAFTY_MC_PORT}
EOF

chmod 600 .env
ok "Arquivo .env criado com permissão restrita (600)."

# 6. Build e subida
info "Construindo imagens e subindo containers (pode levar 1-3 minutos na primeira vez)..."
docker compose up -d --build

# 7. Aguardar saúde da API
info "Aguardando a API responder..."
READY=0
for _ in $(seq 1 30); do
  if docker exec minecraft-hub-api python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=3)" >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 2
done

if [ "$READY" -ne 1 ]; then
  warn "A API ainda está inicializando. Verifique os logs com: docker compose logs -f api"
else
  ok "Minecraft Hub está no ar!"
fi

printf "\n${BOLD}=== Próximos passos ===${NC}\n"
printf "  • Abra no navegador: ${GREEN}http://localhost:${HUB_PORT}${NC}\n"
if [ "$HUB_BIND" = "0.0.0.0" ]; then
  printf "  • Na rede local/Tailscale: ${GREEN}http://<IP-DO-SERVIDOR>:${HUB_PORT}${NC}\n"
fi
if [ "$MODE" = "1" ]; then
  printf "  • Aguarde ~30s na 1ª inicialização do Crafty e pegue o login inicial com:\n"
  printf "    ${CYAN}docker exec minecraft-hub-crafty cat /crafty/app/config/default-creds.txt${NC}\n"
  printf "  • Use esse usuário e senha para entrar no Minecraft Hub.\n"
else
  printf "  • Entre no Minecraft Hub usando seu usuário e senha do Crafty Controller 4.\n"
fi
printf "  • Para parar: ${CYAN}docker compose down${NC}\n\n"
