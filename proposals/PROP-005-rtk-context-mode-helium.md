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

## 5. Decisão Pós-Probe *(preenchido após execução)*
- **Resultado:** `PROMOVIDO` *(promovido em `2026-12-21` — `OPT-003` e `HOOK-OPT-03` mantidos ativos sem alteração de runtime)* | **Evidência (`OBSERVED`):**
  - **Camada 1 (Determinística):** `antigravity_world/reports/wave5-helium-det/report.md` (`3/5` matches contra o Core isolado; `CMD-04` e `CMD-05` = `allow` sem `hooks_dispatcher.py`, comportamento esperado) e `uv run pytest -q` (`exit code 0`).
  - **Camada 2 (E2E `gemini-helium-high` vs `gemini-4-hydrogen-high`, `n=6` cada):** `benchmark-antigravity/benchmarks/wave5-helium-e2e/summary.md` (`6/6` sessões concluídas, `output_tokens` `-8,1%`, `thinking_tokens` `-7,8%`, `total_tokens` `-5,1%`, `wall_ms_median` `-5,3%`, `hooks.json` global intacto).
  - **Camada 2 (C2 A/B Controlado — workload curto, `n=5` por braço):** `benchmark-antigravity/benchmarks/wave5-helium-e2e/c2-ab-runs5/probe-e2e-20261221T051224Z-d3a7d33b/` (`10/10` concluídas, overhead mediano `+178,81 ms` / `+1,7%`, `total_tokens` `-0,4%`).
  - **Camada 2 (C2 A/B Bundle completo — workload verboso, `n=3` por braço):** `antigravity_world/reports/wave5-c2-verbose-bundle/probe-e2e-20261221T055226Z-bfe86cc7/` (`EXPLORATORY — PARTIALLY_VALIDATED`, `6/6` concluídas, `failed=0`, `global_hooks_intact=true`): `wall_ms_mean` `28.539,36` → **`18.061,34 ms` (`-36,7%`)**, `wall_ms_median` `28.349,89` → **`19.293,79 ms` (`-31,9%`)**, `input_tokens` `73.938,7` → **`19.903,3` (`-73,1%`)**, `output_tokens` `4.565,0` → **`3.537,0` (`-22,5%`)**, `thinking_tokens` `2.733,0` → **`2.609,0` (`-4,5%`)**, `total_tokens` `78.503,7` → **`23.440,3` (`-70,1%`)**.
- **Nota metodológica:** a bateria verbosa C2 usou `--runs 3` (`EXPLORATORY — PARTIALLY_VALIDATED`); caso haja mudança futura no modelo ou no schema `overwrite` de `PreToolUse`, repetir com `runs >= 5`.
- **Registro obrigatório:** promovido em `EXPERIENCE.md` (`W5-HELIUM-01`) em `2026-12-21`.
