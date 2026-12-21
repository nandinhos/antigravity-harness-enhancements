#!/usr/bin/env bash
# sync_telemetry.sh — Sincroniza logs de telemetria da estação local para a branch remota dev-security-opt-01-p01
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET_BRANCH="${TELEMETRY_BRANCH:-dev-security-opt-01-p01}"

CURRENT_BRANCH="$(git -C "$REPO_DIR" symbolic-ref --quiet --short HEAD || true)"
if [ "$CURRENT_BRANCH" != "$TARGET_BRANCH" ]; then
    echo "ERRO: sync_telemetry.sh exige checkout na branch '$TARGET_BRANCH' (atual: '${CURRENT_BRANCH:-DETACHED_HEAD}')." >&2
    echo "Execute 'git -C \"$REPO_DIR\" checkout $TARGET_BRANCH' antes de sincronizar telemetria." >&2
    exit 1
fi

echo "==> Sincronizando telemetria em: $REPO_DIR (branch: $TARGET_BRANCH)"

# Coleta logs locais fora do repositório (CEH_TELEMETRY_DIR ou ~/.gemini/config/telemetry/runs)
# Faz merge append-only deduplicado para preservar eventos históricos e evitar duplicatas.
TELEMETRY_SOURCE_DIR="${CEH_TELEMETRY_DIR:-$HOME/.gemini/config/telemetry/runs}"
if [ -d "$TELEMETRY_SOURCE_DIR" ]; then
    SRC_REAL="$(realpath "$TELEMETRY_SOURCE_DIR")"
    DST_REAL="$(realpath -m "$REPO_DIR/telemetry/runs")"
    if [ "$SRC_REAL" != "$DST_REAL" ]; then
        mkdir -p "$REPO_DIR/telemetry/runs"
        for src_file in "$TELEMETRY_SOURCE_DIR"/*.jsonl; do
            [ -f "$src_file" ] && [ ! -L "$src_file" ] || continue
            dst_file="$REPO_DIR/telemetry/runs/$(basename "$src_file")"
            if [ ! -f "$dst_file" ]; then
                cp -p "$src_file" "$dst_file"
            else
                python3 -c 'import pathlib,sys; src,dst=pathlib.Path(sys.argv[1]),pathlib.Path(sys.argv[2]); nl=chr(10); existing=dst.read_text(encoding="utf-8").splitlines(); seen=set(existing); added=[ln for ln in src.read_text(encoding="utf-8").splitlines() if ln and ln not in seen and not seen.add(ln)]; added and dst.write_text(nl.join(existing+added)+nl,encoding="utf-8")' "$src_file" "$dst_file"
            fi
        done
    fi
fi

# Adiciona apenas a pasta telemetry/runs/
git -C "$REPO_DIR" add telemetry/runs/

# Commita se houver alterações
if ! git -C "$REPO_DIR" diff --cached --quiet; then
    TERMINAL_NAME="$(cat ~/.gemini/config/terminal.id 2>/dev/null || echo "terminal-local")"
    DATE_STR="$(date -u +%F)"
    git -C "$REPO_DIR" commit -m "chore (telemetry): sincronizar logs operacionais de $DATE_STR ($TERMINAL_NAME)

- Atualização periódica de logs em telemetry/runs/
- Registrado automaticamente pelo script de sincronização." --no-verify
    echo "==> Commit de telemetria registrado com sucesso."
else
    echo "==> Nenhum log novo para commitar."
fi

# Alinha commits remotos multi-terminal preservando escritas incrementais em andamento
echo "==> Sincronizando estado remoto (rebase + autostash)..."
git -C "$REPO_DIR" pull --rebase --autostash origin "$TARGET_BRANCH"

# Dispara o push para a branch de telemetria
echo "==> Enviando logs para origin $TARGET_BRANCH..."
git -C "$REPO_DIR" push origin "$TARGET_BRANCH"
echo "==> Sincronização concluída com sucesso."

