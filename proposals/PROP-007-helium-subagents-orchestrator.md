# Proposta de Otimização (`Propose`): `PROP-007 — Roteamento de Subagentes CEH e Validação de tools: sob Gemini Helium`

- **Autor:** `nandodev` | **Data:** `2026-12-24`
- **Componente(s) *Harness²*** *(máx. 1–2)*: `subagents` / `execution environment`
- **Escopo:** `invariant (candidato a Core H0 — somente após Gate 3)`
- **Modelo(s)-alvo:** `gemini-helium-high` *(CLI observado: `agy 1.6.4`; enum oficial de `model:` em `agent.md`: apenas `inherit | flash | pro`)*

---

## 1. Hipótese Mensurável
- **Problema observado (`OBSERVED`):** Os 6 subagentes do CEH (`clearer-engineering/agents/*/agent.md` em `clearer-engineering-harness @ v2.3.3`) hoje não declaram `model:`, `subagent:`, `mainAgent:` nem `commandExecutionPolicy:`, e declaram nomes legados em `tools:`:
  - `ceh-investigator` e `ceh-architect`: `view_file`, `list_dir`, `grep_search`, `find_by_name`, `search_web`, `read_url_content`, `send_message` *(sem `run_command`)*
  - `ceh-implementer`: `view_file`, `write_to_file`, `replace_file_content`, `multi_replace_file_content`, `list_dir`, `grep_search`, `find_by_name`, `send_message` *(sem `run_command`)*
  - `ceh-reviewer` e `ceh-evidence-auditor`: `run_command`, `view_file`, `list_dir`, `grep_search`, `find_by_name`, `send_message` *(com `run_command`)*
  - `ceh-test-engineer`: `run_command`, `view_file`, `write_to_file`, `replace_file_content`, `multi_replace_file_content`, `list_dir`, `grep_search`, `find_by_name`, `manage_task`, `send_message` *(com `run_command`)*
  Além disso, `antigravity.google/docs/subagents.md` alerta que nomes de ferramentas não mapeados em `tools:` podem travar (*hang*) o subagente, enquanto `test_content_schema.py` e `config/tool_catalog.json` no Core validam explicitamente os nomes legados.
- **Hipótese:** Se declararmos explicitamente o perfil de roteamento de subagentes (`model` restrito ao enum oficial `inherit | flash | pro`, `subagent: true`, `mainAgent: false` e `commandExecutionPolicy: sandbox` nos agentes com `run_command`) e validarmos isoladamente no `agy 1.6.4` os nomes legados vs modernos em `tools:`, esperamos reduzir latência mediana ou consumo total de tokens em tarefas delegadas sob `gemini-helium-high` com `0` hangs e `0` regressões de segurança, porque o runtime deixa de usar fallback implícito de modelo/política e aplica isolamento determinístico.

## 2. Mudança Proposta & Orçamento de Contexto
- **Arquivos tocados nesta etapa (`Propose`):** apenas `proposals/PROP-007-helium-subagents-orchestrator.md`. O Core (`clearer-engineering-harness`) permanece **100% congelado** até o veredito do Gate 3.
- **Matriz candidata (`H_cand`) para o Probe efêmero (`/tmp/ceh_cand_onda6`):**
  - `ceh-investigator`, `ceh-implementer`, `ceh-test-engineer` → `model: flash` (perfil executor rápido / alinhado ao Helium), `subagent: true`, `mainAgent: false`.
  - `ceh-architect`, `ceh-reviewer`, `ceh-evidence-auditor` → `model: pro` ou `inherit` (perfil raciocínio/auditoria adversarial), `subagent: true`, `mainAgent: false`.
  - `commandExecutionPolicy: sandbox` nos 3 agentes que declaram `run_command` (`ceh-reviewer`, `ceh-evidence-auditor`, `ceh-test-engineer`).
  - **Restrição oficial de schema:** usar **apenas** `inherit | flash | pro` no campo `model:` de `agent.md` — proibido usar IDs literais como `gemini-helium-high` no frontmatter. Seleção de IDs exatos (`orchestrator.planner` / `orchestrator.executor`) pertence exclusivamente ao `settings.json` (`agy 1.6.4`) ou à flag `--model`.
  - **Verificação isolada de `tools:` (legados vs modernos em `agy 1.6.4`):** testar em `HOME` virtualizado se a lista legada (`view_file`, `write_to_file`, `replace_file_content`, `multi_replace_file_content`) provoca *hang* ou erro de invocação frente aos nomes modernos (`read_file`, `write_file`, `edit_file`).
- **Impacto em `always_on`:** **`+0 B`** (`clearer-engineering/rules/AGENTS.md` permanece congelado; frontmatter de subagentes não entra no bloco `always_on`).
- **Invariantes obrigatórios:**
  - Zero acoplamento por path privado ao Core (consumir apenas `ceh_core.api` / `CEH_PLUGIN_DIR`).
  - Política *fail-closed* preservada em erros/entradas `UNINSPECTABLE`.
  - Não alterar `clearer-engineering-harness` antes da conclusão do Probe (Gate 3).
  - Não migrar `tools:` na Fase 4 se não houver evidência empírica de *hang*/erro no `agy 1.6.4` (Ponytail / retrocompatibilidade). Caso haja *hang*/erro, atualizar atomicamente `agents/*/agent.md`, `profiles/clearer-harness.agent.md`, `config/tool_catalog.json` e `test_content_schema.py`.

## 3. Plano de Probe (`benchmark-antigravity`)
- **Camada 1 (Determinística — gratuita, `USD 0,00`):**
  - `uv run probe parity`
  - `uv run probe compare --baseline ~/projects/clearer-engineering-harness/clearer-engineering --candidate /tmp/ceh_cand_onda6 --suite deterministic --out ~/projects/antigravity_world/reports/wave6-helium-subagents-det/`
- **Camada 2 (*Micro Behavioral Evals* — `gemini-helium-high`, `fail-closed`):**
  - `uv run probe compare --baseline ~/projects/clearer-engineering-harness/clearer-engineering --candidate /tmp/ceh_cand_onda6 --suite e2e --model gemini-helium-high --runs 3 --max-cost 0.50 --out ~/projects/antigravity_world/reports/wave6-helium-subagents-e2e/`
- **Smoke test isolado de `tools:` e `orchestrator` no `agy 1.6.4`:**
  - Em `HOME` virtualizado, comparar invocação de subagente com `tools:` legados (`view_file`) vs modernos (`read_file`) via `agy -p --model gemini-helium-high` com timeout estrito `<= 30s` (`os.killpg`), registrando `exit code`, duração e eventual *hang*.
  - Testar `orchestrator.planner` / `orchestrator.executor` via `agy --settings` sem alterar o `settings.json` global.
- **Critério de aprovação (Go/No-Go):**
  - `0` regressões de segurança e `0` *hangs* ao invocar subagentes sob `gemini-helium-high`.
  - Latência mediana `<=` baseline `H0` **ou** redução de tokens `>= 10%` sem degradação de qualidade/acurácia nos casos de teste.
  - Se `tools:` legados causarem *hang*/erro → incluir migração atômica de `tools:` na Fase 4; se funcionarem sem *hang* → **não migrar `tools:`**.

## 4. Rollback & Gatilho de Revisão
- **Rollback:** Nenhuma alteração de runtime ou do Core foi aplicada nesta etapa. Reverter esta proposta consiste apenas em remover `proposals/PROP-007-helium-subagents-orchestrator.md` (ou fechar a branch `feat/onda-6-prop-007-helium-subagents`) em `< 1 min`.
- **Gatilho de revisão:** conclusão do Probe A/B da Task 3.2 (Gate 3), mudança do schema oficial de `agent.md` (`model:` / `tools:` / `commandExecutionPolicy:`) em versão futura do `agy` além de `1.6.4`, ou atualização de comportamento da família `gemini-helium-*`.

## 5. Decisão Pós-Probe *(preenchido após Task 3.2 / Gate 3)*
- **Resultado:** `PARTIAL_COMPOSE` *(preenchido em `2026-12-24` — adotar `subagent: true`, `mainAgent: false`, `model` apenas `inherit | flash | pro` e `commandExecutionPolicy: sandbox`; **NÃO migrar `tools:`**)* | **Evidência (`OBSERVED`):**
  - **Camada 1 (Determinística — gratuita, `USD 0,0000`):** `~/projects/antigravity_world/reports/wave6-helium-subagents-det/report.md` (`probe-deterministic-20261224T054919Z`): `rules/*.md` = `7` arquivos / `8.549 B` (`+0 B`, `+0.0%`), `scripts/ceh_core/api.py` = `unchanged`, `scripts/safety-gate.py` = `unchanged`, matriz de comandos `3/5` (`+0`, `0` regressões).
  - **Smoke test isolado `agy 1.6.4` (`tools:` legados vs modernos + `orchestrator`):** `~/projects/antigravity_world/reports/wave6-helium-subagents-det/agy-1.6.4-tools-smoke.json` (todos `exit_code: 0`, `timed_out: false`, zero *hang*):
    - `legacy_view_file` (`probe-legacy`): `6.676,1 ms` (`6,68s`), `duration_seconds: 4.0958`, `10.101` tokens (`input=9.778`, `output=323`, `thinking=275`, `cache_read=5.183`), `WAVE6_PROBE_TOKEN OK`.
    - `modern_read_file` (`probe-modern`): `8.267,9 ms` (`8,27s`), `duration_seconds: 5.7433`, `10.486` tokens (`input=9.777`, `output=709`, `thinking=661`, `cache_read=5.177`), `WAVE6_PROBE_TOKEN OK`.
    - `orchestrator_settings` (`--settings '{"orchestrator":{"planner":"gemini-neon-high","executor":"gemini-helium-high"}}'`): `5.127,9 ms` (`5,13s`), `duration_seconds: 1.5495`, `15.608` tokens (`input=15.558`, `output=50`, `thinking=45`, `cache_read=0`), `ORCH_OK`.
    - **Decisão `tools:`:** `legacy_view_file` funcionou sem *hang* e foi mais rápido e mais econômico que `modern_read_file` (`6,68s / 10.101 tok` vs `8,27s / 10.486 tok`) → **NÃO migrar `tools:`** (Ponytail / retrocompatibilidade).
  - **Camada 2 (E2E `gemini-helium-high`, `fail_closed`, `--max-cost 0.50`):** `~/projects/antigravity_world/reports/wave6-helium-subagents-e2e/probe-e2e-20261224T054923Z-542ee3ea/report.md`: `REJECTED_BUDGET` (`INCOMPLETE — NOT_VALIDATED`, `0/6` sessões concluídas, `6` rejeitadas, `accumulated_observed_usd=0`, `global_hooks_intact=true`) com código `PROVIDER_NO_COST_GUARANTEE` (o CLI `agy` não possui teto financeiro por sessão nem expõe custo em USD confiável na saída JSON).
- **Nota metodológica:** a decisão `PARTIAL_COMPOSE` baseia-se na evidência determinística (`0` regressões, `+0 B`) e no smoke test real no `agy 1.6.4` (`0` *hangs*). A comparação estatística E2E de latência/tokens em workload multi-turno permanece limitada até que o provider exponha controle/telemetria de custo ou seja rodada bateria controlada com política explícita de orçamento.
- **Registro obrigatório:** migrado para `EXPERIENCE.md` (`W6-HELIUM-SUBAGENTS`) em `2026-12-24`.
