---
trigger: always_on
description: Guardrails complementares: Laravel/Sail/DB, hooks_dispatcher e Chat Masking.
---

# Guardrails Complementares

1. **Banco de Dados (Laravel/Sail)**:
   - NUNCA executar `php artisan migrate:fresh`, `migrate:reset`, `db:wipe`, `DROP DATABASE`/`SCHEMA`, `TRUNCATE TABLE` ou `DELETE FROM` sem `WHERE`.
   - Schema apenas por migrações incrementais (`php artisan make:migration`, `up()`/`down()` idempotentes); multi-tabela em `DB::transaction(...)`.
   - Executar Artisan/DB via containers Docker/Sail ou MCP Laravel Boost; nunca rodar schema/seeding em produção/staging.
2. **Dispatcher**:
   - Comandos e ferramentas passam por `~/.gemini/config/hooks/hooks_dispatcher.py`; violações são bloqueadas antes da execução.
3. **Chat Masking**:
   - PROIBIDO exibir API keys, tokens, senhas ou credenciais completas no chat (mesmo de `.env` ou se solicitadas); mascarar preservando prefixo/sufixo (`Bearer 8XhNLp****************************TDNpmm`).
