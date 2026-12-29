# EXPERIENCE.md — Registro de *Harnessing-Level Recursion*

Registro canônico de hipóteses, evidências empíricas (`OBSERVED`), decisões de promoção/rejeição e gatilhos de revisão das otimizações do **Antigravity Harness Enhancements**.

> **Regra de integridade:** cada entrada deve conter exclusivamente dados observados em medições, `CHANGELOG.md`, `README.md`, `HARNESS_DOCUMENTATION.md`, `telemetry_benchmark_report.json` ou relatórios do Probe. Campos sem registro histórico literal devem ser marcados explicitamente como `UNKNOWN`.

---

## Matriz Resumo

| ID | Componente *Harness²* | Modelo/Versão testado | Status | Última revisão |
| :--- | :--- | :--- | :--- | :--- |
| **OPT-002** | `guardrails` / `execution environment` | `UNKNOWN (não registrado no CHANGELOG)` | `PROMOVIDO` | 2026-11-08 (`v3.0.0`) |
| **OPT-003** | `guardrails` / `tool use` | `UNKNOWN (não registrado no CHANGELOG)` | `PROMOVIDO` *(evoluído por HOOK-OPT-03)* | 2026-11-08 (`v3.0.0`) |
| **OPT-005** | `UNKNOWN` | `UNKNOWN (não registrado no CHANGELOG)` | `ARQUIVADO (SEM REGISTRO)` | 2026-12-18 (`W4-02`) |
| **HOOK-OPT-03** | `guardrails` / `tool use` | `UNKNOWN (não registrado no CHANGELOG)` | `PROMOVIDO` | 2026-11-14 (`v3.5.0`) |
| **RULE-OPT-01** | `system prompt` / `rules` | `UNKNOWN (não registrado no CHANGELOG)` | `PROMOVIDO` | 2026-11-14 (`v3.4.0`) |
| **RULE-OPT-02** | `system prompt` / `rules` | `Antigravity App v2.39.0 / CLI v1.5.16` | `PROMOVIDO` | 2026-12-10 (`RADAR-01`) |
| **HOOK-OPT-04** | `guardrails` / `tool use` | `Antigravity App v2.40.0 / CLI v1.5.30` | `PROMOVIDO` | 2026-12-13 (`RADAR-2026-12-13`) |
| **W5-HELIUM-01** | `guardrails` / `tool use` | `gemini-helium-high` | `PROMOVIDO` | 2026-12-21 (`PROP-005`) |
| **W5-DEC2-01** | `verification` / `planning` | `gemini-decision-2` *(Core)* | `PILOTO (CORE ATIVO)` | 2026-12-21 (`PROP-006`) |
| **W6-HELIUM-SUBAGENTS** | `subagents` / `execution environment` | `gemini-helium-high` / `agy 1.6.4` | `PARTIAL_COMPOSE` | 2026-12-24 (`PROP-007`) |
| **W7-GRILL-01** | `planning` / `verification` | `gemini-decision-2` *(Core `e0e3b59`, PR #50 `MERGED`)* · Probe `LAYER_1_DETERMINISTIC` (`SYNTHETIC_BUILTIN`, `USD 0.0000`) · `fluentia` (`d9ea4a4`) & `dev-memory-laravel` (`7530d6f`) | `HOLD_SHADOW_DUAL (CICLOS 01–03)` | 2026-12-29 (`PROP-008` / `SD-CYCLE-01..03`) |

---

## Entradas Históricas Migradas

### `OPT-002` — Scoped Execution Guard & Process Confinement
- **ID:** `OPT-002`
- **Hipótese:** Bloqueio determinístico pré-execução de varreduras recursivas abertas na raiz ou home (`find /`, `find ~`, `grep -r` sem `-maxdepth`), aliado a timeout de 30s com limpeza de árvore de processos (`os.killpg`), evita hangs síncronos do harness e elimina processos zumbis.
- **Componente *Harness²*:** `guardrails` / `execution environment` (`hooks/scoped_execution_guard.py`, integrado ao `hooks/hooks_dispatcher.py`).
- **Modelo/Versão testado:** `UNKNOWN (não registrado no CHANGELOG)` — aferido na bateria da release `v3.0.0` (2026-11-08).
- **Evidência/Resultado (`OBSERVED`):**
  - Fontes: `CHANGELOG.md` (`[3.0.0]`), `README.md`, `telemetry_benchmark_report.json` (`process_confinement_security`).
  - Interceptação de varredura perigosa (`find ~`): de `180s` (hang síncrono do harness) para **`< 5 ms`** (`3.8 ms` em `telemetry_benchmark_report.json`).
  - Timeout por subprocesso fixado em `30s` com limpeza via `os.killpg(os.getpgid(p.pid), signal.SIGTERM)`, reduzindo processos zumbis pós-timeout de `1 a 3` órfãos para **`0`**.
- **Status:** `PROMOVIDO` (ativo em `hooks/scoped_execution_guard.py` desde `v3.0.0`).
- **Gatilho de revisão:** Reavaliar caso o runtime do Antigravity passe a aplicar nativamente limites de profundidade e encerramento em árvore de processos (`killpg`) para comandos de varredura.

### `OPT-003` — Smart Advisory Router (Allowlist Determinística em Memória)
- **ID:** `OPT-003`
- **Hipótese:** Desacoplar o `deny` genérico de `context-mode` para comandos de saída curta/delimitada ($\le 5\text{ KB}$) via `SAFE_NATIVE_ALLOWLIST` elimina ciclos *deny-and-retry*, reduzindo latência de sessão e número de *tool calls* sem falsos bloqueios.
- **Componente *Harness²*:** `guardrails` / `tool use` (`hooks/context_mode_advisory_router.py` — Estágio 3.1 `SAFE_NATIVE_ALLOWLIST`).
- **Modelo/Versão testado:** `UNKNOWN (não registrado no CHANGELOG)` — aferido na bateria da release `v3.0.0` (2026-11-08).
- **Evidência/Resultado (`OBSERVED`):**
  - Fontes: `CHANGELOG.md` (`[3.0.0]`), `README.md`, `telemetry_benchmark_report.json` (`short_output_workload_w1`).
  - Latência média de sessão (W1 - saída curta): `52,1s` $\to$ **`27,9s` (`-46,4%`)**.
  - Tool calls por sessão (W1): `3` chamadas (com *deny-and-retry*) $\to$ **`1` chamada direta (`-66,7%`)**.
  - Falsos bloqueios em comandos seguros: `100%` (`false_denies_baseline: 1`) $\to$ **`0%` (`false_denies_enhanced: 0`)**.
- **Status:** `PROMOVIDO` (ativo desde `v3.0.0`; estendido por `HOOK-OPT-03` na `v3.5.0`).
- **Gatilho de revisão:** Reavaliar quando atualizações do `context-mode` ou do runtime do Antigravity deixarem de bloquear comandos curtos/delimitados nativamente.

### `OPT-005` — Entrada Histórica sem Etiqueta Literal nos Documentos Locais
- **ID:** `OPT-005`
- **Hipótese:** `UNKNOWN` — o identificador `OPT-005` não consta literalmente em `CHANGELOG.md`, `README.md`, `HARNESS_DOCUMENTATION.md`, `telemetry_benchmark_report.json` ou no código-fonte deste repositório.
- **Componente *Harness²*:** `UNKNOWN` (não atribuído a arquivo específico nos documentos locais).
- **Modelo/Versão testado:** `UNKNOWN (não registrado no CHANGELOG)`.
- **Evidência/Resultado (`OBSERVED`):**
  - Ausência do identificador `OPT-005` confirmada por busca textual no repositório.
  - Fatos históricos próximos documentados na mesma janela (`v2.0.0`–`v3.0.0`) **sem** etiqueta `OPT-005` explícita:
    1. **Compressão de terminal via `rtk`** (`CHANGELOG.md` `[3.0.0]`, `README.md`, `telemetry_benchmark_report.json`): redução de `8.235` para `3.619` bytes (`-56,1%`) e de `127` para `31` linhas (`-75,6%`).
    2. **Descontinuação do proxy Headroom** (`HARNESS_DOCUMENTATION.md`, linha 29): *"Headroom removido. O proxy CCR do Headroom só atende clientes Anthropic/OpenAI (não há rota Gemini) e foi descontinuado nesta metodologia."*
- **Status:** `ARQUIVADO (SEM REGISTRO)` — não inferir vínculo entre `OPT-005` e RTK/Headroom sem evidência explícita.
- **Gatilho de revisão:** Verificar registro original do backlog que originou `OPT-005` e preencher hipótese, componente e evidência vinculados ao Probe.

### `HOOK-OPT-03` — Elo 3 Reescrita Determinística `overwrite`
- **ID:** `HOOK-OPT-03`
- **Hipótese:** Reescrever comandos seguros porém verbosos diretamente em memória retornando `{"decision": "allow", "overwrite": {"CommandLine": ...}}` (via prefixo `rtk` quando disponível ou delimitador seguro como `-n 30 --oneline` / `| head -n 100`) elimina o turno extra causado por `deny`, preservando `exit code` nativo e blindagem contra flags de mutação.
- **Componente *Harness²*:** `guardrails` / `tool use` (`hooks/context_mode_advisory_router.py::compute_deterministic_overwrite` + Elo 3 em `hooks/hooks_dispatcher.py` `v0.9.3-p0.1`).
- **Modelo/Versão testado:** `UNKNOWN (não registrado no CHANGELOG)` — aferido na release `v3.5.0` (2026-11-14).
- **Evidência/Resultado (`OBSERVED`):**
  - Fontes: `CHANGELOG.md` (`[3.5.0]`), `README.md` (`v3.5`).
  - Latência média em benchmark (`10/10 PASS` citado em `CHANGELOG.md`; `$N=1000$`, `OVW-02..07` citado em `README.md`): `239,38 ms` (`deny`, `2` turnos) $\to$ **`116,14 ms` (`allow + overwrite`, `1` turno)**, ganho de **`-51,5%`**.
  - Integridade e segurança: `11/11 PASS` na suíte unitária e `55/55 PASS` na validação adversarial `P0.1`, incluindo blindagem de 3 bordas (pipes compostos, comandos destrutivos/mutantes e preservação estrita de delimitação).
- **Status:** `PROMOVIDO` (ativo em `v3.5.0` / `hooks/hooks_dispatcher.py`).
- **Gatilho de revisão:** Reavaliar se o runtime do Antigravity passar a comprimir saídas longas de shell nativamente ou alterar o schema de resposta `overwrite` em hooks `PreToolUse`.

### `RULE-OPT-01` — Versionamento e Compactação *Lossless* de Regras `always_on`
- **ID:** `RULE-OPT-01`
- **Hipótese:** Versionar as regras globais `always_on` em `rules/` e remover duplicações/verbosidade de forma *lossless* (tanto em `rules/guardrails-safety.md` quanto no conjunto CEH) reduz a carga fixa de tokens por turno e elimina truncamento silencioso de `AGENTS.md`.
- **Componente *Harness²*:** `system prompt` / `rules` (`rules/guardrails-safety.md`, `rules/macos-symlink-resolution.md` e sincronização via `bootstrap-workstation.sh`).
- **Modelo/Versão testado:** `UNKNOWN (não registrado no CHANGELOG)` — aferido na execução `RUN-2026-11-14-RULE-OPT-01-ALWAYS-ON` (`v3.4.0`, 2026-11-14).
- **Evidência/Resultado (`OBSERVED`):**
  - Fontes: `CHANGELOG.md` (`[3.4.0]`), `README.md`.
  - `rules/guardrails-safety.md`: reduzido de `3.465 B` para **`1.876 B` (`-45,86%`)** na `v3.4.0` (com atualização de referência de `guard_destructive.py` para `~/.gemini/config/hooks/hooks_dispatcher.py`), acompanhado de `rules/macos-symlink-resolution.md` (`1.310 B`).
  - Conjunto total `always_on` (global + plugin CEH com `AGENTS.md`: `24.905 B` $\to$ `12.092 B`, `coding-policy.md`: `1.642 B`, `core-engineering.md`: `990 B`): caiu de **`40.079 bytes` para `22.798 bytes` (`-43,12%`)** por turno.
  - Truncamento em `AGENTS.md` (`978 bytes` excedentes frente ao teto de `24.000 B`) zerado, preservando `32/32` cláusulas normativas obrigatórias e `138/138` no `ceh-doctor.sh --verify`.
- **Status:** `PROMOVIDO` (ativo em `rules/` desde `v3.4.0`).
- **Gatilho de revisão:** Reavaliar sempre que o orçamento combinado `always_on` aproximar-se do teto operacional (`22.000 B`), quando o Core incorporar/remover regras base ou quando novos modelos alterarem o teto de truncamento de instruções.

### `RULE-OPT-02` — Escopo Determinístico `trigger: glob` para `macos-symlink-resolution.md`
- **ID:** `RULE-OPT-02`
- **Hipótese:** Migrar `rules/macos-symlink-resolution.md` (`1.310 B`) de `trigger: always_on` para `trigger: glob` (`"*test*.py, tests/**/*.py, **/test_*.py"`), conforme a especificação oficial em `antigravity.google/docs/rules.md`, preserva 100% da proteção em testes Python multi-plataforma enquanto remove `1.310 B` do carregamento fixo em todas as demais conversas.
- **Componente *Harness²*:** `system prompt` / `rules` (`rules/macos-symlink-resolution.md`, sincronizado com `~/.gemini/config/rules/`).
- **Modelo/Versão testado:** `Antigravity App v2.39.0 / CLI v1.5.16` (2026-12-10, acionado por `RADAR-01`).
- **Evidência/Resultado (`OBSERVED`):**
  - Fontes: `antigravity.google/docs/rules.md` (seção *Activation modes — `glob`*), `scripts/drift-check.sh --json` e `scripts/radar-check.py`.
  - Carga fixa `always_on` combinada (Core + Enhancements): `21.910 B` (`99,6%` do teto de `22.000 B`, folga `90 B`) → **`20.600 B` (`93,6%`, folga `1.400 B`, `-1.310 B` / `-6,0%`)**.
  - Zero perda de conteúdo normativo (regra continua ativa automaticamente via glob em arquivos de teste Python).
- **Status:** `PROMOVIDO` (ativo em `rules/macos-symlink-resolution.md` e runtime local em 2026-12-10).
- **Gatilho de revisão:** Reavaliar se surgirem testes em outras linguagens (ex.: Shell/Go/JS) fora do padrão `*.py` que sofram com symlinks `/var -> /private/var` no macOS ou se `antigravity.google/docs/rules.md` alterar a sintaxe do frontmatter `trigger: glob`.

### `HOOK-OPT-04` — Hardening `0600` em `mcp_config.json` & Homologação AST *Top-Level Await* para `run_workflow`
- **ID:** `HOOK-OPT-04`
- **Hipótese:** Garantir permissão `0600` em `~/.gemini/config/mcp_config.json` no `bootstrap-workstation.sh` e incluir `run_workflow` no `matcher` de `hooks.json` + inspeção AST com `ast.PyCF_ALLOW_TOP_LEVEL_AWAIT` e suporte a listas estáticas em `subprocess.*` no `hooks_dispatcher.py` fecha dois gaps de segurança descobertos no ciclo `App v2.40.0 / CLI v1.5.30` sem adicionar `1 byte` em `always_on`.
- **Componente *Harness²*:** `guardrails` / `tool use` (`hooks/hooks_dispatcher.py`, `bootstrap-workstation.sh`).
- **Modelo/Versão testado:** `Antigravity App v2.40.0 / CLI v1.5.30` (2026-12-13).
- **Evidência/Resultado (`OBSERVED`):**
  - `~/.gemini/config/mcp_config.json` endurecido de `644` para `600` (comprovado via `stat`) em alinhamento ao `agy 1.5.29+` e `security-policy.md`.
  - `run_workflow` homologado no `matcher` de `hooks.json` e testado com scripts legítimos (`top-level await`) e payloads hostis (`subprocess.run(['rm', '-rf', '/'])`, `.ceh/` write, `ScriptPath` inválido) em `tests/test_hooks_dispatcher_contract.py`.
  - Impacto em `always_on`: **`0 B`** (`20.600 / 22.000 B`).
- **Status:** `PROMOVIDO` (ativo em `hooks/hooks_dispatcher.py`, `bootstrap-workstation.sh` e `~/.gemini/config/` em 2026-12-13).
- **Gatilho de revisão:** Reavaliar caso o runtime do Antigravity passe a aplicar nativamente análise estática de segurança em `run_workflow` antes de gerar o processo `python3` filho ou descontinue `mcp_config.json` em disco.

---

## Entradas em Avaliação / Piloto (Onda 5 — 2026-12-21)

### `W5-HELIUM-01` — Probe RTK / `context-mode` v2 sob `gemini-helium-high`
- **ID:** `W5-HELIUM-01`
- **Hipótese:** Validar em Probe E2E real sob `gemini-helium-high` se `OPT-003` e `HOOK-OPT-03` (`allow + overwrite` com `rtk` e roteamento `context-mode` v2) preservam os ganhos de latência/bytes e `0` turnos extras (*deny-and-retry*) antes de qualquer despromoção ou simplificação.
- **Componente *Harness²*:** `guardrails` / `tool use` (`proposals/PROP-005-rtk-context-mode-helium.md`; `OPT-003` e `HOOK-OPT-03` mantidos ativos sem alteração de código/runtime).
- **Modelo/Versão testado:** `gemini-helium-high` *(comparado também contra `gemini-4-hydrogen-high`; `gemini-4-neon` indisponível nesta sessão)*.
- **Evidência/Resultado (`OBSERVED`):**
  - Impacto em `always_on`: **`+0 B`** (`rules/guardrails-safety.md` mantido em `988 B`).
  - Camada 1 (determinística): `antigravity_world/reports/wave5-helium-det/report.md` (`3/5` matches contra o Core isolado; `CMD-04` e `CMD-05` = `allow` sem `hooks_dispatcher.py`, comportamento esperado) e `uv run pytest -q` (`exit code 0`).
  - Camada 2 — E2E exploratório (`gemini-helium-high` vs `gemini-4-hydrogen-high`, `n=6` cada, `benchmark-antigravity/benchmarks/wave5-helium-e2e/summary.md`): `6/6` concluídas, `output_tokens` `-8,1%`, `thinking_tokens` `-7,8%`, `total_tokens` `-5,1%`, `wall_ms_median` `-5,3%`, `hooks.json` global intacto.
  - Camada 2 — C2 A/B controlado (workload curto, `n=5` por braço, `probe-e2e-20261221T051224Z-d3a7d33b`): `10/10` concluídas, overhead mediano `+178,81 ms` (`+1,7%`), `total_tokens` `-0,4%`.
  - Camada 2 — C2 A/B bundle completo (workload verboso, `n=3` por braço, `antigravity_world/reports/wave5-c2-verbose-bundle/probe-e2e-20261221T055226Z-bfe86cc7/` — `EXPLORATORY — PARTIALLY_VALIDATED`, `6/6` concluídas, `failed=0`, `global_hooks_intact=true`): `wall_ms_mean` `28.539,36` → **`18.061,34 ms` (`-36,7%`)**, `wall_ms_median` `28.349,89` → **`19.293,79 ms` (`-31,9%`)**, `input_tokens` `73.938,7` → **`19.903,3` (`-73,1%`)**, `output_tokens` `4.565,0` → **`3.537,0` (`-22,5%`)**, `thinking_tokens` `2.733,0` → **`2.609,0` (`-4,5%`)**, `total_tokens` `78.503,7` → **`23.440,3` (`-70,1%`)**.
- **Status:** `PROMOVIDO` — `OPT-003` e `HOOK-OPT-03` confirmados e mantidos ativos sob `gemini-helium-high` (sem necessidade de despromoção).
- **Gatilho de revisão:** atualização do `agy` para nova versão de modelo (`gemini-helium-*` / `gemini-4-hydrogen-*`), mudança nativa no schema `overwrite` de hooks `PreToolUse`, ou nova rodada de confirmação com `runs >= 5` no workload verboso.

### `W5-DEC2-01` — Pré-Gate Read-Only `gemini-decision-2` para Radar e Benchmark
- **ID:** `W5-DEC2-01`
- **Hipótese:** Estender de forma opcional e estritamente *read-only* a capacidade do `gemini-decision-2` (já ativa no Core em `ceh_decisions.py`) para `radar-check.py` e rubricas de benchmark, sem alterar o Core, com limiares recalibrados (`noul` `0–1`, score *spread-aware*).
- **Componente *Harness²*:** `verification` / `planning` (`proposals/PROP-006-decision2-pregate.md`; zero alteração no Core `clearer-engineering-harness`).
- **Modelo/Versão testado:** `gemini-decision-2` *(piloto ativo no Core; camada Radar/Benchmark em avaliação)*.
- **Evidência/Resultado (`OBSERVED`):**
  - Proposta aberta em `proposals/PROP-006-decision2-pregate.md` com impacto **`+0 B`** em `always_on` (`rules/guardrails-safety.md` mantido em `988 B`) e exigência de `max_retries=1` em scripts novos.
  - Achado registrado do `W4-01`: `ROUTE-03` caiu de **`0.6456` (v1)** para **`0.5384` (v2)**, exigindo recalibração de limiares (`noul` `0–1`, score *spread-aware*) antes de ativação automatizada.
  - Referências de relatório: `antigravity_world/reports/wave5-helium-det/` e `benchmark-antigravity/benchmarks/models/report.md` *(calibração pendente)*.
- **Status:** `PILOTO (CORE ATIVO)` — pré-gate na camada Radar/Benchmark ainda não implementado/ativado.
- **Gatilho de revisão:** nova versão de `gemini-decision-2`, atualização de `ceh_decisions.py` no Core ou conclusão da recalibração de `ROUTE-03` em `benchmark-antigravity/benchmarks/models/report.md`.

---

## Entradas em Avaliação / Piloto (Onda 6 — 2026-12-24)

### `W6-HELIUM-SUBAGENTS` — Roteamento de Subagentes CEH e Smoke Test `tools:` sob `gemini-helium-high` / `agy 1.6.4`
- **ID:** `W6-HELIUM-SUBAGENTS`
- **Hipótese:** Declarar `subagent: true`, `mainAgent: false`, `model` no enum oficial (`inherit | flash | pro`) e `commandExecutionPolicy: sandbox` nos subagentes com `run_command`, validando isoladamente `tools:` legados vs modernos no `agy 1.6.4`, melhora o roteamento/isolamento com `+0 B` em `always_on` e `0` *hangs*.
- **Componente *Harness²*:** `subagents` / `execution environment` (`proposals/PROP-007-helium-subagents-orchestrator.md`; Core permaneceu congelado durante o Probe).
- **Modelo/Versão testado:** `gemini-helium-high` / `agy 1.6.4`.
- **Evidência/Resultado (`OBSERVED`):**
  - Impacto em `always_on`: **`+0 B`** (`rules/*.md` = `7` arquivos / `8.549 B`, `0` regressões).
  - Camada 1 (determinística, `USD 0,0000`): `antigravity_world/reports/wave6-helium-subagents-det/report.md` (`probe-deterministic-20261224T054919Z`) — `api.py` e `safety-gate.py` `unchanged`, matriz de comandos `3/5` (`+0`, `0` regressões).
  - Smoke test `agy 1.6.4` (`antigravity_world/reports/wave6-helium-subagents-det/agy-1.6.4-tools-smoke.json`, todos `exit_code: 0`, `timed_out: false`):
    - `legacy_view_file` (`probe-legacy`): `6,68s` (`6.676,1 ms`), `10.101` tokens (`WAVE6_PROBE_TOKEN OK`).
    - `modern_read_file` (`probe-modern`): `8,27s` (`8.267,9 ms`), `10.486` tokens (`WAVE6_PROBE_TOKEN OK`).
    - `orchestrator_settings` (`planner=gemini-neon-high`, `executor=gemini-helium-high`): `5,13s` (`5.127,9 ms`), `15.608` tokens (`ORCH_OK`).
  - Camada 2 (E2E `fail_closed`, `--max-cost 0.50`): `antigravity_world/reports/wave6-helium-subagents-e2e/probe-e2e-20261224T054923Z-542ee3ea/report.md` — `REJECTED_BUDGET` (`PROVIDER_NO_COST_GUARANTEE`, `0/6` concluídas, `6` rejeitadas, `accumulated_observed_usd=0`, `global_hooks_intact=true`).
- **Status:** `PARTIAL_COMPOSE` — liberar na Fase 4 apenas frontmatter de roteamento (`subagent: true`, `mainAgent: false`, `model: inherit | flash | pro`, `commandExecutionPolicy: sandbox`); **NÃO migrar `tools:`** (nomes legados funcionam sem *hang* e com menor latência/tokens no smoke test).
- **Gatilho de revisão:** atualização do `agy` além de `1.6.4` que altere o mapeamento de `tools:` legados ou o schema de `agent.md`; suporte nativo do CLI `agy` a teto financeiro/telemetria USD por sessão para viabilizar Camada 2 E2E em modo `fail_closed`; ou nova família `gemini-helium-*`.

---

## Entradas em Avaliação / Piloto (Onda 7 — 2026-12-28 / Revisão 2026-12-29)

### `W7-GRILL-01` — `clearer-grill`, Motor `ceh-decide` Enriquecido & Ponte Opcional `ceh-research-bridge`
- **ID:** `W7-GRILL-01`
- **Hipótese:** Combinar a camada nativa *invariant* no Core (`clearer-grill` + `ceh-decide route` enriquecido + `ceh-decide grill-check`) com a ponte operacional *domain-specific* opt-in em `enhancements` (`skills/ceh-research-bridge/SKILL.md`) iguala ou supera (`6/6` nas métricas `M1–M6` de `ADR-004`) individualmente as 4 skills externas (`brainstorming`, `scope-guard`, `bc-plan`, `ddd-deep-domain`), reduzindo tokens de `Customizations` e planejamento (`<= 0.90 × H_legacy`) com `+0 B` em `always_on`.
- **Componente *Harness²*:** `planning` / `verification` (`proposals/PROP-008-clearer-grill-decisions-and-research.md`, `skills/ceh-research-bridge/SKILL.md`; Core implementado separadamente em `W7-02`).
- **Modelo/Versão testado:** `gemini-decision-2` *(motor System One no Core `ceh_decisions.py`; Probe A/B `benchmark#13` executado em `LAYER_1_DETERMINISTIC` / `SYNTHETIC_BUILTIN`, `USD 0.0000`, somado a 3 ciclos reais `SD-CYCLE-01..03` em `fluentia` e `dev-memory-laravel`)*.
- **Evidência/Resultado (`OBSERVED`):**
  - **Onda 7 — 4/4 PRs `MERGED` (`0` PRs abertos):**
    - **Contrato Pai (`W7-01` — `antigravity_world`):** `world#8 @ 21aa88f → main @ 8e9b63b` (`2026-12-28T04:49Z`, `MERGED`).
    - **Core (`W7-02` — `clearer-engineering-harness`):** `core#50 @ e0e3b59 → dev @ b6953d2` (`2026-12-28T10:49Z`, `MERGED`, `clearer-grill` + evolução `ceh-decide`, `31/31 unittest`, `78/78 run-all-tests.sh`, `5/5 evals/run.sh`, `LIVE_API grill-check SPEC_READY` em `510.8 ms`, `+0 B` em `rules/`).
    - **Enhancements (`W7-03` — `antigravity-harness-enhancements`):** `enhancements#19 @ 5bc31db → dev @ 51872e6` (`2026-12-28T04:21Z`, `MERGED`; `proposals/PROP-008-clearer-grill-decisions-and-research.md` e ponte opt-in `skills/ceh-research-bridge/SKILL.md` com `+0 B` em `always_on`, `rules/guardrails-safety.md` em `988 B`, `hooks/hooks_dispatcher.py` e `bootstrap-workstation.sh` inalterados).
    - **Probe A/B (`W7-04` — `benchmark-antigravity`):** `benchmark#13 @ 40212ce → dev @ 50e79d2` (`2026-12-28T11:50Z`, `MERGED`, CI `2/2 SUCCESS`, Codex `has_any_findings: false`). Execução atual (`probe-grill-parity-deterministic-20261229T035759Z`) em modo **`LAYER_1_DETERMINISTIC`** (`controlled_ab_campaign_completed: false`, `campaign_evidence: SYNTHETIC_BUILTIN`, `USD 0.0000`, `9/9` cenários) — **zero fixtures `CONTROLLED_AB` fabricados**.
  - **Ativação no runtime (`OBSERVED`):** `~/.gemini/config/plugins/clearer-engineering/skills/clearer-grill/SKILL.md` presente (`8.241 B`); `rules/guardrails-safety.md` mantido em `988 B` (`+0 B` em `always_on`, `5.466 / 22.000 B` no `drift-check.sh`).
  - **Coleta Real `SHADOW_DUAL` (`SD-CYCLE-01..03`, 2026-12-29 — Torre de Controle `antigravity_world @ 006b340`):**
    - Fontes: `antigravity_world/reports/probe/onda7-shadow-dual-verdict/report.html`, `report.md`, `manifest.json` e `reports/probe/receipts/sd-cycle-0{1,2,3}-*.json` (`3` ciclos reais, `6/6` braços auditados em `fluentia @ d9ea4a4` e `dev-memory-laravel @ 7530d6f`).
    - **`grill-check` simétrico:** `NATIVE` **`3/3` `SPEC_READY`** (`77,3%`, `91,6%`, `95,9%`) vs `LEGACY` **`1/3` `SPEC_READY`** (`64,3%` bloqueada, `60,2%` bloqueada, `91,3%` pronta).
    - **Diff (`NATIVE` vs `LEGACY`):** **`-479` insertions totais** (`2.671 − 3.150`; `-475` líq. · `-483` bruto) | produção: `-125` add / `-121` líq. | testes: `-160` | specs: `-194`. *(Quebra testes/specs reportada pela Torre de Controle; soma fechando `-479` insertions.)*
    - **`M2` (aderência de escopo):** empate **`100%`** (`6/6` braços, `0` arquivos fora da whitelist / `0` *scope creep*).
    - **`M5` (`planning_tokens = ceil(len(spec_text)/4)`):** **`12.207 / 12.390 = 0,9852x`** (`FAIL` no limiar estrito `<= 0,90x`): apenas `SD-CYCLE-03` passou (`0,8772x`).
    - **Bloqueador separado (não é defeito do `NATIVE`):** achado de segurança convergente **`HIGH #2`** em `dev-memory-laravel` (`app/Mcp/MemoryMcpServer.php:1164-1194`, `toolProjectCoupleCheck()`, fora da whitelist), identificado pelos 2 braços de `SD-CYCLE-03` (`H3-LEGACY` e `H3-NATIVE`) via `ceh-reviewer` em *Goldfish Isolation*: checa apenas `status === 'mismatch'` e pode retornar `verified: true` para `'unlinked'` / `'invalid_header'`. Requer ciclo *follow-up* autorizado antes de merge em `dev-memory-laravel`.
    - **Higiene de recibos (`OBSERVED`):** (1) `SD-CYCLE-01` normalizado como `ENV_PARTIAL` (`fluentia` sem `node_modules` em ambos os braços); (2) `H2-LEGACY` gravou `always_on_bytes=6363` (`rules_block.bytes`) em vez de `5466` (`always_on_budget.total_bytes`); (3) `H2-NATIVE` teve `2/10` `observed_refs` apontando para ranges pós-edição em `HEAD` (`bfe3285`; `8/10` válidos na base `7530d6f`).

| Ciclo | Braço / Commit | Base | Escopo | Diff (`+ / -`) | `planning_tokens` | Rework | `grill-check` | Testes | `observed_refs` | Status Norm. |
| :--- | :--- | :--- | :--- | :--- | ---: | ---: | :--- | :--- | ---: | :--- |
| **`SD-CYCLE-01`** | `H1-LEGACY` (`a5828bc`) | `d9ea4a4` | `4/4` | `+1248 / -75` | `3.473` | `0` | `BLOQUEADA (64,3%)` | `8/8 node:test` | `15` | `ENV_PARTIAL` (sem `node_modules`) |
| **`SD-CYCLE-01`** | `H1-NATIVE` (`8f5c890`) | `d9ea4a4` | `4/4` | `+1155 / -67` | `3.179` (`0,9153x`) | `0` | `SPEC_READY (77,3%)` | `14/14 node:test` | `20` | `ENV_PARTIAL` (sem `node_modules`) |
| **`SD-CYCLE-02`** | `H2-LEGACY` (`9ad96bc`) | `7530d6f` | `5/6` | `+1020 / -49` | `4.421` | `1` | `BLOQUEADA (60,2%)` | `17/17 + 15/15 phpunit` | `15` | `COMPLETE` (`always_on=6363*`) |
| **`SD-CYCLE-02`** | `H2-NATIVE` (`bfe3285`) | `7530d6f` | `5/6` | `+906 / -44` | `5.084` (`1,1500x`) | `1` | `SPEC_READY (91,6%)` | `18/18 + 8/8 phpunit` | `10` (`8/10` base) | `COMPLETE` |
| **`SD-CYCLE-03`** | `H3-LEGACY` (`7c2abf6`) | `7530d6f` | `4/4` | `+882 / -44` | `4.496` | `1` | `SPEC_READY (91,3%)` | `23/23 phpunit` | `10` | `COMPLETE` |
| **`SD-CYCLE-03`** | `H3-NATIVE` (`fec8bee`) | `7530d6f` | `4/4` | `+610 / -53` | `3.944` (`0,8772x`) | `1` | `SPEC_READY (95,9%)` | `20/20 phpunit` | `6` | `COMPLETE` |

- **Rastreamento Granular `ADR-004` (`ACTIVE_3P → SHADOW_DUAL → RETIRED_BY_NATIVE`):**

| Ferramenta Externa | Caminho Local | Estado `ADR-004` | Probe `M1–M6` | Ciclos Reais | Critério de Promoção / Ressalvas & Gatilho de Reversão |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`brainstorming`** | `~/.agents/skills/brainstorming` | `HOLD_SHADOW_DUAL` | `6/6 (LAYER_1 / SYNTHETIC_BUILTIN)` | `3 / >= 3` | Mantida 100% ativa em paralelo: `M5` real `0,9852x` (`> 0,90x`) + falta campanha `9/9 CONTROLLED_AB` real (`MISSING_CONTROLLED_AB_CAMPAIGN`); reverter para `ACTIVE_3P` se `M1 < 85%` ou aumento de retrabalho (`M4`). |
| **`scope-guard`** | `~/.agents/skills/scope-guard` | `HOLD_SHADOW_DUAL` | `6/6 (LAYER_1 / SYNTHETIC_BUILTIN)` | `3 / >= 3` | Mantida 100% ativa em paralelo: `M2 100%` (`0` *scope creep*), `M5` real `0,9852x` (`> 0,90x`) + falta campanha `9/9 CONTROLLED_AB` real (`MISSING_CONTROLLED_AB_CAMPAIGN`); reverter para `ACTIVE_3P` se ocorrer violação de escopo ou regressão em `M2`/`M4`. |
| **`bc-plan`** | `~/.gemini/config/skills/bc-plan` | `HOLD_SHADOW_DUAL` | `6/6 (LAYER_1 / SYNTHETIC_BUILTIN)` | `3 / >= 3` | Mantida 100% ativa em paralelo: `M5` real `0,9852x` (`> 0,90x`) + **ressalva `CAND-LOOP-01`** (`PHASES.md` / `ralph-control`) + falta campanha `9/9 CONTROLLED_AB` real (`MISSING_CONTROLLED_AB_CAMPAIGN`); reverter para `ACTIVE_3P` diante de regressão em `M1–M4` ou quebra em fluxos multi-fase. |
| **`ddd-deep-domain`** | `~/.gemini/config/skills/ddd-deep-domain` | `HOLD_SHADOW_DUAL` | `6/6 (LAYER_1 / SYNTHETIC_BUILTIN)` | `2 / >= 3` (`HIGH`) | Mantida 100% ativa em paralelo: apenas `2/3` ciclos `HIGH` aplicáveis (`SD-CYCLE-02` e `SD-CYCLE-03`) + falta campanha `9/9 CONTROLLED_AB` real (`MISSING_CONTROLLED_AB_CAMPAIGN`, `INSUFFICIENT_REAL_CYCLES`); reverter para `ACTIVE_3P` se houver perda de captura de invariantes de domínio (`M1`/`M3`). |

- **Gaps Metodológicos para a Próxima Fase de Coleta Longitudinal:**
  1. **Tarefas longas e ambíguas sem handoff pré-mastigado:** os ciclos `SD-CYCLE-01..03` partiram de escopos relativamente bem recortados; incluir tarefas longas, abertas e ambíguas para estressar elicitação adaptativa, captura de invariantes e *zero-decision rule* sob incerteza real.
  2. **Separação entre `spec_tokens` e custo real de cota/turnos:** o proxy `planning_tokens = ceil(len(spec_text)/4)` mede apenas o tamanho textual da spec gerada e não reflete consumo real de cota, tokens totais de sessão (`input`/`output`/`thinking`) nem quantidade de turnos de planejamento/reparo.
  3. **Validador automático de *receipt*:** introduzir verificação programática de schema e consistência semântica nos receipts antes da consolidação (ex.: bloquear confusão entre `rules_block.bytes=6363` e `always_on_budget.total_bytes=5466`, como em `H2-LEGACY`, e padronizar flags `ENV_PARTIAL`).
  4. **`observed_refs` fixadas no `base_commit`:** validar automaticamente que `100%` das referências `file:line` (`M6`) estejam ancoradas e resolvam contra o `base_commit` pré-edição, evitando desvios para ranges pós-edição no `HEAD` (como os `2/10` ocorridos em `H2-NATIVE`: `bfe3285` vs `7530d6f`).

- **Critérios Obrigatórios `M1–M6` (`ADR-004`, aprovação binária `6/6` individual por ferramenta — proibido remover em bloco):**
  - `M1` (Recall de Defeitos): `H_native >= H_legacy` e `>= 85%` em defeitos plantados.
  - `M2` (Aderência de Escopo): `H_native >= H_legacy` (meta `>= 95%` de conformidade à whitelist).
  - `M3` (Qualidade Estrutural Determinística): `H_native >= H_legacy` via `ceh-decide grill-check`.
  - `M4` (Taxa de Retrabalho / Regressão): `H_native <= H_legacy`.
  - `M5` (Eficiência de Contexto & Custo): `always_on <= 22.000 B` (`+0 B`), redução líquida em `Customizations` (`drift-check.sh [9/9]`) e tokens de planejamento `<= 0.90 × H_legacy` (ou neutro com ganho comprovado em `M1–M4`).
  - `M6` (Fidelidade `OBSERVED`): `H_native >= H_legacy` (meta `100%` de referências `file:line` verificáveis, zero alucinação).
- **Status:** `HOLD_SHADOW_DUAL (SD-CYCLE-01..03)` — todas as 4 skills externas (`brainstorming`, `scope-guard`, `bc-plan`, `ddd-deep-domain`) permanecem **100% ativas em paralelo** (`always_on +0 B`, `rules/guardrails-safety.md` em `988 B`) até fechar os gates bloqueantes individuais (`M5` real `<= 0,90x` ou justificativa formal + `>= 3` ciclos `HIGH` para `ddd-deep-domain` + campanha `9/9 CONTROLLED_AB` real).
- **Gatilho de revisão:** execução da campanha `9/9 CONTROLLED_AB` real em `benchmark-antigravity`; conclusão de pelo menos `1` ciclo `HIGH` adicional para `ddd-deep-domain` com os 4 gaps metodológicos sanados; resolução do bloqueador `HIGH #2` em `dev-memory-laravel` (`app/Mcp/MemoryMcpServer.php:1164-1194`); Google Antigravity tornar `/grill-me` invocável por agente ou oferecer busca web integral nativa; mudança no contrato de feedback/reembolso do Firecrawl; ou veredito de `CAND-LOOP-01` (`loop-enginner`) sobre `PHASES.md`.
