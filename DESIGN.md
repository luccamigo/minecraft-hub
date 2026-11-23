# DESIGN.md — Minecraft Hub

Estado: **Fase 0 — Especificação de Design UX/UI (v1.0)**  
Stack alvo: **React + TypeScript + Tailwind CSS + Vite** (sobre BFF FastAPI + Crafty Controller 4 + Modrinth)  
Referências: `docs/ARCHITECTURE.md`, `docs/CRAFTY_PARITY.md`, `docs/MOD_MANAGEMENT.md`

---

## 1. Princípios de Design

1. **Estética de console operacional, não "gamer RGB":** tema escuro nativo, alto contraste, superfícies em camadas sutis, tipografia limpa e dados numéricos alinhados (`tabular-nums`). Zero gradientes neon, brilhos decorativos ou ilustrações que competem com telemetria.
2. **Contexto do servidor sempre visível:** o operador nunca pode ter dúvida de *qual* servidor está controlando antes de clicar em Parar, Restaurar ou Remover mod.
3. **Poucos cliques, zero navegação em labirinto:** operações do mesmo servidor acontecem dentro de um shell único usando abas, drawers laterais e modais — sem recarregamentos ou cadeias de redirecionamento.
4. **Honestidade operacional:** nunca exibir dados fictícios ou zeros inventados como se fossem reais. Se a métrica não veio do BFF/Crafty, exibir `—`. Nunca anunciar uma ação como concluída ou revertida sem confirmação real do backend.
5. **Segurança visível por nível de risco:** ações destrutivas exigem fricção proporcional ao dano (confirmação simples para interrupção; confirmação digitada + pré-condições para operações irreversíveis/estruturais).
6. **Não mostrar o que não existe:** cada fase exibe apenas controles funcionais. Recursos de fases futuras não devem aparecer como botões falsos ou telas vazias enganosas.

---

## 2. Identidade Visual e Tokens

### 2.1 Paleta de Cores (Tema Escuro Nativo)

Contraste mínimo validado por par de cores (WCAG 2.1 AA: ≥ 4.5:1 texto normal, ≥ 3:1 texto grande e componentes de UI).

| Token | Hex | Uso | Contraste de referência |
|---|---|---|---|
| `--bg-canvas` | `#090B0E` | Fundo base da aplicação | — |
| `--bg-surface` | `#11141A` | Sidebar, topbar, cards principais | — |
| `--bg-elevated` | `#181C24` | Modais, drawers, dropdowns, hover de linha | — |
| `--bg-console` | `#050709` | Fundo exclusivo do console/logs | — |
| `--border-subtle` | `#232834` | Divisórias, bordas de cards e inputs | — |
| `--border-strong` | `#343C4E` | Hover de borda, inputs ativos, separadores | — |
| `--text-primary` | `#F3F5F8` | Títulos, valores principais, texto padrão | ~17.5:1 sobre `#090B0E` / ~15.8:1 sobre `#11141A` |
| `--text-secondary` | `#A1AAB8` | Rótulos, subtítulos, metadados | ~8.1:1 sobre `#11141A` |
| `--text-muted` | `#6F7887` | Placeholders, timestamps secundários, desabilitado | ~4.6:1 sobre `#11141A` (usar apenas para apoio) |
| `--accent-primary` | `#10B981` | Ação primária, servidor selecionado, foco | Botão preenchido usa texto `#041F15` (~8.2:1) |
| `--accent-primary-hover` | `#34D399` | Hover de ação primária, links/textos de destaque | `#34D399` sobre `#11141A` (~9.2:1) |
| `--accent-subtle` | `#10B9811F` | Fundo de item ativo, badge online sutil | — |

#### Cores Semânticas (Status e Risco)

> **Regra obrigatória:** cor nunca é o único indicador de estado. Todo status combina **cor + ícone/forma + texto explícito**.

| Semântica | Texto/Ícone | Fundo Sutil | Borda | Uso |
|---|---|---|---|---|
| **Online / Sucesso / Compatível** | `#34D399` | `#10B9811A` | `#10B9814D` | Servidor online, hash verificado, backup OK |
| **Atenção / Transição / Opcional** | `#FBBF24` | `#F59E0B1A` | `#F59E0B4D` | Iniciando/Parando/Reiniciando, atualização disponível, dependência opcional, origem manual |
| **Perigo / Erro / Incompatível** | `#F87171` | `#EF44441A` | `#EF44444D` | Erro de API, servidor crashed, ação destrutiva, mod incompatível ou `client-only` |
| **Info / Progresso / Sistema** | `#60A5FA` | `#3B82F61A` | `#3B82F64D` | Downloads em andamento, loader, conexão WS |
| **Neutro / Offline** | `#A1AAB8` | `#6F78871F` | `#343C4E` | Servidor parado (`offline`), sem atividade |

---

### 2.2 Tipografia

- **UI Sans (`--font-sans`):** `'Inter', ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif`
- **Monospace (`--font-mono`):** `'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace`

| Papel | Tamanho / Linha | Peso | Tracking / Regras |
|---|---|---|---|
| Título de página / Nome do servidor | `20px / 28px` (`text-xl`) | `600` | `-0.015em` |
| Título de seção / Modal | `16px / 24px` (`text-base`) | `600` | `-0.01em` |
| Corpo padrão / Itens de lista | `14px / 20px` (`text-sm`) | `400` / `500` | `0` |
| Rótulo técnico / Badge / Metadado | `12px / 16px` (`text-xs`) | `500` | `+0.01em` |
| Métrica KPI (CPU, RAM, Jogadores) | `24px / 32px` (`text-2xl`) | `600` | `font-variant-numeric: tabular-nums` |
| Console / Logs / Hash / Endereço | `13px / 20px` | `400` | `--font-mono`, `tabular-nums`, `overflow-wrap: anywhere` apenas onde seguro |

---

### 2.3 Escala de Espaçamento, Raios e Elevação

- **Base:** múltiplos de `4px` (`4, 8, 12, 16, 20, 24, 32, 40`).
- **Padding de card:** `16px` (mobile) / `20px` (desktop).
- **Gap entre cards no dashboard:** `12px` (mobile) / `16px` (desktop).
- **Largura da sidebar fixa (desktop):** `256px` (`w-64`), colapsável em tablet/mobile para drawer.
- **Altura da topbar contextual do servidor:** `64px` (`h-16`) no desktop; adaptativa (até 2 linhas) no mobile.
- **Raios de borda:**
  - Inputs, botões, badges compactos: `6px` (`rounded-md`)
  - Cards, painéis, itens de sidebar: `8px` (`rounded-lg`)
  - Modais e drawers: `12px` (`rounded-xl`)
  - Indicadores de status (ponto): `9999px` (`rounded-full`)
- **Elevação:** priorizar contraste de superfície + borda `1px solid var(--border-subtle)` em vez de sombras pesadas. Usar sombra apenas em modais, drawers e popovers (`0 16px 40px -12px rgba(0,0,0,0.65)`).

---

### 2.4 Tokens Tailwind CSS (Pronto para Uso)

Compatível com **Tailwind CSS v4** (`@theme` em `src/index.css`). Se a Hera usar Tailwind v3, mapear os mesmos nomes em `tailwind.config.ts`.

```css
/* src/index.css */
@import "tailwindcss";

@theme {
  --color-canvas: #090B0E;
  --color-surface: #11141A;
  --color-elevated: #181C24;
  --color-console: #050709;

  --color-border-subtle: #232834;
  --color-border-strong: #343C4E;

  --color-ink-primary: #F3F5F8;
  --color-ink-secondary: #A1AAB8;
  --color-ink-muted: #6F7887;

  --color-accent: #10B981;
  --color-accent-hover: #34D399;
  --color-accent-ink: #041F15;

  --color-status-ok: #34D399;
  --color-status-warn: #FBBF24;
  --color-status-danger: #F87171;
  --color-status-info: #60A5FA;

  --font-sans: "Inter", ui-sans-serif, system-ui, -apple-system, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

@layer base {
  html {
    color-scheme: dark;
    background-color: var(--color-canvas);
    color: var(--color-ink-primary);
    -webkit-tap-highlight-color: transparent;
  }

  body {
    min-height: 100dvh;
    font-family: var(--font-sans);
    -webkit-font-smoothing: antialiased;
  }
}
```

### 2.5 Movimento e Microinterações

- **Durações:** `150ms` para hover/foco/press; `200ms` para abertura de modal/drawer e troca de estado. Nunca ultrapassar `250ms` em controles operacionais.
- **Easing:** `cubic-bezier(0.2, 0, 0, 1)` (entrada/saída rápida e seca).
- **Propriedades permitidas:** apenas `transform` e `opacity` (e `background-color`/`border-color` em botões). Nunca animar `height`, `width` ou `top/left`.
- **Feedback tátil:** botões ativos usam `active:scale-[0.98]`.
- **Hover seguro em touch:** aplicar efeitos de hover apenas com `@media (hover: hover)` (no Tailwind v4 já é padrão; no v3 configurar `future: { hoverOnlyWhenSupported: true }`).
- **Redução de movimento:** respeitar `prefers-reduced-motion: reduce` removendo transições de deslocamento e mantendo apenas mudança instantânea ou fade mínimo.

---

## 3. Arquitetura de Layout — Interface Unificada

### 3.1 Estrutura do Shell (Desktop ≥ 1024px)

```
┌──────────────────┬───────────────────────────────────────────────────────────┐
│ Minecraft Hub    │ [●] Survival Amigos   Fabric 1.21.4   [playit: copiar]    │
│ [Saúde BFF: OK]  │                                  [Iniciar][Reiniciar][Parar]
├──────────────────┼───────────────────────────────────────────────────────────┤
│ SERVIDORES (3)   │ Abas: [Visão Geral] [Console] [Arquivos] [Backups]        │
│                  │       [Mods] [Loader] [Rede] [Configurações]              │
│ ▸ ● Survival     ├───────────────────────────────────────────────────────────┤
│     Fabric 1.21  │                                                           │
│   ○ Creative     │   (Banner de trava/progresso ativo do servidor, se houver)│
│     Paper 1.21   │                                                           │
│   ◐ Modded Lab   │   Conteúdo da aba ativa                                   │
│     NeoForge     │   (máx. 1280px centralizado ou fluido em Console/Arquivos)│
│                  │                                                           │
│ ──────────────── │                                                           │
│ Usuário · Sair   │                                                           │
└──────────────────┴───────────────────────────────────────────────────────────┘
```

### 3.2 Regras do Shell

1. **Sidebar de Servidores (fixa no desktop, drawer no tablet/mobile):**
   - Lista todos os servidores retornados pelo BFF (`GET /api/servers`).
   - Cada item mostra: indicador de status (ponto colorido + `sr-only` com texto), nome do servidor (truncado com tooltip se longo), e linha secundária com software/versão quando disponível.
   - O servidor selecionado tem destaque de fundo `--accent-subtle` e barra lateral esquerda de `3px` em `--accent-primary`.
   - Rodapé fixo da sidebar: indicador discreto de saúde do BFF/Crafty (`/api/health`), nome do usuário autenticado e botão **Sair**.
2. **Topbar Contextual do Servidor (sempre visível):**
   - Esquerda: nome do servidor, badge de status em tempo real, chips compactos de **versão MC + loader** (quando detectados) e chip copiável do **endereço playit.gg** (a partir da Fase 5).
   - Direita: barra de ações de ciclo de vida (**Iniciar**, **Reiniciar**, **Parar**; e **Matar processo** dentro de menu overflow `⋯` para evitar clique acidental).
   - As ações refletem o estado real e as permissões do usuário:
     - Se `offline`: **Iniciar** habilitado (primário); **Reiniciar** e **Parar** desabilitados.
     - Se `running`: **Iniciar** desabilitado; **Reiniciar** (secundário) e **Parar** (perigo contornado) habilitados.
     - Se `starting` / `stopping` / `restarting`: botões de ciclo de vida desabilitados com spinner inline no estado atual; **Matar processo** disponível no menu `⋯` apenas se travado em `stopping`/`starting` e o usuário tiver permissão.
3. **Abas vs. Drawers vs. Modais:**
   - **Abas horizontais** dentro do servidor: alternam entre módulos principais sem sair do servidor nem recarregar o shell. A URL sincroniza (`/servers/:serverId/:tab`) para permitir reload e links diretos, mas a troca é instantânea.
   - **Drawers laterais** (`420px–560px` no desktop, tela cheia no mobile): detalhes de um mod/plugin no Modrinth, revisão de dependências antes de instalar, edição rápida de arquivo de configuração, histórico de operações.
   - **Modais centralizados** (`max-w-lg`): confirmações de ações perigosas, assistente de importação `.mrpack`, criação/restauração de backup, atualização de loader.

### 3.3 Módulos por Aba (Visão Completa do Produto)

| Aba | Fase | Conteúdo e Padrão de Interação |
|---|---|---|
| **Visão Geral (Dashboard)** | Fase 1 (base) → 2/5 | Grid de 4 KPIs (Status/Uptime, CPU%, RAM usada/total, Jogadores online/máx). Lista rápida de jogadores conectados (Fase 2), cartão resumido do endereço `playit.gg` (Fase 5) e eventos/operações recentes. |
| **Console** | Fase 2 | Terminal em `--bg-console` com `--font-mono`, filtro por nível (`ALL`, `INFO`, `WARN`, `ERROR`), busca local, indicador de WebSocket (`Ao vivo` / `Reconectando`), pausa automática do scroll quando o usuário sobe a leitura + botão flutuante `"Ir para o fim"`. Campo `stdin` fixo na base com histórico (`↑`/`↓`). |
| **Arquivos** | Fase 2 | Breadcrumb a partir da raiz isolada do servidor, busca, upload com barra de progresso, ações por linha (editar texto, baixar, compactar/extrair, renomear, excluir). Editor de texto em drawer/modal largo com aviso de alterações não salvas. |
| **Backups** | Fase 2 | Botão `"Criar backup"` com progresso em tempo real. Lista com data/hora, tamanho, tipo (manual/agendado/pré-operação) e ações: baixar, **Restaurar** (Nível 3), excluir (Nível 2). |
| **Mods** *ou* **Plugins** | Fase 3 | **Rótulo dinâmico:** exibe `"Mods"` para `Fabric`/`Forge`/`NeoForge` e `"Plugins"` para `Paper`/`Purpur`/`Spigot` (oculto ou informativo em `Vanilla`). Sub-abas internas: **Instalados** (identificados por hash SHA-512 com badge `Verificado Modrinth` ou `Manual / não verificado`, filtro de atualizações) e **Explorar Modrinth** (filtros travados em versão MC + loader + `server_side`; mods `client-only` aparecem bloqueados com explicação clara; clicar em Instalar abre Drawer de Dependências listando `required`, alertas de `optional` e bloqueios de `incompatible`). |
| **Loader & Modpacks** | Fase 4 | Resumo do software atual, versão MC, versão do loader e Java exigido. Fluxo de atualização guiado com painel de pré-verificações (servidor parado, Java compatível, varredura de mods incompatíveis, backup prévio). Aviso explícito de que conversão automática entre loaders distintos não é suportada. Botão `"Importar .mrpack"` abrindo modal em etapas com progresso por arquivo e relatório de falhas. |
| **Rede (playit.gg)** | Fase 5 | Modo somente leitura / mapeamento assistido na v1. Exibe endereço público copiável em 1 clique, porta local associada e status do túnel. Aviso explícito: *"Este túnel expõe apenas o jogo Minecraft, nunca o painel administrativo."* Sem ações destrutivas de recriação automática. |
| **Configurações** | Fase 2 | Sub-abas internas: `server.properties`, Parâmetros Java/Execução, Tarefas Agendadas, Usuários/Permissões do servidor e Webhooks (visíveis apenas conforme RBAC do Crafty). |

---

## 4. Padrão de Ações Perigosas e Trava por Servidor

### 4.1 Matriz de Risco e Fricção

| Nível | Operações | Padrão de Confirmação |
|---|---|---|
| **Nível 1 — Direto** | Iniciar servidor, copiar endereço, abrir console, baixar backup, pesquisar mods | **Sem modal.** Feedback imediato no botão/toast. |
| **Nível 2 — Interrupção** | Parar servidor (`stop`), Reiniciar servidor (`restart`), Remover mod/plugin sem alerta de dados persistentes, Excluir arquivo comum ou backup antigo | **Modal de confirmação contextual:** título claro com o nome do servidor/item, resumo do impacto (ex.: *"Jogadores conectados serão desconectados"*), botão secundário `"Cancelar"` (foco inicial) e botão de ação nomeado explicitamente (`"Parar servidor"`, `"Remover mod"`). Nunca usar `"Sim"` ou `"OK"`. |
| **Nível 3 — Destrutivo / Estrutural** | Matar processo (`kill`), Restaurar backup, Remover servidor, Atualizar loader, Importar `.mrpack` sobre servidor existente, Excluir mod com dados persistentes | **Modal com confirmação digitada + pré-condições:** exibe checklist do estado exigido (ex.: `✓ Servidor parado`, `✓ Backup prévio validado`), exige digitar o **nome exato do servidor** (ou palavra-chave definida pelo contrato) para habilitar o botão destrutivo. |

### 4.2 Regras de Confirmação e Recuperação

- **Foco inicial em modais destrutivos:** no botão `"Cancelar"` (Nível 2) ou no campo de confirmação digitada (Nível 3) — nunca no botão destrutivo.
- **Identificação do alvo:** todo modal exibe um chip com o nome e ID curto do servidor alvo para evitar ação no servidor errado.
- **Falha de operação crítica:** se uma atualização de loader, restauração ou importação `.mrpack` falhar, exibir alerta persistente (`role="alert"`) com o erro real retornado pelo backend e o caminho de recuperação disponível. **Nunca exibir "revertido com sucesso" a menos que o backend confirme explicitamente a restauração.**

### 4.3 Isolamento Visual e Trava por Servidor (`server_id` lock)

Quando o BFF indicar uma operação mutável em andamento no servidor `A` (ex.: backup, instalação de mod, atualização de loader):
1. Exibir um **banner fixo no topo da área do servidor `A`** com barra de progresso, etapa atual e hora de início.
2. Desabilitar outras ações mutáveis **apenas no servidor `A`**, com tooltip explicando qual operação está segurando a trava.
3. Na sidebar, o servidor `A` exibe indicador animado discreto de atividade; o operador continua livre para alternar e operar o servidor `B` sem bloqueio.

---

## 5. Estados de Carregamento, Tempo Real e Erros

### 5.1 Estados de Ciclo de Vida do Servidor

| Estado | Indicador Visual | Comportamento |
|---|---|---|
| `running` (Online) | Ponto verde `#34D399` + texto `Online` | Métricas atualizadas; Iniciar desabilitado; Reiniciar/Parar ativos |
| `offline` (Offline) | Ponto neutro `#A1AAB8` + texto `Offline` | CPU/RAM exibem `0%` ou `—` conforme API; Iniciar ativo |
| `starting` (Iniciando) | Spinner compacto âmbar `#FBBF24` + texto `Iniciando…` | Ações de ciclo de vida bloqueadas; polling acelerado (`2s`) |
| `stopping` (Parando) | Spinner compacto âmbar `#FBBF24` + texto `Parando…` | Ações de ciclo de vida bloqueadas; polling acelerado (`2s`) |
| `restarting` (Reiniciando) | Spinner compacto âmbar `#FBBF24` + texto `Reiniciando…` | Ações de ciclo de vida bloqueadas; polling acelerado (`2s`) |
| `crashed` / `error` | Ícone alerta vermelho `#F87171` + texto `Falha` | Exibe resumo do erro e atalho para Console (Fase 2+) |
| `unknown` (Indisponível) | Ícone interrogação `#A1AAB8` + texto `Indisponível` | Quando o BFF não consegue consultar o Crafty; ações desabilitadas |

### 5.2 Carregamento e Progresso

- **Carregamento inicial (lista de servidores / detalhes):** usar **skeletons estruturais** (`animate-pulse` em `--bg-elevated`) que preservam a geometria dos cards e da lista — sem pulo de layout (CLS = 0).
- **Ação em andamento no botão:** manter a largura do botão, mostrar spinner `14px` + verbo no gerúndio (`"Iniciando…"`), bloquear duplo clique.
- **Operações longas (download de mod, `.mrpack`, backup):**
  - Quando há percentual real: barra determinística (`role="progressbar"`, `aria-valuenow`), porcentagem em `tabular-nums` e etapa atual (ex.: `"Baixando 4 de 12 arquivos · Validando SHA-512"`).
  - Quando o Crafty não envia percentual: barra indeterminada discreta + etapa textual + tempo decorrido.
- **Conexão em tempo real (WebSocket / Polling):**
  - Se a conexão cair, exibir banner discreto `"Conexão em tempo real perdida — tentando reconectar…"` com botão `"Reconectar agora"`. Nunca congelar números antigos sem avisar que estão defasados.

### 5.3 Tratamento de Erros e Estados Vazios

- **Sem dados inventados:** se `/api/servers` retornar `[]`, mostrar estado vazio limpo: *"Nenhum servidor encontrado nesta instância do Crafty."* + botão `"Atualizar lista"`.
- **Erro de conexão com BFF/Crafty:** card de erro com causa amigável (sem stack trace), código HTTP/status se útil para suporte, e botão `"Tentar novamente"`.
- **Erro de permissão (`403`):** esconder ou desabilitar controles não permitidos segundo `/api/auth/me`; se o servidor retornar `403` em chamada direta, mostrar aviso claro *"Você não tem permissão para executar esta ação neste servidor."*
- **Sessão expirada (`401`):** redirecionar para `/login` preservando a rota alvo e exibindo banner informativo *"Sua sessão expirou. Entre novamente para continuar."*

---

## 6. Responsividade (Desktop, Tablet e Mobile)

Breakpoints obrigatórios para validação visual: **`390px` (mobile)**, **`820px` (tablet)** e **`1440px` (desktop)**.

| Área | Desktop (`1440px`) | Tablet (`820px`) | Mobile (`390px`) |
|---|---|---|---|
| **Seletor de servidores** | Sidebar fixa `256px` à esquerda | Drawer lateral acionado por botão no cabeçalho | Drawer/Sheet acionado pelo botão do servidor ativo no topo |
| **Topbar do servidor** | 1 linha: contexto à esquerda, ações à direita | 1–2 linhas conforme largura | 2 blocos empilhados: (1) trigger seletor + status; (2) barra de ações de largura confortável |
| **Abas do servidor** | Linha horizontal completa | Linha horizontal rolável se exceder | Barra horizontal rolável (`overflow-x-auto`) sem quebra feia |
| **Dashboard KPIs** | Grid 4 colunas (`grid-cols-4`) | Grid 2 colunas (`grid-cols-2`) | Grid 1 ou 2 colunas compactas (`grid-cols-1 sm:grid-cols-2`), zero rolagem horizontal |
| **Tabelas (arquivos, backups, mods)** | Tabela densa com colunas alinhadas | Tabela com colunas secundárias ocultas | Lista de cards empilhados com ação principal visível |
| **Alvos de toque** | Altura padrão `36px` (`h-9`) | Mínimo `40px` | Mínimo `44×44px` (`min-h-11 min-w-11`) em botões, abas e itens clicáveis |
| **Viewport e notch** | `min-h-screen` / `h-dvh` | `100dvh` | `100dvh` + `env(safe-area-inset-bottom)` em barras fixas e modais; inputs `≥ 16px` no mobile para evitar auto-zoom no iOS |

---

## 7. Critérios de Acessibilidade (WCAG 2.1 AA)

1. **Contraste:** todos os textos e controles cumprem os pares da Seção 2.1 (≥ 4.5:1 texto normal, ≥ 3:1 componentes e bordas de input/foco).
2. **Foco visível:** todo elemento interativo usa `focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-canvas`. Nunca remover outline sem substituto equivalente.
3. **Teclado completo:**
   - Ordem lógica de `Tab`: Pular para conteúdo → Sidebar/Seletor → Ações do servidor → Abas → Conteúdo.
   - Abas seguem padrão WAI-ARIA (`role="tablist"`, `role="tab"`, `aria-selected`, navegação por `←`/`→`).
   - Modais e Drawers usam focus trap, fecham com `Esc` (exceto durante envio em curso, se bloqueante) e devolvem o foco ao botão que os abriu.
4. **Leitores de tela:**
   - Landmarks semânticos: `<aside aria-label="Servidores">`, `<header>`, `<nav>`, `<main>`.
   - Mudanças de status de ação e toasts anunciados via `aria-live="polite"`; erros críticos e alertas de formulário via `role="alert"` (`aria-live="assertive"`).
   - Botões somente ícone (ex.: copiar endereço, fechar drawer, menu `⋯`) sempre têm `aria-label` descritivo.
   - Pontos de status decorativos usam `aria-hidden="true"` acompanhados de texto visível ou `sr-only`.
5. **Biblioteca recomendada:** usar primitivos acessíveis headless (ex.: **Radix UI** ou **Headless UI**) para Dialog, DropdownMenu, Tabs e Toast, estilizados com os tokens Tailwind da Seção 2.4.

---

## 8. Guia Direto para a Hera — Implementação da Fase 1

Escopo exato alinhado a `docs/ARCHITECTURE.md` (BFF `/api/health`, `/api/auth/*`, `/api/servers*`).

> **Regra de escopo da Fase 1:** implementar **somente** o que tem backend real nesta fase. **Não** renderizar abas falsas de Console, Arquivos, Backups ou Mods ainda — o painel abre direto na visão de status e ações do servidor selecionado.

### 8.1 Tela 1 — Login (`/login`)

- **Layout:** centralizado vertical e horizontalmente sobre `--bg-canvas`, card `max-w-sm w-full` em `--bg-surface` com borda `--border-subtle` e padding `24px`.
- **Cabeçalho do card:** marca textual `Minecraft Hub`, subtítulo curto `"Acesse com suas credenciais do Crafty"`.
- **Campos:**
  - `Usuário` (`autocomplete="username"`, foco automático no desktop, `text-base sm:text-sm` para evitar zoom iOS).
  - `Senha` (`type="password"`, `autocomplete="current-password"`, botão inline de mostrar/ocultar senha com `aria-label`).
- **Botão primário:** `"Entrar"` (largura total, fundo `--accent-primary`, texto `--accent-ink`). Durante submit: `"Entrando…"` + spinner, inputs desabilitados.
- **Erros:**
  - Credenciais inválidas (`401`): banner `role="alert"` acima do botão: *"Usuário ou senha inválidos."* (não diferenciar qual dos dois errou).
  - BFF ou Crafty inacessível (`502`/`503`/erro de rede): banner `role="alert"`: *"Não foi possível conectar ao servidor do painel. Verifique se o BFF e o Crafty estão ativos."* + botão `"Tentar novamente"`.
- **Fluxo pós-login:** `POST /api/auth/login` → `GET /api/auth/me` → redirecionar para `/` (que seleciona o primeiro servidor de `GET /api/servers` ou mostra o estado vazio).

### 8.2 Tela 2 — Shell, Seletor de Servidores e Painel Inicial (`/` e `/servers/:serverId`)

1. **Sidebar / Seletor de Servidores (`GET /api/servers`):**
   - Cabeçalho com nome `Minecraft Hub` e botão de atualização manual (`aria-label="Atualizar lista de servidores"`).
   - Lista de servidores: cada botão exibe ponto de status + nome + subtítulo (tipo/versão se vier da API; caso contrário, omitir sem inventar).
   - Estado de carregamento: 3 itens skeleton.
   - Estado vazio: mensagem *"Nenhum servidor encontrado nesta instância do Crafty."* + botão `"Atualizar"`.
   - Estado de erro: mensagem clara + botão `"Tentar novamente"`.
   - Rodapé: badge de saúde do BFF (`GET /api/health`: `Crafty conectado` ou `Crafty indisponível`), nome do usuário (`GET /api/auth/me`) e botão `"Sair"` (`POST /api/auth/logout`).

2. **Topbar do Servidor Selecionado (`GET /api/servers/{server_id}`):**
   - Esquerda: botão hambúrguer/seletor no mobile (`< 1024px`), nome do servidor (`<h1>`), badge de status (`Online`, `Offline`, `Iniciando…`, `Parando…`, `Reiniciando…`, `Indisponível`).
   - Direita: 3 botões de ação de ciclo de vida (`POST /api/servers/{server_id}/action/{action}`):
     - **Iniciar** (`start_server`): estilo primário (`--accent-primary`), Nível 1 (executa direto ao clicar).
     - **Reiniciar** (`restart_server`): estilo secundário (`--bg-elevated` + borda `--border-strong`), Nível 2 (abre modal de confirmação).
     - **Parar** (`stop_server`): estilo perigo contornado (texto `#F87171`, borda `#EF44444D`, hover `#EF44441A`), Nível 2 (abre modal de confirmação).
   - Se `GET /api/auth/me` indicar que o usuário não tem permissão de controle, desabilitar os botões com `aria-disabled` e nota explicativa curta.

3. **Modal de Confirmação da Fase 1 (para Parar e Reiniciar):**
   - Título: `"Parar <Nome do Servidor>?"` ou `"Reiniciar <Nome do Servidor>?"`.
   - Corpo: resumo real do impacto (se `players_online > 0`, avisar *"Há X jogador(es) conectado(s) que serão desconectados."*).
   - Rodapé: `"Cancelar"` (foco inicial) à esquerda; `"Parar servidor"` (vermelho) ou `"Reiniciar servidor"` (âmbar) à direita.

4. **Painel Inicial de Status e Métricas (`Visão Geral`):**
   - **Grid de 4 KPIs** (todos com `tabular-nums`; exibir `—` se o campo não vier na resposta):
     1. **Status:** badge grande + uptime/estado retornado pelo Crafty.
     2. **CPU:** percentual (ex.: `14,2%`) + barra de progresso sutil.
     3. **Memória RAM:** uso atual / limite (ex.: `2,4 GB / 6,0 GB`) + barra de progresso sutil (fica âmbar acima de `80%`, vermelha acima de `92%`).
     4. **Jogadores:** `online / máximo` (ex.: `3 / 20`).
   - **Card de Detalhes Técnicos:** tabela chave-valor limpa com apenas os campos reais retornados por `GET /api/servers/{server_id}` (ex.: ID do servidor em `--font-mono` com botão copiar, tipo/software, versão, porta, última atualização dos dados).
   - **Atualização automática (Polling):**
     - Intervalo padrão: `5s` enquanto a aba do navegador estiver visível (`visibilitychange` pausa em segundo plano).
     - Intervalo em transição (`starting`/`stopping`/`restarting`): `2s` até estabilizar ou timeout informativo.
     - Exibir texto discreto `"Atualizado há Xs"` + botão `"Atualizar agora"`.

### 8.3 Checklist de Validação Visual da Fase 1 (para revisão da Selina)

Ao entregar a Fase 1, capturar evidências reais (sem dados fictícios disfarçados de reais) em **`390px`**, **`820px`** e **`1440px`** cobrindo:
- [ ] `/login` padrão, estado de erro de credenciais e estado de erro de conexão com BFF.
- [ ] Shell com servidor selecionado `online` e `offline` (desktop, tablet e mobile com drawer aberto e fechado).
- [ ] Estado de carregamento (skeletons) e estado vazio (`0` servidores).
- [ ] Modal de confirmação ao clicar em **Parar** ou **Reiniciar**.
- [ ] Feedback de transição (`Iniciando…` / `Parando…`) e toast de sucesso/erro da ação.
- [ ] Zero rolagem horizontal (`scrollWidth <= clientWidth`) nas 3 larguras.
- [ ] Navegação por teclado (Tab + foco visível + Esc fechando modal/drawer com retorno de foco).