#!/usr/bin/env python3
"""
Sincronizador e Reparador de Metadados Antigravity (WSL -> Windows) — Otimizado O(1)
1. Associa conversas aos UUIDs dos projetos com base no workspace_uris (somente quando há pendências).
2. Garante títulos válidos onde estiver vazio.
3. Sincroniza com fast-path O(1) por conversationId no evento Stop (evitando varreduras 9P O(N))
   e throttle configurável para o backup de conversation_summaries.db.
4. Retorna JSON válido ({}) para compatibilidade estrita com o Stop Hook (protojson).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

PROJECT_MAP = {
    "projects/clearer-engineering-harness": "76673107-434a-4840-83db-1b0ae92657cf",
    "projects/verificador-deterministico": "15b68596-7443-4e75-a36c-41e886706394",
    "projects/events": "f9aafe1d-967d-441a-94a3-f45a20678788",
    "projects/skynet-v2": "1e12a4fa-fa44-42a4-95c0-80fa356457eb",
    "projects/eleicao": "26b4128c-8c0f-4620-a27d-67903b6dfed9",
    "projects/aidev-superpowers-v3-1": "549bffde-f798-49e2-81a1-8020cb18cad7",
    "projects/audit-legay": "ca5a0146-8adf-42f0-83b4-df6f89ba9b03",
    "projects/aviationstack_api": "4dd13701-0412-436c-8875-24510cd9587e",
    "projects/bruno-example": "e49cd811-e56e-4836-86f4-2065190e3e01",
    "projects/guest-list-pro": "2e40296a-6cbe-40a1-9756-f8ea71f508a6",
    "projects/metodo-akita": "33ad355b-7f77-4a59-bbae-eee80569757f",
    "projects/dev-memory-laravel": "476a112e-3472-42b9-b4ed-f1bb5016aa61",
    "projects/clickup_integration": "715ec129-fa38-4103-a017-d87131d2ccfb",
    "projects/devorq": "7cab3739-34e1-4d4f-aac0-a09e7861f4fa",
    "projects/neo-brutalist-theme": "8e270a92-4fb0-4c01-908b-508294247631",
    "projects/remessa-calc": "a0a080ba-de7c-43ea-8bc2-ff9cae0e1d4c",
    "projects/dash_orange": "cce78410-a4d7-4ca5-85e8-a6a9a5af00d9",
    "projects/EventosPro": "d21db2a7-1e0e-403f-9f51-869b2cdf2255",
    "projects/filament-design-kit": "e2111c77-5061-4fba-a703-c40b37b48d63",
    "projects/codex-report": "5b28e1e4-3542-42f1-8215-7348b95fec7c",
    "projects/nandorag": "57b78088-367b-4d1f-a504-6611202fc128",
    "projects/personal_fin": "0a2cbc48-c849-4f19-8e0b-605f7c682e1c",
    "projects/eventos-control": "06386542-669f-42bf-91bf-cd2f07f457aa",
}

_SAFE_CONV_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_COPY_CHUNK_SIZE = 64 * 1024
_SQLITE_MAGIC = b"SQLite format 3\x00"
# Absorve diferenca de resolucao temporal entre ext4 e NTFS/9P (2s)
_NTFS_MTIME_TOLERANCE_NS = 2_000_000_000
_SQLITE_BACKUP_TIMEOUT_SEC = 5.0
_SQLITE_DONE = getattr(sqlite3, "SQLITE_DONE", 101)


def safe_copy(src: Path, dst: Path, dry_run: bool = False) -> bool:
    if dry_run:
        return True
    tmp_dst = dst.with_name(f".{dst.name}.tmp.{os.getpid()}")
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        with open(src, "rb") as fsrc:
            with open(tmp_dst, "wb") as fdst:
                while True:
                    chunk = fsrc.read(_COPY_CHUNK_SIZE)
                    if not chunk:
                        break
                    fdst.write(chunk)
        os.replace(tmp_dst, dst)
        return True
    except Exception as e:
        try:
            if tmp_dst.exists():
                tmp_dst.unlink()
        except Exception:
            pass
        print(f"Aviso safe_copy {src.name} -> {dst.name}: {e}", file=sys.stderr)
        return False


def _read_hook_payload() -> Dict[str, Any]:
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return {}
        raw = sys.stdin.read()
        if not raw or not raw.strip():
            return {}
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _load_state(state_file: Path) -> Dict[str, Any]:
    if not state_file.is_file():
        return {}
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_state(state_file: Path, state: Dict[str, Any], dry_run: bool) -> None:
    if dry_run:
        return
    try:
        state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
        os.replace(tmp, state_file)
    except Exception as e:
        print(f"Aviso save_state: {e}", file=sys.stderr)


def _repair_wsl_db_if_needed(wsl_root: Path, wsl_db: Path, dry_run: bool) -> Dict[str, Any]:
    metrics = {"db_check_ran": False, "db_repairs_needed": False}
    if not wsl_db.exists():
        return metrics

    metrics["db_check_ran"] = True
    try:
        if dry_run:
            conn = sqlite3.connect(f"file:{wsl_db}?mode=ro", uri=True, timeout=10)
        else:
            conn = sqlite3.connect(wsl_db, timeout=10)
        cur = conn.cursor()

        cur.execute(
            """
            SELECT 1 FROM conversation_summaries
            WHERE project_id = ''
               OR project_id = 'default-cli-project'
               OR project_id IS NULL
               OR source = 'CORTEX_TRAJECTORY_SOURCE_CLI'
               OR title = ''
               OR title IS NULL
            LIMIT 1
            """
        )
        if cur.fetchone() is None:
            conn.close()
            return metrics

        metrics["db_repairs_needed"] = True
        if dry_run:
            conn.close()
            return metrics

        for folder, pid in PROJECT_MAP.items():
            cur.execute(
                """
                UPDATE conversation_summaries
                SET project_id = ?
                WHERE (project_id = '' OR project_id = 'default-cli-project' OR project_id IS NULL)
                  AND workspace_uris LIKE ?
                """,
                (pid, f"%{folder}%"),
            )

        cur.execute(
            """
            UPDATE conversation_summaries
            SET source = ''
            WHERE source = 'CORTEX_TRAJECTORY_SOURCE_CLI'
            """
        )

        cur.execute("SELECT conversation_id, preview FROM conversation_summaries WHERE title = '' OR title IS NULL")
        rows = cur.fetchall()
        for cid, prev in rows:
            pbtxt_path = wsl_root / "annotations" / f"{cid}.pbtxt"
            found_title = ""
            if pbtxt_path.exists():
                try:
                    content = pbtxt_path.read_text(errors="ignore")
                    if 'title:"' in content:
                        found_title = content.split('title:"')[1].split('"')[0].strip()
                    elif 'title: "' in content:
                        found_title = content.split('title: "')[1].split('"')[0].strip()
                except Exception:
                    pass

            if not found_title and prev:
                clean = prev.strip().replace("\n", " ").replace("\r", "")
                found_title = clean[:57] + "..." if len(clean) > 60 else clean

            if found_title:
                cur.execute("UPDATE conversation_summaries SET title = ? WHERE conversation_id = ?", (found_title, cid))

        conn.commit()
        conn.close()
    except Exception as e:
        print(f"Aviso reparo DB: {e}", file=sys.stderr)
    return metrics


def _files_differ(src: Path, dst: Path) -> bool:
    try:
        with open(src, "rb") as fsrc, open(dst, "rb") as fdst:
            while True:
                c1 = fsrc.read(_COPY_CHUNK_SIZE)
                c2 = fdst.read(_COPY_CHUNK_SIZE)
                if c1 != c2:
                    return True
                if not c1:
                    return False
    except Exception:
        return True


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(_COPY_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _is_sqlite_file(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(len(_SQLITE_MAGIC)) == _SQLITE_MAGIC
    except Exception:
        return False


def _sqlite_db_signature(db_path: Path) -> Dict[str, Any]:
    st = db_path.stat()
    wal_path = db_path.with_name(f"{db_path.name}-wal")
    wal_exists = wal_path.is_file()
    wal_size = 0
    wal_mtime_ns = 0
    wal_sha256 = ""
    if wal_exists:
        try:
            wst = wal_path.stat()
            wal_size = wst.st_size
            wal_mtime_ns = wst.st_mtime_ns
            if wal_size > 0:
                wal_sha256 = _sha256_file(wal_path)
        except Exception:
            wal_sha256 = "READ_ERROR"
    return {
        "db_size": st.st_size,
        "db_mtime_ns": st.st_mtime_ns,
        "wal_exists": wal_exists,
        "wal_size": wal_size,
        "wal_mtime_ns": wal_mtime_ns,
        "wal_sha256": wal_sha256,
    }


def _backup_sqlite_db(
    src_db: Path,
    dst_db: Path,
    dry_run: bool = False,
    *,
    timeout_sec: Optional[float] = None,
) -> bool:
    if dry_run:
        return True
    src_conn: Optional[sqlite3.Connection] = None
    dst_conn: Optional[sqlite3.Connection] = None
    existed_before = dst_db.exists()
    effective_timeout = (
        _SQLITE_BACKUP_TIMEOUT_SEC
        if timeout_sec is None
        else max(0.05, float(timeout_sec))
    )
    busy_step_timeout = min(effective_timeout, 0.25)
    sleep_step = min(0.05, busy_step_timeout)
    deadline = time.monotonic() + effective_timeout

    def _progress(status: int, remaining: int, total: int) -> None:
        if status != _SQLITE_DONE and time.monotonic() >= deadline:
            raise TimeoutError(
                f"SQLite backup deadline ({effective_timeout:.2f}s) exceeded "
                f"(status={status}, remaining={remaining}/{total})"
            )

    try:
        dst_db.parent.mkdir(parents=True, exist_ok=True)
        src_conn = sqlite3.connect(src_db, timeout=busy_step_timeout)
        dst_conn = sqlite3.connect(dst_db, timeout=busy_step_timeout)
        src_conn.backup(dst_conn, pages=100, sleep=sleep_step, progress=_progress)
        dst_conn.close()
        dst_conn = None
        src_conn.close()
        src_conn = None
        return True
    except Exception as e:
        print(f"Aviso backup SQLite {src_db.name} -> {dst_db.name}: {e}", file=sys.stderr)
        for conn in (dst_conn, src_conn):
            if conn is not None:
                try:
                    conn.rollback()
                except Exception:
                    pass
                try:
                    conn.close()
                except Exception:
                    pass
        dst_conn = None
        src_conn = None
        if not existed_before:
            for sidecar in ("", "-wal", "-shm"):
                candidate = dst_db.with_name(f"{dst_db.name}{sidecar}")
                try:
                    if candidate.exists():
                        candidate.unlink()
                except Exception:
                    pass
        return False
    finally:
        for conn in (dst_conn, src_conn):
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass


def _sync_single_file_if_changed(
    src: Path,
    dst: Path,
    dry_run: bool,
    *,
    file_cache: Optional[Dict[str, Any]] = None,
    cache_key: Optional[str] = None,
    force_content_check: bool = False,
) -> bool:
    if not src.is_file():
        return False
    try:
        src_st = src.stat()
        if not dst.exists():
            ok = safe_copy(src, dst, dry_run=dry_run)
            if ok and not dry_run and file_cache is not None and cache_key:
                dst_st = dst.stat()
                file_cache[cache_key] = {
                    "size": src_st.st_size,
                    "src_mtime_ns": src_st.st_mtime_ns,
                    "dst_mtime_ns": dst_st.st_mtime_ns,
                }
            return ok

        dst_st = dst.stat()
        if src_st.st_size != dst_st.st_size:
            ok = safe_copy(src, dst, dry_run=dry_run)
            if ok and not dry_run and file_cache is not None and cache_key:
                dst_st_after = dst.stat()
                file_cache[cache_key] = {
                    "size": src_st.st_size,
                    "src_mtime_ns": src_st.st_mtime_ns,
                    "dst_mtime_ns": dst_st_after.st_mtime_ns,
                }
            return ok

        if not force_content_check and file_cache is not None and cache_key and cache_key in file_cache:
            cached = file_cache[cache_key]
            if (
                isinstance(cached, dict)
                and cached.get("size") == src_st.st_size
                and cached.get("src_mtime_ns") == src_st.st_mtime_ns
                and abs(dst_st.st_mtime_ns - int(cached.get("dst_mtime_ns", -1))) <= _NTFS_MTIME_TOLERANCE_NS
            ):
                return False

        if _files_differ(src, dst):
            ok = safe_copy(src, dst, dry_run=dry_run)
            if ok and not dry_run and file_cache is not None and cache_key:
                dst_st_after = dst.stat()
                file_cache[cache_key] = {
                    "size": src_st.st_size,
                    "src_mtime_ns": src_st.st_mtime_ns,
                    "dst_mtime_ns": dst_st_after.st_mtime_ns,
                }
            return ok

        if not dry_run and file_cache is not None and cache_key:
            file_cache[cache_key] = {
                "size": src_st.st_size,
                "src_mtime_ns": src_st.st_mtime_ns,
                "dst_mtime_ns": dst_st.st_mtime_ns,
            }
        return False
    except Exception:
        return False


def _sync_sqlite_file_if_changed(
    src_db: Path,
    dst_db: Path,
    dry_run: bool,
    *,
    db_cache: Optional[Dict[str, Any]] = None,
    cache_key: Optional[str] = None,
    force_content_check: bool = False,
    stats: Optional[Dict[str, Any]] = None,
) -> bool:
    if not src_db.is_file():
        return False
    if not _is_sqlite_file(src_db):
        return _sync_single_file_if_changed(
            src_db,
            dst_db,
            dry_run,
            file_cache=db_cache,
            cache_key=cache_key,
            force_content_check=force_content_check,
        )
    try:
        sig = _sqlite_db_signature(src_db)
        cached = db_cache.get(cache_key) if isinstance(db_cache, dict) and cache_key else None
        needs_sync = (not dst_db.exists()) or (sig != cached)
        if not needs_sync and force_content_check:
            needs_sync = bool(sig["wal_exists"] or _files_differ(src_db, dst_db))
        if not needs_sync:
            return False

        ok = _backup_sqlite_db(src_db, dst_db, dry_run=dry_run)
        if not ok:
            if stats is not None:
                stats["db_backup_failed"] = True
            return False
        if not dry_run and db_cache is not None and cache_key:
            db_cache[cache_key] = sig
        return True
    except Exception:
        return False


def repair_and_sync(full: bool = False, dry_run: bool = False, conversation_id: str = "") -> Dict[str, Any]:
    t0 = time.perf_counter_ns()
    wsl_root = Path(os.environ.get("AGY_WSL_ANTIGRAVITY_DIR") or (Path.home() / ".gemini" / "antigravity")).expanduser()
    win_root_env = os.environ.get("AGY_WIN_ANTIGRAVITY_DIR", "").strip()
    win_root: Optional[Path] = Path(win_root_env).expanduser() if win_root_env else None
    if win_root is None and Path("/mnt/c/Users").is_dir():
        candidates = sorted(p for p in Path("/mnt/c/Users").glob("*/.gemini/antigravity") if p.is_dir())
        if len(candidates) == 1:
            win_root = candidates[0]

    stats: Dict[str, Any] = {
        "mode": "skipped",
        "db_copied": False,
        "db_backup_failed": False,
        "proto_copied": False,
        "files_copied": 0,
        "ninep_stats": 0,
        "dry_run": dry_run,
    }

    if not wsl_root.exists() or win_root is None or not win_root.exists():
        stats["elapsed_ms"] = round((time.perf_counter_ns() - t0) / 1e6, 2)
        return stats

    wsl_db = wsl_root / "conversation_summaries.db"
    win_db = win_root / "conversation_summaries.db"
    state_file = Path(os.environ["AGY_WIN_SYNC_STATE_FILE"]) if os.environ.get("AGY_WIN_SYNC_STATE_FILE") else (wsl_root / "cache" / "win_sync_state.json")

    now = time.time()
    db_interval_sec = int(os.environ.get("AGY_WIN_SYNC_DB_INTERVAL_SEC", "300"))
    full_interval_sec = int(os.environ.get("AGY_WIN_SYNC_FULL_INTERVAL_SEC", "3600"))
    state = _load_state(state_file)
    file_cache = state.setdefault("file_signatures", {})
    if not isinstance(file_cache, dict):
        file_cache = {}
        state["file_signatures"] = file_cache
    db_cache = state.setdefault("sqlite_signatures", {})
    if not isinstance(db_cache, dict):
        db_cache = {}
        state["sqlite_signatures"] = db_cache

    # 1. Reparar no banco do WSL somente se houver registros pendentes
    db_info = _repair_wsl_db_if_needed(wsl_root, wsl_db, dry_run=dry_run)
    stats.update(db_info)

    # 2. Backup do conversation_summaries.db considerando WAL + intervalo (sem fallback unsafe)
    if wsl_db.exists():
        db_sig = _sqlite_db_signature(wsl_db)
        prev_sig = state.get("last_db_signature")
        db_changed = (prev_sig != db_sig) or (not win_db.exists())
        db_due = (now - float(state.get("last_db_sync_ts", 0))) >= db_interval_sec
        if full:
            should_backup_db = db_changed or bool(db_sig["wal_exists"]) or _files_differ(wsl_db, win_db)
        else:
            should_backup_db = (not state.get("last_db_sync_ts")) or (db_changed and db_due)

        if should_backup_db:
            backup_ok = _backup_sqlite_db(wsl_db, win_db, dry_run=dry_run)
            if backup_ok:
                state["last_db_sync_ts"] = now
                state["last_db_signature"] = db_sig
                state["last_db_mtime_ns"] = db_sig["db_mtime_ns"]
                state["last_db_size"] = db_sig["db_size"]
                stats["db_copied"] = True
            else:
                stats["db_backup_failed"] = True

    # 3. Sincronizar agyhub_summaries_proto.pb via assinatura em cache ext4 + conteudo
    wsl_proto = wsl_root / "agyhub_summaries_proto.pb"
    win_proto = win_root / "agyhub_summaries_proto.pb"
    if wsl_proto.exists():
        p_st = wsl_proto.stat()
        proto_changed = (
            p_st.st_mtime_ns != state.get("last_proto_mtime_ns")
            or p_st.st_size != state.get("last_proto_size")
            or not win_proto.exists()
        )
        if proto_changed or full:
            if _sync_single_file_if_changed(
                wsl_proto,
                win_proto,
                dry_run=dry_run,
                file_cache=file_cache,
                cache_key="agyhub_summaries_proto.pb",
                force_content_check=full,
            ):
                state["last_proto_mtime_ns"] = p_st.st_mtime_ns
                state["last_proto_size"] = p_st.st_size
                stats["proto_copied"] = True
            elif not dry_run:
                state["last_proto_mtime_ns"] = p_st.st_mtime_ns
                state["last_proto_size"] = p_st.st_size

    # 4. Fast-path O(1) por conversationId vs Sweep completo (intervalo de 1h ou --full)
    conv_id = conversation_id.strip()
    valid_conv_id = bool(conv_id and _SAFE_CONV_ID_RE.fullmatch(conv_id))
    full_sweep_due = (now - float(state.get("last_full_sweep_ts", 0))) >= full_interval_sec

    if not full and valid_conv_id and not full_sweep_due:
        stats["mode"] = "fast_path_o1"
        ann_src = wsl_root / "annotations" / f"{conv_id}.pbtxt"
        if ann_src.is_file():
            stats["ninep_stats"] += 1
            if _sync_single_file_if_changed(
                ann_src,
                win_root / "annotations" / ann_src.name,
                dry_run,
                file_cache=file_cache,
                cache_key=f"annotations/{ann_src.name}",
                force_content_check=False,
            ):
                stats["files_copied"] += 1

        conv_src = wsl_root / "conversations" / f"{conv_id}.db"
        if conv_src.is_file():
            stats["ninep_stats"] += 1
            if _sync_sqlite_file_if_changed(
                conv_src,
                win_root / "conversations" / conv_src.name,
                dry_run,
                db_cache=db_cache,
                cache_key=f"conversations/{conv_src.name}",
                force_content_check=False,
                stats=stats,
            ):
                stats["files_copied"] += 1

        brain_src = wsl_root / "brain" / conv_id
        if brain_src.is_dir():
            for item in brain_src.iterdir():
                if item.is_file() and item.suffix.lower() in (".md", ".html"):
                    stats["ninep_stats"] += 1
                    if _sync_single_file_if_changed(
                        item,
                        win_root / "brain" / conv_id / item.name,
                        dry_run,
                        file_cache=file_cache,
                        cache_key=f"brain/{conv_id}/{item.name}",
                        force_content_check=False,
                    ):
                        stats["files_copied"] += 1
    else:
        stats["mode"] = "full_sweep"
        wsl_ann = wsl_root / "annotations"
        win_ann = win_root / "annotations"
        if not dry_run:
            win_ann.mkdir(parents=True, exist_ok=True)
        if wsl_ann.exists():
            for f in wsl_ann.glob("*.pbtxt"):
                stats["ninep_stats"] += 1
                if _sync_single_file_if_changed(
                    f,
                    win_ann / f.name,
                    dry_run,
                    file_cache=file_cache,
                    cache_key=f"annotations/{f.name}",
                    force_content_check=True,
                ):
                    stats["files_copied"] += 1

        wsl_conv = wsl_root / "conversations"
        win_conv = win_root / "conversations"
        if not dry_run:
            win_conv.mkdir(parents=True, exist_ok=True)
        if wsl_conv.exists():
            for f in wsl_conv.glob("*.db"):
                stats["ninep_stats"] += 1
                if _sync_sqlite_file_if_changed(
                    f,
                    win_conv / f.name,
                    dry_run,
                    db_cache=db_cache,
                    cache_key=f"conversations/{f.name}",
                    force_content_check=True,
                    stats=stats,
                ):
                    stats["files_copied"] += 1

        wsl_brain = wsl_root / "brain"
        win_brain = win_root / "brain"
        if not dry_run:
            win_brain.mkdir(parents=True, exist_ok=True)
        if wsl_brain.exists():
            for conv_dir in wsl_brain.iterdir():
                if conv_dir.is_dir():
                    dst_conv = win_brain / conv_dir.name
                    for item in conv_dir.iterdir():
                        if item.is_file() and item.suffix.lower() in (".md", ".html"):
                            stats["ninep_stats"] += 1
                            if _sync_single_file_if_changed(
                                item,
                                dst_conv / item.name,
                                dry_run,
                                file_cache=file_cache,
                                cache_key=f"brain/{conv_dir.name}/{item.name}",
                                force_content_check=True,
                            ):
                                stats["files_copied"] += 1
        state["last_full_sweep_ts"] = now

    _save_state(state_file, state, dry_run=dry_run)
    stats["elapsed_ms"] = round((time.perf_counter_ns() - t0) / 1e6, 2)
    return stats


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Sincronizador Antigravity WSL -> Windows (O(1) Stop Hook)")
    parser.add_argument("--full", action="store_true", help="Força sweep completo e backup imediato do DB")
    parser.add_argument("--dry-run", action="store_true", help="Simula e contabiliza sem gravar alterações")
    parser.add_argument("--stats-stderr", action="store_true", help="Emite métricas JSON em stderr")
    args = parser.parse_args(argv)

    payload = _read_hook_payload()
    conv_id = str(payload.get("conversationId") or payload.get("conversation_id") or "").strip()

    stats = repair_and_sync(full=args.full, dry_run=args.dry_run, conversation_id=conv_id)
    if args.stats_stderr:
        print(json.dumps(stats, ensure_ascii=False), file=sys.stderr)

    print(json.dumps({}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
