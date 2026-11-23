# Gerenciamento de Mods, Plugins, Loaders e Modpacks

Estado: **Especificação inicial (Fase 0 — não implementado)**.

## 1. Princípios obrigatórios

- **Identificação por hash, nunca só por nome de arquivo:** cada `.jar` instalado tem seus hashes `SHA-512` e `SHA-1` calculados e consultados na API v2 do Modrinth (`POST /v2/version_files`). Arquivos sem correspondência são marcados como `origem manual / não verificada`.
- **Compatibilidade verificada:** nenhum mod ou plugin é marcado como compatível sem corresponder explicitamente à versão do Minecraft e ao loader do servidor.
- **Proteção contra mods exclusivos de cliente:** mods com `server_side: "unsupported"` (ou `env.server == "unsupported"` em `.mrpack`) são bloqueados para instalação automática no servidor.
- **Separação entre mods e plugins:** servidores `Paper`/`Purpur`/`Spigot` usam diretório `plugins/` e projeto tipo `plugin`; servidores `Fabric`/`Forge`/`NeoForge` usam `mods/` e projeto tipo `mod`. Nunca misturar os dois fluxos.

## 2. Fluxo de Mods e Plugins (Fase 3)

1. Detectar software, versão do Minecraft e loader do servidor selecionado.
2. Pesquisar na API pública do Modrinth (`GET /v2/search`) filtrando por `versions`, `categories` (loader), `project_type` (`mod` ou `plugin`) e compatibilidade `server_side`.
3. Resolver dependências declaradas na versão selecionada:
   - `required`: incluir no plano de instalação (mostrando ao usuário antes de confirmar).
   - `optional`: alertar sem instalar à força.
   - `incompatible`: bloquear e exibir o conflito.
4. Validar URL de origem (domínios oficiais do Modrinth), baixar para área temporária, conferir hash `SHA-512` e mover atomicamente para a pasta do servidor.
5. Registrar operação (quem, quando, arquivo, hash, versão anterior) no SQLite do Hub.

## 3. Gerenciamento de Loaders (Fase 4)

Loaders alvo iniciais: **Vanilla, Fabric, Forge, NeoForge, Paper, Purpur, Spigot** (Quilt avaliado em investigação posterior).

- Troca/atualização de loader exige **pré-verificação obrigatória**:
  1. Servidor parado.
  2. Requisito de versão do Java compatível com a versão alvo do Minecraft.
  3. Varredura dos mods instalados para apontar incompatibilidades antes da troca.
  4. Backup validado pelo Crafty antes de aplicar mudanças.
- **Proibido na v1:** conversão automática entre loaders diferentes (ex.: Forge → Fabric ou Forge → NeoForge).

## 4. Modpacks `.mrpack` (Fase 4)

1. Ler `modrinth.index.json` no pacote ZIP `.mrpack`.
2. Extrair `dependencies` (versão do Minecraft e loader), `files` (com `hashes.sha512`, `hashes.sha1`, `env.server` e `downloads`) e pastas `overrides/` / `server-overrides/`.
3. Ignorar arquivos com `env.server == "unsupported"` e validar path traversal em todos os caminhos do ZIP.
4. Baixar com barra de progresso, validar hashes, registrar falhas sem declarar sucesso parcial como completo, e oferecer rollback para o backup prévio em caso de erro.
