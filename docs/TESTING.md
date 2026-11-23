# Estratégia de Testes — Minecraft Hub

Estado: **Fase 0 (planejado; suítes ainda não implementadas)**.

## Camadas de teste

1. **Testes unitários (`apps/api` com pytest; `apps/web` com Vitest)**
   - Regras de validação de caminhos (anti path traversal), cálculo e comparação de hashes SHA-512, filtro de compatibilidade `server_side`, resolução de dependências e parser `.mrpack`.
   - Componentes e estados de interface (carregamento, erro, confirmação de ações perigosas).
2. **Testes de integração com Crafty de teste (Docker isolado)**
   - Subir Crafty 4 em ambiente descartável com servidor fictício.
   - Validar login, listagem real de servidores, leitura de status, envio de ação autorizada e bloqueio de usuário sem permissão (401/403).
3. **Testes de isolamento entre servidores**
   - Instalar/atualizar/remover mod no servidor A e comprovar por hash/listagem que o servidor B permanece inalterado.
4. **Testes de segurança**
   - Tentativa de path traversal (`../`), download de domínio não autorizado, hash corrompido, instalação de mod `server_side: unsupported` e chamada administrativa sem permissão.
5. **Testes de recuperação e persistência**
   - Simular falha de atualização e confirmar restauração real a partir do backup do Crafty.
   - Recriar containers do Docker Compose de teste e confirmar que volumes persistentes mantêm os dados.
6. **Testes ponta a ponta (E2E — Playwright / Harley)**
   - Fluxos principais em desktop e mobile, sem `retries` para mascarar falhas.

## Regra de evidência

Nenhuma funcionalidade muda para `validado` em `docs/CRAFTY_PARITY.md` ou no roadmap sem comando executado, saída registrada e evidência reproduzível. Testes com mock/simulação devem ser rotulados explicitamente como `[simulado]` e nunca substituem a integração com o Crafty de teste.
