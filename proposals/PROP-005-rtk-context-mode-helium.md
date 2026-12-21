# Proposta de Otimização (`Propose`): `PROP-005 — Avaliação RTK / context-mode v2 sob Gemini Helium`

- **Autor:** `nandodev` | **Data:** `2026-12-21`
- **Componente(s) *Harness²*** *(máx. 1–2)*: `guardrails` / `tool use`
- **Escopo:** `domain-specific (permanece em enhancements)`
- **Modelo(s)-alvo:** `gemini-helium-high` *(família local `agy models`: `gemini-helium-low | gemini-helium-medium | gemini-helium-high | gemini-helium-xhigh`)*

---

## 1. Hipótese Mensurável
- **Problema observado:** `OPT-003` (allowlist determinística em memória) e `HOOK-OPT-03` (Elo 3 `allow + overwrite` com `rtk` / delimitadores) foram promovidos antes da disponibilidade de `gemini-helium-high` (modelos registrados como `UNKNOWN` em `EXPERIENCE.md`). Não há evidência E2E atual no `benchmark-antigravity` confirmando se o ganho de latência (`-46,4%` em W1 e `-51,5%` no Elo 3) e a taxa de `0%` de falsos bloqueios se mantêm sob o comportamento nativo de *tool use* do `gemini-helium-high`.
- **Hipótese:** Se mantivermos a reescrita determinística `rtk` e o roteamento `context-mode` v2 (`H_cand`) sem despromover `OPT-003` ou `HOOK-OPT-03` e medirmos em Probe E2E real sob `gemini-helium-high`, esperamos confirmar redução de tokens/bytes de saída e ausência de turnos extras (*deny-and-retry*) porque o `allow + overwrite` preserva o `exit code` nativo em 1 turno sem sobrecarregar o contexto.

## 2. Mudança Proposta & Orçamento de Contexto
- **Arquivos tocados:** apenas camada documental nesta etapa (`proposals/PROP-005-rtk-context-mode-helium.md` e `EXPERIENCE.md`). **Não alterar** `hooks/hooks_dispatcher.py`, `hooks/context_mode_advisory_router.py` ou `hooks/scoped_execution_guard.py` antes do veredito E2E.
- **Impacto em `always_on`:** **`+0 B`** (`rules/guardrails-safety.md` permanece em `988 B`, sem alteração em regras carregadas por turno).
- **Invariantes obrigatórios:**
  - Zero acoplamento por path privado ao Core (consumir apenas `ceh_core.api` / `CEH_PLUGIN_DIR`).
  - Política *fail-closed* preservada em erros/entradas `UNINSPECTABLE`.
  - Limite estrito de `max_retries=1` em eventuais scripts novos de coleta ou Probe.
  - Não despromover `HOOK-OPT-03` ou `OPT-003` antes da medição E2E real no `benchmark-antigravity`.
  - Não assumir disponibilidade de `gemini-4-neon` no `agy models` local desta sessão (indisponível).

## 3. Plano de Probe (`benchmark-antigravity`)
- **Camada 1 (Determinística — gratuita):**
  - `uv run probe compare --baseline <H0> --candidate <H_cand> --suite deterministic --out antigravity_world/reports/wave5-helium-det/`
  - Testes unitários/AST específicos: `uv run pytest -q` *(baseline `OBSERVED`: `34 passed, 136 subtests passed in 1.63s`)*
- **Camada 2 (*Micro Behavioral Evals* — obrigatória para veredito final):**
  - `uv run probe compare --baseline <H0> --candidate <H_cand> --suite e2e --runs <N> --max-cost <USD>` *(registrar saída em `benchmark-antigravity/benchmarks/models/report.md`)*
- **Critério de aprovação (Go/No-Go):**
  - `0` regressões de segurança e `exit code 0` na suíte determinística.
  - Manutenção de ganho líquido de latência/tokens (sem aumento de turnos *deny-and-retry*) sob `gemini-helium-high` frente ao baseline `H0`.
  - Caso o modelo passe a comprimir/delimitar saídas nativamente e elimine o ganho líquido de `HOOK-OPT-03` ou `OPT-003`, abrir proposta específica de simplificação/despromoção.

## 4. Rollback & Gatilho de Revisão
- **Rollback:** Nenhuma alteração de runtime foi aplicada; reverter esta proposta consiste apenas em remover/arquivar o documento e manter `W5-HELIUM-01` em `EXPERIENCE.md` em `< 1 min`.
- **Gatilho de revisão:** conclusão da bateria E2E em `benchmark-antigravity/benchmarks/models/report.md`, atualização do `agy` para nova versão de modelo da família `gemini-helium-*` ou `gemini-4-hydrogen-*`, ou mudança nativa no schema `overwrite` de hooks `PreToolUse`.

## 5. Decisão Pós-Probe *(preencher após execução)*
- **Resultado:** `ADIADO` *(aguarda execução E2E real sob `gemini-helium-high`)* | **Evidência:** `antigravity_world/reports/wave5-helium-det/` *(determinística, referenciada para coleta)* e `benchmark-antigravity/benchmarks/models/report.md` *(E2E pendente — não fabricar resultado)*.
- **Registro obrigatório:** migrado para `EXPERIENCE.md` (`W5-HELIUM-01`) em `2026-12-21`.
