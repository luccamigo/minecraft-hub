# =============================================================================
# Minecraft Hub - Instalador interativo (Windows / PowerShell)
# =============================================================================
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "`n=== Instalador do Minecraft Hub ===" -ForegroundColor Cyan

# 1. Verificar Docker e Docker Compose
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Host "[erro] Docker não encontrado. Instale o Docker Desktop: https://www.docker.com/products/docker-desktop/" -ForegroundColor Red
    exit 1
}
try {
    docker compose version | Out-Null
    docker info | Out-Null
} catch {
    Write-Host "[erro] Docker Desktop não está rodando ou Docker Compose v2 indisponível. Abra o Docker Desktop e tente novamente." -ForegroundColor Red
    exit 1
}
Write-Host "[ok] Docker e Docker Compose prontos." -ForegroundColor Green

# 2. Verificar .env existente
if (Test-Path ".env") {
    Write-Host "[aviso] Já existe um arquivo .env nesta pasta." -ForegroundColor Yellow
    $overwrite = Read-Host "Deseja reconfigurar (o atual será salvo em .env.bak)? [s/N]"
    if ($overwrite -match '^(s|sim)$') {
        Copy-Item ".env" ".env.bak" -Force
        Write-Host "[ok] Backup salvo em .env.bak" -ForegroundColor Green
    } else {
        Write-Host "[info] Mantendo .env atual e subindo os containers..." -ForegroundColor Cyan
        docker compose up -d --build
        Write-Host "[ok] Minecraft Hub atualizado e iniciado!" -ForegroundColor Green
        exit 0
    }
}

# 3. Modo de instalação
Write-Host "`nComo você deseja rodar o Minecraft Hub?" -ForegroundColor White
Write-Host "  1) Tudo pronto - instalar Crafty Controller 4 + Minecraft Hub juntos (recomendado para começar)"
Write-Host "  2) Conectar a um Crafty Controller 4 já existente"
$mode = Read-Host "Escolha [1/2] (padrão: 1)"
if ([string]::IsNullOrWhiteSpace($mode)) { $mode = "1" }

$composeProfiles = ""
$craftyBaseUrl = "https://crafty:8443"
$craftyVerifyTls = "false"
$craftyMcPort = "25565"

if ($mode -eq "1") {
    $composeProfiles = "crafty"
    $inputMcPort = Read-Host "Porta do servidor Minecraft [25565]"
    if (-not [string]::IsNullOrWhiteSpace($inputMcPort)) { $craftyMcPort = $inputMcPort.Trim() }
} elseif ($mode -eq "2") {
    Write-Host "`nInforme a URL do seu Crafty Controller 4."
    Write-Host "  Exemplos: https://host.docker.internal:8443 (mesma máquina) ou https://192.168.1.50:8443"
    $inputUrl = Read-Host "CRAFTY_BASE_URL [https://host.docker.internal:8443]"
    $craftyBaseUrl = if ([string]::IsNullOrWhiteSpace($inputUrl)) { "https://host.docker.internal:8443" } else { $inputUrl.Trim() }
    $inputTls = Read-Host "Validar certificado TLS/HTTPS do Crafty? (marque 'n' se for autoassinado) [s/N]"
    $craftyVerifyTls = if ($inputTls -match '^(s|sim)$') { "true" } else { "false" }
} else {
    Write-Host "[erro] Opção inválida: $mode (use 1 ou 2)." -ForegroundColor Red
    exit 1
}

# 4. Rede e porta do painel
Write-Host "`nAcesso ao painel web:" -ForegroundColor White
Write-Host "  1) Apenas nesta máquina (127.0.0.1 - mais seguro para testes locais)"
Write-Host "  2) Rede local / servidor (0.0.0.0 - acessível por outros dispositivos na LAN/Tailscale)"
$netChoice = Read-Host "Escolha [1/2] (padrão: 1)"
$hubBind = if ($netChoice -eq "2") { "0.0.0.0" } else { "127.0.0.1" }

$inputPort = Read-Host "Porta do Minecraft Hub [8080]"
$hubPort = if ([string]::IsNullOrWhiteSpace($inputPort)) { "8080" } else { $inputPort.Trim() }

$inputTz = Read-Host "Fuso horário (TZ) [America/Sao_Paulo]"
$tzValue = if ([string]::IsNullOrWhiteSpace($inputTz)) { "America/Sao_Paulo" } else { $inputTz.Trim() }

# 5. Gravar .env
$envContent = @"
# Gerado por install.ps1
COMPOSE_PROFILES=$composeProfiles
HUB_BIND=$hubBind
HUB_PORT=$hubPort
TZ=$tzValue

CRAFTY_BASE_URL=$craftyBaseUrl
CRAFTY_VERIFY_TLS=$craftyVerifyTls
HUB_COOKIE_SECURE=false
HUB_SESSION_TTL_SECONDS=28800
HUB_CORS_ORIGINS=http://127.0.0.1:$hubPort,http://localhost:$hubPort

CRAFTY_IMAGE=registry.gitlab.com/crafty-controller/crafty-4:4.9.0
CRAFTY_BIND=127.0.0.1
CRAFTY_HTTP_PORT=18000
CRAFTY_HTTPS_PORT=18443
CRAFTY_MC_PORT=$craftyMcPort
"@

[System.IO.File]::WriteAllText((Join-Path $PSScriptRoot ".env"), $envContent, (New-Object System.Text.UTF8Encoding $false))
Write-Host "[ok] Arquivo .env criado." -ForegroundColor Green

# 6. Build e subida
Write-Host "[info] Construindo imagens e subindo containers (pode levar 1-3 minutos na primeira vez)..." -ForegroundColor Cyan
docker compose up -d --build

# 7. Aguardar saúde da API
Write-Host "[info] Aguardando a API responder..." -ForegroundColor Cyan
$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    try {
        docker exec minecraft-hub-api python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=3)" 2>$null
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
    } catch {}
    Start-Sleep -Seconds 2
}

if ($ready) {
    Write-Host "[ok] Minecraft Hub está no ar!" -ForegroundColor Green
} else {
    Write-Host "[aviso] A API ainda está inicializando. Verifique com: docker compose logs -f api" -ForegroundColor Yellow
}

Write-Host "`n=== Próximos passos ===" -ForegroundColor Cyan
Write-Host "  * Abra no navegador: http://localhost:$hubPort" -ForegroundColor Green
if ($hubBind -eq "0.0.0.0") {
    Write-Host "  * Na rede local/Tailscale: http://<IP-DO-SERVIDOR>:$hubPort" -ForegroundColor Green
}
if ($mode -eq "1") {
    Write-Host "  * Aguarde ~30s na 1ª inicialização do Crafty e pegue o login inicial com:"
    Write-Host "    docker exec minecraft-hub-crafty cat /crafty/app/config/default-creds.txt" -ForegroundColor Cyan
    Write-Host "  * Use esse usuário e senha para entrar no Minecraft Hub."
} else {
    Write-Host "  * Entre no Minecraft Hub usando seu usuário e senha do Crafty Controller 4."
}
Write-Host "  * Para parar: docker compose down`n"
