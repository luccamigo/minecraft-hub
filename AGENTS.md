# AGENTS.md — Guia de Contribuição para Agentes de IA

Este documento define regras, limites de autonomia, fluxos de desenvolvimento e padrões de código para todos os agentes de IA que atuam no repositório **Minecraft Hub**.

---

## 1. Objetivos do Projeto

O **Minecraft Hub** é um painel unificado para servidores Minecraft que preserva a infraestrutura existente do **Crafty Controller 4** e adiciona gerenciamento de mods/plugins/modpacks e leitura de túneis playit.gg.
A estratégia adotada é a **Abordagem B: Frontend SPA (React/TS/Tailwind) + Backend BFF (FastAPI) consumindo a API v2 e WebSocket do Crafty** ([ADR-001](docs/DECISIONS/ADR-001-arquitetura-crafty.md)).

---

## 2. Limites Estritos de Autonomia e Segurança

> [!CAUTION]
> **Regras de Não-Violação:**
> 1. **Proibido tocar em instâncias de produção ou servidores remotos:** Nunca acesse, modifique, reinicie ou execute comandos via SSH no servidor Ubuntu Server ou no Crafty em produção sem autorização prévia e explícita do proprietário (Lucca).
> 2. **Proibido `git push` ou `git merge` na branch principal:** Nenhum agente tem permissão para fazer push para repositórios remotos ou merge em `main`. O push e a publicação são responsabilidade exclusiva da coordenação (Batman) com aprovação do proprietário.
> 3. **Proibido executar ações destrutivas em mundos reais:** Todo desenvolvimento e teste deve rodar localmente com mocks, dados fictícios ou containers descartáveis dedicados de teste.
> 4. **Proibido mascarar falhas ou inventar dados:** Se uma integração, build ou teste falhar, documente o erro exato e a causa real. Não marque nada como pronto sem testes executados e aprovados.

---

## 3. Padrões de Código e Arquitetura

### 3.1. Frontend (`apps/web`)
- **Linguagem e Framework:** TypeScript, React (Vite), Tailwind CSS.
- **Princípios de UI:** Navegação centrada no servidor selecionado, interface fluida, tema escuro nativo, feedback imediato em ações críticas (modais/confirmações para comandos destrutivos).
- **Comunicação de Rede:** O frontend comunica-se **exclusivamente** com o BFF local (`/api/*` e `/ws/*`). Nunca faz requisições diretas ao Crafty ou armazena tokens upstream no `localStorage`/`sessionStorage`.

### 3.2. Backend BFF (`apps/api`)
- **Linguagem e Framework:** Python 3.11+, FastAPI, Pydantic v2, HTTPX (assíncrono).
- **Responsabilidades:**
  - Proxy seguro para rotas do Crafty v2 com sessão em cookie seguro (`HttpOnly`).
  - WebSocket hub seguro intermediando o console do Crafty com o frontend.
  - Lógica de domínio do Hub: busca no Modrinth, cálculo de hashes SHA-512/SHA-1, validação de dependências e bloqueio de path traversal.
  - Persistência leve: SQLite interno para catálogo local e metadados. Não criar tabelas redundantes com as do Crafty (processos, usuários base, backups pertencem ao Crafty).

---

## 4. Organização de Diretórios

- `apps/web/`: Código-fonte da interface de usuário.
- `apps/api/`: Código-fonte da API BFF, clientes HTTP e WebSocket handlers.
- `docker/`: Configurações de Dockerfile e Docker Compose para o ambiente local isolado.
- `docs/`: Documentação técnica, arquitetura, matrizes de paridade e regras de negócio.
- `docs/DECISIONS/`: Registros formais de decisões de arquitetura (ADRs).

---

## 5. Fluxo de Trabalho e Testes

1. **Desenvolvimento Orientado a Testes:**
   - Toda rota do BFF deve conter testes unitários/integração com `pytest` e mock das respostas do Crafty.
   - Siga rigorosamente o plano em [docs/TESTING.md](docs/TESTING.md).
2. **Execução de Testes:**
   - Sempre execute e valide os testes antes de considerar qualquer etapa como concluída.
   - Teste rotas críticas contra payloads malformados e tentativas de escape de diretório.
3. **Commits e Branches:**
   - Trabalhe em branches de tarefa quando aplicável.
   - Commits devem ser semânticos, claros e concisos.
   - Nunca inclua credenciais, certificados, segredos ou arquivos `.env` no controle de versão.

---

## 6. Regra Rígida de Documentação

- **Fidelidade à Realidade:** **Nunca marque uma funcionalidade planejada como implementada**.
- Toda alteração de comportamento técnico ou nova dependência deve ser refletida em `docs/` e registrada no `CHANGELOG.md` na seção `[Unreleased]`.
- Se um teste ou checagem não pôde ser executado, declare-o explicitamente no relatório como "não verificado".

---

## 7. Critérios de Conclusão de Tarefa (Definition of Done)

Uma tarefa é considerada concluída apenas quando:
1. O código foi desenvolvido e atende estritamente às especificações do documento correspondente.
2. Os testes automatizados foram criados/executados e passaram com 100% de sucesso.
3. Não há dependências de produção ou caminhos absolutos locais vazando nos arquivos.
4. Os documentos afetados e o `CHANGELOG.md` foram devidamente atualizados.
5. A evidência concreta (resultado de testes, status do git) está anexada ao relatório final.
