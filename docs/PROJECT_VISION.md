# Visão do Produto — Minecraft Hub

- **Estado atual:** Fase 0 (especificação e documentação inicial; nenhuma funcionalidade implementada).
- **Decisão arquitetural vigente:** [ADR-001](DECISIONS/ADR-001-arquitetura-crafty.md) — Abordagem B (interface unificada React/TypeScript/Tailwind + FastAPI BFF integrados ao Crafty Controller 4 via API v2 e WebSocket).
- **Arquitetura de referência:** [ARCHITECTURE.md](ARCHITECTURE.md).

---

## 1. Ideia original

O **Minecraft Hub** é uma aplicação web unificada de gerenciamento de servidores Minecraft projetada para rodar em Ubuntu Server via Docker Compose ao lado do Crafty Controller 4.

O objetivo não é construir apenas um instalador avulso de mods nem reescrever o motor já maduro do Crafty. A proposta é oferecer uma **interface moderna e completa**, que preserve todas as operações do Crafty Controller e integre nativamente o gerenciamento de **mods, plugins, loaders, modpacks (`.mrpack`) e consulta de endereços externos (`playit.gg`)** em um único lugar.

---

## 2. Problema que resolve

Gerenciar múltiplos servidores Minecraft hoje exige alternar entre ferramentas e passos manuais desconectados:

| Dor operacional atual | Impacto para quem administra |
|---|---|
| Alternância entre o painel do Crafty, sites de mods/plugins (Modrinth), gerenciador de arquivos e painel do `playit.gg` | Fluxo fragmentado, muitos cliques e perda de contexto de qual servidor está sendo alterado. |
| Download e instalação manual de arquivos `.jar` nas pastas `mods/` ou `plugins/` | Alto risco de instalar versão incompatível com o Minecraft/loader, esquecer dependências obrigatórias ou colocar mod exclusivo de cliente no servidor. |
| Falta de rastreabilidade do que está instalado | Dificuldade para saber a origem, versão exata e atualizações disponíveis de cada arquivo `.jar`. |
| Atualização de loaders e importação de modpacks feitas manualmente | Risco de corromper o mundo ou quebrar a inicialização por incompatibilidade de Java, scripts ou mods, sem pré-verificação ou backup garantido. |
| Consulta manual de endereços de conexão (`playit.gg`) e sincronização de mods pelos amigos | Atrito para os jogadores entrarem no servidor e retrabalho de suporte para o proprietário. |

---

## 3. Usuários-alvo

1. **Proprietário / Administrador principal (Lucca)**
   - Mantém o servidor Ubuntu com Docker, múltiplos servidores Minecraft (Vanilla, modded e plugins) e túneis `playit.gg`.
   - Precisa administrar ciclo de vida, console, arquivos, backups, mods, plugins, loaders e modpacks com segurança, poucos cliques e zero risco à instância de produção atual.
2. **Operadores e moderadores autorizados (via papéis do Crafty)**
   - Pessoas com acesso restrito a servidores ou ações específicas (por exemplo, iniciar/parar, ver console e jogadores).
   - Precisam executar apenas o que suas permissões no Crafty autorizam, sem exposição de recursos administrativos globais.
3. **Jogadores / Amigos (beneficiários indiretos)**
   - Não administram o painel, mas dependem de servidores estáveis, endereço de conexão claro e, futuramente (Fase 5), menor esforço manual para manter mods compatíveis com o servidor.

---

## 4. Diferenciais do Minecraft Hub

- **Unificação sem desperdício:** preserva 100% do motor do Crafty Controller 4 (processos Java, backups, permissões, agendamentos) via API v2 e WebSocket, mantendo o Crafty intacto como base e fallback.
- **Gestão de mods e plugins orientada a evidência:** identificação por hash (`SHA-512`/`SHA-1`) na API oficial do Modrinth, filtro automático por versão do Minecraft, loader e `server_side`, resolução explícita de dependências obrigatórias e bloqueio de mods exclusivos de cliente.
- **Segurança antes da conveniência:** operações destrutivas (atualização de loader, importação de modpack sobre servidor existente, exclusão) exigem pré-verificação, confirmação clara e backup validado no Crafty.
- **Isolamento estrito por servidor:** cada servidor mantém diretório, versão, loader, inventário de mods/plugins, trava de operação e histórico próprios.
- **Implantação segura no Ubuntu Server:** empacotamento via Docker Compose com volumes persistentes e sem alterar a instalação atual de produção sem autorização explícita.

---

## 5. Princípios de experiência do usuário

Derivados diretamente do Prompt Mestre e que orientarão o design (Selina) e o frontend (Hera):

1. **Contexto sempre visível:** navegação centrada no servidor selecionado, evitando confusão entre servidores.
2. **Poucos cliques para tarefas frequentes:** iniciar/parar/reiniciar, abrir console, checar jogadores e atualizar mods acessíveis rapidamente via abas, painéis e modais (sem excesso de redirecionamentos).
3. **Ações perigosas inequívocas:** exclusões, restaurações, trocas de loader e alterações estruturais sempre sinalizadas com impacto e confirmação explícita.
4. **Feedback em tempo real:** status dos servidores, stream de console e progresso de downloads, instalações e backups visíveis durante a execução.
5. **Visual consistente e acessível:** tema escuro nativo, interface responsiva para desktop e dispositivos móveis.
6. **Honestidade de estado:** nunca exibir dados fictícios como reais, nem anunciar operação como concluída ou revertida sem confirmação efetiva.

---

## 6. Resultado esperado e critérios de sucesso

O Minecraft Hub terá cumprido sua visão quando o proprietário puder:

- Gerenciar integralmente seus servidores Minecraft pelo Minecraft Hub sem precisar recorrer ao painel original do Crafty nas operações cobertas pela [Matriz de Paridade](CRAFTY_PARITY.md).
- Pesquisar, instalar, atualizar e remover mods (Fabric/Forge/NeoForge) e plugins (Paper/Purpur/Spigot) com verificação de compatibilidade e hash, sem afetar outros servidores.
- Atualizar loaders suportados e importar modpacks `.mrpack` com pré-verificação e recuperação testada via backup do Crafty.
- Consultar o endereço externo de conexão (`playit.gg`) associado a cada servidor diretamente na interface.
- Implantar a aplicação em Ubuntu Server via Docker Compose com estratégia documentada de atualização e rollback, mantendo a produção intacta até autorização explícita.

---

## 7. Fatos verificados vs. lacunas a descobrir

### Fatos verificados (Fase 0)
- `crafty-controller/crafty-4` `v4.9.0` (GPL-3.0) expõe API v2 com 48+ rotas REST e WebSocket autenticado por cookie `token` ([ADR-001](DECISIONS/ADR-001-arquitetura-crafty.md), [CRAFTY_PARITY.md](CRAFTY_PARITY.md)).
- Modrinth API v2 documenta busca com filtros (`versions`, `categories`, `server_side`), identificação por hash (`POST /v2/version_files`) e formato `.mrpack` ([INTEGRATIONS.md](INTEGRATIONS.md)).

### Lacunas conhecidas (não verificadas na Fase 0)
- Versão exata do Crafty, formato do `docker-compose.yml`, caminhos de volumes, servidores ativos e loaders no Ubuntu Server de produção (somente serão inspecionados quando houver autorização explícita do proprietário).
- Existência de API oficial do `playit.gg` para listagem de túneis sem scraping (investigação prevista na Fase 5).
- Viabilidade prática de sincronização de mods com clientes (ex.: AutoModpack) nos loaders usados pelo proprietário (investigação prevista na Fase 5).