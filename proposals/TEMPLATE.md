# Proposta de Otimização (`Propose`): `<ID> — <Título Curto>`

- **Autor:** `<nome>` | **Data:** `YYYY-MM-DD`
- **Componente(s) *Harness²*** *(máx. 1–2)*: `<system prompt | tool use | guardrails | memory | execution environment | planning | verification | subagents>`
- **Escopo:** `<invariant (candidato a Core H0) | domain-specific (permanece em enhancements)>`
- **Modelo(s)-alvo:** `<ex.: gemini-3.8-flash / gemini-3.1-pro-high / etc.>`

---

## 1. Hipótese Mensurável
- **Problema observado:** `<gargalo em telemetry/runs/*.jsonl, falso positivo/negativo ou mudança de comportamento do modelo>`
- **Hipótese:** Se alterarmos `<componente>`, esperamos `<ganho quantificável em latência / bytes / tokens / acurácia>` porque `<mecanismo causal>`.

## 2. Mudança Proposta & Orçamento de Contexto
- **Arquivos tocados:** `<lista curta>`
- **Impacto em `always_on`:** `<+0 B | +N B / -M B (justificativa se > 0 B)>`
- **Invariantes obrigatórios:**
  - Zero acoplamento por path privado ao Core (consumir apenas `ceh_core.api` / `CEH_PLUGIN_DIR`).
  - Política *fail-closed* preservada em erros/entradas `UNINSPECTABLE`.

## 3. Plano de Probe (`benchmark-antigravity`)
- **Camada 1 (Determinística — gratuita):**
  - `uv run probe compare --baseline <H0> --candidate <H_cand> --suite deterministic --out <dir>`
  - Testes unitários/AST específicos: `<comando>`
- **Camada 2 (*Micro Behavioral Evals* — opcional, se envolver LLM):**
  - `uv run probe compare --baseline <H0> --candidate <H_cand> --suite e2e --runs <N> --max-cost <USD>`
- **Critério de aprovação (Go/No-Go):** `<ex.: latência p50 <= -20% e 0 regressões de segurança>`

## 4. Rollback & Gatilho de Revisão
- **Rollback:** `<como reverter isoladamente em < 1 min>`
- **Gatilho de revisão:** `<condição objetiva de modelo ou Core que torna esta mudança obsoleta ou exige reavaliação>`

## 5. Decisão Pós-Probe *(preencher após execução)*
- **Resultado:** `<PROMOVIDO | REJEITADO | ADIADO>` | **Evidência:** `<caminho do manifest.json / report.md>`
- **Registro obrigatório:** migrado para `EXPERIENCE.md` em `YYYY-MM-DD`.
