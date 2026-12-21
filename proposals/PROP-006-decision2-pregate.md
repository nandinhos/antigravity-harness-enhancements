# Proposta de Otimização (`Propose`): `PROP-006 — Pré-Gate Read-Only gemini-decision-2 para Radar e Benchmark`

- **Autor:** `nandodev` | **Data:** `2026-12-21`
- **Componente(s) *Harness²*** *(máx. 1–2)*: `verification` / `planning`
- **Escopo:** `domain-specific (permanece em enhancements)`
- **Modelo(s)-alvo:** `gemini-decision-2` *(via Core já ativo em `ceh_decisions.py`; modelos locais de sessão: `gemini-helium-high` / `gemini-4-hydrogen-*`)*

---

## 1. Hipótese Mensurável
- **Problema observado:** O Core (`clearer-engineering-harness`, em `ceh_decisions.py`) já opera `gemini-decision-2` como piloto ativo, porém a camada Radar/Benchmark em `enhancements` (`radar-check.py` e rubricas do `benchmark-antigravity`) ainda não dispõe de um pré-gate opcional *read-only* padronizado para triagem calibrada. Adicionalmente, no `W4-01`, o score de `ROUTE-03` caiu de **`0.6456` (v1)** para **`0.5384` (v2)**, evidenciando *drift* de escala entre versões e a necessidade de recalibrar limiares (`noul` em `0–1`, score *spread-aware*).
- **Hipótese:** Se introduzirmos futuramente um pré-gate opcional *read-only* apoiado em `gemini-decision-2` para `radar-check.py` e rubricas de benchmark — sem alterar o Core e com limiares recalibrados (`noul` `0–1`, score *spread-aware*) — esperamos reduzir falsos positivos/negativos na triagem de mudanças sem adicionar custo em `always_on` nem risco de mutação, porque a camada opera apenas como verificação prévia desacoplada.

## 2. Mudança Proposta & Orçamento de Contexto
- **Arquivos tocados:** apenas camada documental nesta etapa (`proposals/PROP-006-decision2-pregate.md` e `EXPERIENCE.md`). **Não alterar** o Core (`clearer-engineering-harness`), `hooks/hooks_dispatcher.py`, `hooks/context_mode_advisory_router.py` ou `hooks/scoped_execution_guard.py`.
- **Impacto em `always_on`:** **`+0 B`** (`rules/guardrails-safety.md` permanece em `988 B`).
- **Requisitos técnicos obrigatórios para eventual implementação futura:**
  - Operar estritamente em modo *read-only* e opcional na camada Radar/Benchmark (sem efeito colateral em código, hooks ou Core).
  - Recalibrar limiares com escala explícita `noul` (`0–1`) e score *spread-aware* antes de habilitar decisões automáticas, tratando a queda observada de `ROUTE-03` (`0.6456` v1 → `0.5384` v2 no `W4-01`).
  - Limite estrito de `max_retries=1` em scripts novos.
- **Invariantes obrigatórios:**
  - Zero acoplamento por path privado ao Core (consumir apenas `ceh_core.api` / `CEH_PLUGIN_DIR`).
  - Política *fail-closed* preservada em erros/entradas `UNINSPECTABLE`.
  - Não alterar `ceh_decisions.py` no Core a partir deste repositório.

## 3. Plano de Probe (`benchmark-antigravity`)
- **Camada 1 (Determinística — gratuita):**
  - `uv run probe compare --baseline <H0> --candidate <H_cand> --suite deterministic --out antigravity_world/reports/wave5-helium-det/`
  - Testes unitários/AST específicos: `uv run pytest -q` *(baseline `OBSERVED`: `34 passed, 136 subtests passed in 1.63s`)*
- **Camada 2 (*Micro Behavioral Evals* — opcional, se envolver LLM):**
  - `uv run probe compare --baseline <H0> --candidate <H_cand> --suite e2e --runs <N> --max-cost <USD>` *(reporte consolidado em `benchmark-antigravity/benchmarks/models/report.md`)*
- **Critério de aprovação (Go/No-Go):**
  - Limiares `noul` (`0–1`) e *spread-aware* recalibrados e validados para `ROUTE-03` sem regressão frente ao baseline v1 (`0.6456`) / v2 (`0.5384`).
  - `0` alterações em arquivos do Core e `0` regressões na suíte `uv run pytest -q`.
  - Comportamento *fail-closed* confirmado em falhas de chamada com `max_retries=1`.

## 4. Rollback & Gatilho de Revisão
- **Rollback:** Nenhuma alteração de runtime ou Core foi realizada; para reverter a proposta basta remover/arquivar o documento e manter o registro `W5-DEC2-01` em `EXPERIENCE.md` em `< 1 min`.
- **Gatilho de revisão:** nova versão de `gemini-decision-2` ou atualização de `ceh_decisions.py` no Core, conclusão da recalibração de `ROUTE-03` em `benchmark-antigravity/benchmarks/models/report.md`, ou disponibilidade de nova geração de modelo no `agy models` local.

## 5. Decisão Pós-Probe *(preencher após execução)*
- **Resultado:** `ADIADO` *(piloto Core ativo em `ceh_decisions.py`; pré-gate opcional Radar/Benchmark pendente de recalibração e Probe)* | **Evidência:** `antigravity_world/reports/wave5-helium-det/` e `benchmark-antigravity/benchmarks/models/report.md` *(aguardam consolidação de calibração `noul` 0–1 / *spread-aware*)*.
- **Registro obrigatório:** migrado para `EXPERIENCE.md` (`W5-DEC2-01`) em `2026-12-21`.
