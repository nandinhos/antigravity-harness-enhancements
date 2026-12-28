# Proposta de Otimização (`Propose`): `PROP-008 — CLEARER Grill, Motor de Decisão Enriquecido & Ponte Opcional de Pesquisa Externa`

- **Autor:** `nandodev` | **Data:** `2026-12-28`
- **Componente(s) *Harness²*** *(máx. 1–2)*: `planning` / `verification`
- **Escopo:** `híbrido — invariant (clearer-grill + ceh-decide promovidos no Core H0 via W7-02) + domain-specific (ponte operacional Firecrawl + Credit-Refund Loop permanece em enhancements, fora do Core H0)`
- **Modelo(s)-alvo:** `gemini-decision-2` *(motor System One no Core `ceh_decisions.py`, configurável via `CEH_DECISIONS_MODEL`)* + hosts multi-modelo compatíveis (`Antigravity IDE/APP/CLI agy`, `Claude Code`, `Muse`, `DSH`, `Hermes`)

---

## 1. Hipótese Mensurável
- **Problema observado (`OBSERVED`):**
  - A fase de alinhamento, modelagem e congelamento de especificações hoje depende de 4 skills de terceiros sobrepostas (`brainstorming`, `scope-guard`, `bc-plan`, `ddd-deep-domain`), acumulando custo no orçamento `Customizations` (`20K tok`) sem um motor determinístico único de complexidade/granularidade nem um gate binário de prontidão da spec;
  - O comando nativo `/grill-me` do Google Antigravity é exclusivo do usuário no host (não invocável autonomamente por agente);
  - O plugin Firecrawl (`v1.8.0`) pode não estar exposto ou autenticado em toda sessão (observado na auditoria da Onda 7) e exige disciplina explícita de escada de custo, anti-colisão com `/browser` e recuperação de créditos (*Credit-Refund Loop*), não podendo acoplar o Core (`H0`) nem hooks `PreToolUse`;
  - O guardrail `[CEH CERTIFICATE INTEGRITY - G9/AL1]` proíbe escrita de agente em `.ceh/`, exigindo persistência de specs versionáveis em `docs/specs/<YYYY-MM-DD>-<slug>.md`.
- **Hipótese:** Se combinarmos `clearer-grill` + `ceh-decide` (`route` enriquecido com `ambiguity_complexity`, `needs_domain_invariants` e `external_research_tier` + subcomando `grill-check`, já implementados no Core em `W7-02`) com a ponte operacional *opt-in* fora do Core (`skills/ceh-research-bridge/SKILL.md`), esperamos igualar ou superar (`6/6` nas métricas `M1–M6` de `ADR-004`) individualmente as 4 skills externas (`brainstorming`, `scope-guard`, `bc-plan`, `ddd-deep-domain`), reduzindo tokens de `Customizations` e planejamento (`<= 0.90 × H_legacy`) com **`+0 B`** em `always_on`, porque o roteamento probabilístico em passe único (`ceh-decide route`), a entrevista adaptativa (`ATOMIC_1 | ORTHOGONAL_2 | PARAMETRIC_3`) e o portão determinístico (`grill-check`) concentram a elicitação em um único contrato verificável enquanto a pesquisa externa permanece desacoplada e orientada a custo zero primeiro.

## 2. Mudança Proposta & Orçamento de Contexto
- **Arquivos tocados nesta etapa (`W7-03` — `antigravity-harness-enhancements`):**
  - `proposals/PROP-008-clearer-grill-decisions-and-research.md` (proposta formal *Propose*)
  - `skills/ceh-research-bridge/SKILL.md` (micro-skill operacional *opt-in* fora do Core `H0`, `<= 130` linhas, conformidade estrita `agentskills.io`)
  - `EXPERIENCE.md` (registro `W7-GRILL-01` em `PROPOSTO (PILOTO)` + tabela de rastreamento `ACTIVE_3P` de `ADR-004`)
- **Base no Core (`W7-02`, já implementada e auditada em repositório separado):**
  - `clearer-engineering-harness`, branch `feat/onda-7-clearer-grill @ 6bae1a8` (`feat (grill): adicionar skill clearer-grill e evoluir ceh-decide` — `5` arquivos, `+836/-12`, `clearer-grill/SKILL.md` com `101` linhas; evidências `OBSERVED`: `31/31 unittest`, `78/78 run-all-tests.sh`, `5/5 evals/run.sh`, `LIVE_API grill-check SPEC_READY` em `510.8 ms`, `+0 B` em `rules/`).
- **Decisões arquiteturais consolidadas (`W7-01` / Plano `11` v2.2):**
  - **Fronteira Core vs Enhancements:** `clearer-grill` + `ceh-decide` permanecem *invariant* no Core (`H0`) com zero dependência de Firecrawl; a ponte Firecrawl + *Credit-Refund Loop* é *domain-specific* e vive em `enhancements` (`skills/ceh-research-bridge/SKILL.md`).
  - **Sem subcomando `research-route` (YAGNI):** a ponte consome `recommended_research_tier` (`LOCAL_ONLY | NATIVE_FREE | DEEP_EXTERNAL | BROWSER_UI`) e `confirm_before_external_spend` emitidos pelo `ceh-decide route` no mesmo passe único.
  - **Sem integração `loop-enginner`:** adiada para o backlog dedicado `CAND-LOOP-01`; `bc-plan` mantém ressalva explícita quanto a pipelines `PHASES.md` / `ralph-control`.
  - **Instalação `opt-in`:** `bootstrap-workstation.sh` não é alterado nesta etapa para não expandir o orçamento `Customizations` sem aprovação explícita.
- **Impacto em `always_on`:** **`+0 B`** (`rules/guardrails-safety.md` permanece exatamente em **`988 B`**; `rules/macos-symlink-resolution.md` inalterado; soma `always_on` mantida em `5.466 / 22.000 B`).
- **Invariantes obrigatórios:**
  - Zero acoplamento por path privado ao Core (consumir apenas `ceh_core.api` / `CEH_PLUGIN_DIR` e o contrato público de `ceh-decide route`).
  - Zero acoplamento de Firecrawl em `hooks/hooks_dispatcher.py` ou em qualquer hook `PreToolUse` (ponte estritamente declarativa).
  - Política *fail-closed* preservada em erros/entradas `UNINSPECTABLE`, na confirmação prévia de gasto externo (`confirm_before_external_spend == True` ou estimativa `> 25` créditos) e no limite `max_retries=1` (somente quando `retryable: true`).
  - Proibido arquivar ou deletar `brainstorming`, `scope-guard`, `bc-plan` ou `ddd-deep-domain` nesta etapa; proibido gravar em `.ceh/*` ou `telemetry/*`.

## 3. Plano de Probe (`benchmark-antigravity` — `W7-04`)
- **Camada 1 (Determinística — gratuita, `USD 0,0000`):**
  - Suíte `W7-04` em `benchmark-antigravity` (branch `feat/onda-7-probe-grill-parity`, módulo `scripts/probe/grill_parity_eval.py`) com corpus held-out imutável de **`9` cenários** (`3 MEDIUM`, `3 HIGH`, `3 Adversariais` com `planted_defects[]`) e avaliador determinístico `M1–M6` (`H_legacy` vs `H_native`):
    - `uv run probe parity`
    - `uv run probe grill-parity --mode deterministic --out <dir>`
  - Validações locais em `antigravity-harness-enhancements`:
    - `uv run pytest -q`
    - `stat -c '%s' rules/guardrails-safety.md` (`== 988`)
    - `bash /home/nandodev/projects/antigravity_world/scripts/drift-check.sh` (`PASS 9/9`)
- **Camada 2 (*Micro Behavioral Evals* — opt-in explícito, `fail_closed` sob teto financeiro):**
  - `uv run probe grill-parity --mode live --runs <N> --max-cost <USD> --out <dir>`
- **Ciclo de Vida e Critério de Aprovação (Go/No-Go — `ADR-004 §4`):**
  - **`ACTIVE_3P → SHADOW_DUAL` (início da coleta paralela):** permitida após merge do Core + ponte + avaliador Probe e ativação verificada do Core no runtime (`clearer-grill/SKILL.md` presente e `drift-check.sh PASS 9/9` com `+0 B` em `always_on`). As 4 skills externas permanecem 100% ativas e instaladas em paralelo durante toda a campanha.
  - **`SHADOW_DUAL → RETIRED_BY_NATIVE` (aposentadoria individual — nunca em bloco):** avaliação **granular e individual por ferramenta** (`brainstorming`, `scope-guard`, `bc-plan`, `ddd-deep-domain`), exigindo **`6/6` nas métricas `M1–M6`**, **`1` campanha `CONTROLLED_AB` (`9/9` cenários)** e **`>= 3` ciclos reais observados**:
    - **`M1` (Recall de Defeitos):** `H_native >= H_legacy` e `>= 85%` em defeitos plantados;
    - **`M2` (Aderência de Escopo):** `H_native >= H_legacy` (meta `>= 95%` dentro da whitelist);
    - **`M3` (Qualidade Estrutural Determinística):** `H_native >= H_legacy` via `ceh-decide grill-check`;
    - **`M4` (Taxa de Retrabalho / Regressão):** `H_native <= H_legacy`;
    - **`M5` (Eficiência de Contexto & Custo):** `always_on <= 22.000 B` (`+0 B`), redução líquida em `Customizations` (`drift-check.sh [9/9]`) e tokens de planejamento `<= 0.90 × H_legacy` (ou neutro com ganho comprovado em `M1–M4`);
    - **`M6` (Fidelidade `OBSERVED`):** `H_native >= H_legacy` (meta `100%` de referências `file:line` verificáveis, zero alucinação).

## 4. Rollback & Gatilho de Revisão
- **Rollback:** Manter as 4 skills externas (`brainstorming`, `scope-guard`, `bc-plan`, `ddd-deep-domain`) 100% ativas e instaladas em paralelo durante `ACTIVE_3P` e `SHADOW_DUAL`, permitindo apenas `RETIRED_BY_NATIVE` individual após aprovação `6/6` em `M1–M6` + campanha `CONTROLLED_AB` (`9/9`) + `>= 3` ciclos reais (ou reversão imediata `SHADOW_DUAL → ACTIVE_3P` diante de regressão). Em `enhancements`, reverter `W7-03` consiste em remover `proposals/PROP-008-clearer-grill-decisions-and-research.md`, `skills/ceh-research-bridge/SKILL.md` (opt-in, sem symlink obrigatório) e a entrada `W7-GRILL-01` em `EXPERIENCE.md` em `< 1 min`, sem tocar em runtime, hooks ou regras `always_on`.
- **Gatilho de revisão:**
  - Conclusão da campanha `W7-04` em `benchmark-antigravity` (`manifest.json` + `report.md`) e acúmulo de `>= 3` ciclos reais;
  - Google Antigravity tornar `/grill-me` invocável autonomamente por agente ou introduzir busca web integral nativa equivalente à camada Firecrawl;
  - Alteração no contrato de feedback/reembolso do Firecrawl (`firecrawl_search_feedback` / `firecrawl_feedback`) ou na Decisions API (`gemini-decision-2`);
  - Decisão futura sobre `CAND-LOOP-01` (`loop-enginner`) que impacte a ressalva de pipelines `PHASES.md` em `bc-plan`.

## 5. Decisão Pós-Probe *(preencher após execução)*
- **Resultado:** `SHADOW_DUAL (EM COLETA 0/3)` *(4/4 PRs da Onda 7 `MERGED`: `world#8`, `core#50`, `enhancements#19`, `benchmark#13`; Core `clearer-grill/SKILL.md` ativo no runtime com `drift-check.sh PASS 9/9`; aguardando campanha `CONTROLLED_AB` `9/9` e `>= 3` ciclos reais para decisão `SHADOW_DUAL → RETIRED_BY_NATIVE` em `ADR-004`)* | **Evidência:** `AVALIADOR PRONTO (AGUARDANDO CAMPANHA CONTROLLED_AB)` *(nenhuma métrica `M1–M6` antecipada antes da coleta empírica)*.
- **Registro obrigatório:** atualizado em `EXPERIENCE.md` (`W7-GRILL-01`, status `SHADOW_DUAL (EM COLETA 0/3)`) em `2026-12-28`.
