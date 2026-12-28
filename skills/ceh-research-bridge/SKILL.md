---
name: ceh-research-bridge
description: >-
  Ponte operacional opcional (fora do Core CEH) para pesquisa externa escalonada por custo
  (0 crédito primeiro), proteção anti-colisão com /browser, degradação graciosa para
  search_web e protocolo obrigatório de recuperação de créditos (Credit-Refund Loop) no Firecrawl.
compatibility: "Antigravity IDE/APP/CLI (agy), Claude Code, Muse, DSH, Hermes — opt-in fora do Core H0; consome sinais de ceh-decide route com fallback para search_web"
metadata:
  version: "1.0.0"
---

# CEH Research Bridge — Pesquisa Externa Escalonada & Credit-Refund Loop

Micro-skill operacional **opcional (`opt-in`)** mantida fora do Core (`H0`). Atende o slot `EXTERNAL_VERIFY` do `clearer-grill` consumindo diretamente os campos `recommended_research_tier` e `confirm_before_external_spend` retornados por `ceh-decide route` (zero subcomando extra, zero acoplamento em `hooks/hooks_dispatcher.py` ou hooks `PreToolUse`).

---

## 1. Escada de Custo (0 Crédito Primeiro)

Percorra os degraus em ordem estrita e **pare no primeiro degrau suficiente**:

| Degrau | Custo | Fontes / Ferramentas | Quando Acionar |
| :--- | :--- | :--- | :--- |
| **Degrau 0** | `0` crédito | Repositório local (`grep`, `graphify`), `docs/specs/` e `dev-memory` (`memory_search` / `.dev-memory/learned-lessons.jsonl`) | Sempre primeiro; cobre `recommended_research_tier == "LOCAL_ONLY"`. |
| **Degrau 1** | `0` crédito | MCPs especialistas (`gemini-api-docs`, `Context7`) + espelhos `.md` / RSS / Atom oficiais via stdlib (`antigravity.google/docs/*.md`, `api/releases.json`, `blog/rss.xml`, `releases.atom`) | Docs oficiais, APIs e changelogs com endpoint público. **Proibido** gastar `firecrawl_scrape` nestas URLs salvo debug explícito de cache. |
| **Degrau 2** | `0` crédito Firecrawl | `search_web` nativo | Referências web leves e checagens pontuais (`recommended_research_tier == "NATIVE_FREE"`). |
| **Degrau 3** | Créditos Firecrawl | `firecrawl_search`, `firecrawl_scrape`, `firecrawl_map`, `alexandria_library_*` | **Somente** por pedido explícito do usuário **ou** quando `ceh-decide route` retornar `recommended_research_tier == "DEEP_EXTERNAL"` com `confirm_before_external_spend == False`. |

- **Gate de confirmação prévia:** se `recommended_research_tier == "DEEP_EXTERNAL"` e `confirm_before_external_spend == True` (`confidence < 0.75`), **confirmar explicitamente com o usuário antes** de executar qualquer chamada paga.

---

## 2. Gatilho Negativo Hard (Anti-Colisão com `/browser`)

É **terminantemente proibido** usar ferramentas `firecrawl_*` quando `recommended_research_tier == "BROWSER_UI"` **ou** quando a tarefa envolver qualquer uma das condições abaixo:
1. Login, sessão autenticada, cookies ou área restrita de conta;
2. Cliques, preenchimento de formulários, filtros dinâmicos ou fluxos interativos;
3. Endereços `localhost` ou serviços de desenvolvimento local;
4. Inspeção visual, DOM/CSS, layout, acessibilidade ou Core Web Vitals (LCP);
5. Páginas protegidas por CAPTCHA ou desafio anti-bot *(nunca contornar; parar e reportar ao usuário)*.

Nesses cenários, rotear obrigatoriamente para **`/browser`** ou **`chrome-devtools`**.

---

## 3. Degradação Graciosa & Teto de Custo

1. **Fallback sem bloqueio:** se as tools `firecrawl_*` não estiverem expostas ou autenticadas na sessão, degradar imediatamente para `search_web` (ou Degrau 1) emitindo literalmente:
   `FIRECRAWL_UNAVAILABLE (fallback: search_web)`
2. **Retry determinístico:** aplicar `max_retries=1` **somente** quando o erro retornar `retryable: true`. Em `retryable: false` (ex.: `400 INVALID_BODY`) ou falha persistente após 1 retry, parar e reportar.
3. **Timeout & teto financeiro:** impor timeout `<= 30s` por requisição Firecrawl (`<= 6s` em feeds stdlib) e exigir **confirmação humana obrigatória** antes de qualquer rodada estimada em **`> 25` créditos** (verificar saldo via `firecrawl_credit_usage` quando disponível).

---

## 4. Contrato Inviolável de Recuperação de Créditos (*Credit-Refund Loop*)

Após utilizar resultados do Firecrawl (inclusive se considerados inúteis), disparar o feedback correspondente dentro da janela válida:

1. **`firecrawl_search` → `firecrawl_search_feedback` (janela `<= 2 min`):**
   - Passar `searchId` (`id` retornado pela busca), `rating` (`"good" | "partial" | "bad"`) e os campos obrigatórios por classificação:
     - `"good"` → `valuableSources`;
     - `"partial"` → `valuableSources` ou `missingContent` (`[{topic, description}]`);
     - `"bad"` → `missingContent` ou `querySuggestions` (string).
   - Pular buscas que não retornam `id` (ex.: buscas em índices de papers).
2. **`firecrawl_scrape` / `parse` / `map` → `firecrawl_feedback` (janela `<= 2 min`):**
   - Passar `endpoint` (`"scrape" | "parse" | "map"`), `jobId` (`metadata.scrapeId` para `scrape`, `data.metadata.scrapeId` para `parse`, `id` para `map`) e **`note` substantiva obrigatória**.
   - **Aviso crítico:** omitir `note` retorna `400 INVALID_BODY` (`retryable: false`) e invalida o reembolso.
3. **Alexandria (`alexandria_library_*`) → `firecrawl_feedback` (janela `<= 20 min`):**
   - Passar `endpoint: "alexandria"` (sem `jobId`), `requestedWebsite`, `objective`, `rationale` e `rating` (`providerFeedback[].issue`: `"missing_provider" | "insufficient_coverage" | "provider_unavailable" | "other"`).
   - Tetos de reembolso: `10/dia por site` e `100/dia por time` (após `websiteCapReached: true` ou `dailyCapReached: true`, continuar enviando feedback sem esperar reembolso; envio tardio retorna `"FEEDBACK_WINDOW_EXPIRED"`).
4. **Opt-out, segurança e trilha de auditoria:**
   - Se a ferramenta de feedback não existir ou retornar `feedbackErrorCode: "TEAM_OPTED_OUT"`, pular sem workaround;
   - **Zero vazamento:** nunca enviar segredos, tokens, credenciais, nem HTML/texto bruto raspado nos campos de feedback (enviar apenas fontes, tópicos faltantes, códigos, notas curtas e URLs);
   - Registrar `spent / feedback_sent / refunded` + URLs verificadas no bloco de **Evidência Externa** de `docs/specs/<YYYY-MM-DD>-<slug>.md` *(nunca gravar specs em `.ceh/`)*.

---

## 5. Ativação Opt-In

Esta skill não é instalada automaticamente pelo `bootstrap-workstation.sh` para preservar o orçamento `Customizations` sob controle explícito. Para habilitá-la localmente:

```bash
ln -sfn ~/projects/antigravity-harness-enhancements/skills/ceh-research-bridge ~/.gemini/config/skills/ceh-research-bridge
```
