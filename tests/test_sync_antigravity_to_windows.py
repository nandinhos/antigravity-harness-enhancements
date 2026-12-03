from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any, Dict, Iterator
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "scripts" / "sync-antigravity-to-windows.py"


def _load_sync_module() -> Any:
    spec = importlib.util.spec_from_file_location("sync_antigravity_to_windows", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _create_summaries_db(db_path: Path, title: str = "Titulo Inicial", *, wal: bool = False) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    if wal:
        conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS conversation_summaries (
            conversation_id TEXT PRIMARY KEY,
            project_id TEXT,
            source TEXT,
            title TEXT,
            preview TEXT,
            workspace_uris TEXT
        )
        """
    )
    conn.execute(
        """
        INSERT OR REPLACE INTO conversation_summaries
            (conversation_id, project_id, source, title, preview, workspace_uris)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        ("conv-1", "proj-1", "", title, "preview", "file:///tmp/ws"),
    )
    conn.commit()
    if wal:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()


def _create_conv_db(db_path: Path, key: str, value: str, *, wal: bool = False) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    if wal:
        conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)")
    conn.execute("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)", (key, value))
    conn.commit()
    if wal:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()


def _query_one(db_path: Path, sql: str, params: tuple[Any, ...] = ()) -> Any:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return conn.execute(sql, params).fetchone()
    finally:
        conn.close()


def _integrity_check(db_path: Path) -> list[tuple[Any, ...]]:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return conn.execute("PRAGMA integrity_check").fetchall()
    finally:
        conn.close()


class _FailingBackupConn:
    """Proxy minimalista para simular falha em `sqlite3.Connection.backup()`."""

    def __init__(self, inner: sqlite3.Connection) -> None:
        self._inner = inner

    def backup(self, target: Any, *args: Any, **kwargs: Any) -> None:
        raise sqlite3.OperationalError("simulated backup failure")

    def __getattr__(self, item: str) -> Any:
        return getattr(self._inner, item)


@contextlib.contextmanager
def _sync_workspace(
    db_interval_sec: int = 300,
    full_interval_sec: int = 3600,
) -> Iterator[tuple[Any, Path, Path, Path]]:
    sync_mod = _load_sync_module()
    with tempfile.TemporaryDirectory() as tmp_raw:
        root = Path(tmp_raw).resolve()
        wsl_root = root / "wsl"
        win_root = root / "win"
        state_file = root / "cache" / "win_sync_state.json"
        wsl_root.mkdir(parents=True, exist_ok=True)
        win_root.mkdir(parents=True, exist_ok=True)

        env_patch = {
            "AGY_WSL_ANTIGRAVITY_DIR": str(wsl_root),
            "AGY_WIN_ANTIGRAVITY_DIR": str(win_root),
            "AGY_WIN_SYNC_STATE_FILE": str(state_file),
            "AGY_WIN_SYNC_DB_INTERVAL_SEC": str(db_interval_sec),
            "AGY_WIN_SYNC_FULL_INTERVAL_SEC": str(full_interval_sec),
        }
        with mock.patch.dict(os.environ, env_patch, clear=False):
            yield sync_mod, wsl_root, win_root, state_file


class TestSyncAntigravityToWindows(unittest.TestCase):
    def test_t01_same_size_different_content_syncs(self) -> None:
        with _sync_workspace() as (sync_mod, wsl_root, win_root, _):
            ann_src = wsl_root / "annotations" / "conv-1.pbtxt"
            ann_dst = win_root / "annotations" / "conv-1.pbtxt"
            ann_src.parent.mkdir(parents=True, exist_ok=True)
            ann_dst.parent.mkdir(parents=True, exist_ok=True)
            ann_src.write_bytes(b"ABC")
            ann_dst.write_bytes(b"XYZ")

            brain_src = wsl_root / "brain" / "conv-1" / "note.md"
            brain_dst = win_root / "brain" / "conv-1" / "note.md"
            brain_src.parent.mkdir(parents=True, exist_ok=True)
            brain_dst.parent.mkdir(parents=True, exist_ok=True)
            brain_src.write_bytes(b"11111")
            brain_dst.write_bytes(b"22222")

            conv_src = wsl_root / "conversations" / "conv-1.db"
            conv_dst = win_root / "conversations" / "conv-1.db"
            _create_conv_db(conv_src, "msg", "alpha")
            _create_conv_db(conv_dst, "msg", "omega")
            self.assertEqual(conv_src.stat().st_size, conv_dst.stat().st_size)

            stats = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-1")
            self.assertEqual(stats["files_copied"], 3)
            self.assertEqual(ann_dst.read_bytes(), b"ABC")
            self.assertEqual(brain_dst.read_bytes(), b"11111")
            self.assertEqual(_query_one(conv_dst, "SELECT v FROM kv WHERE k='msg'"), ("alpha",))

    def test_t02_identical_files_avoid_redundant_copy(self) -> None:
        with _sync_workspace() as (sync_mod, wsl_root, win_root, _):
            src = wsl_root / "annotations" / "same.pbtxt"
            dst = win_root / "annotations" / "same.pbtxt"
            src.parent.mkdir(parents=True, exist_ok=True)
            dst.parent.mkdir(parents=True, exist_ok=True)
            src.write_bytes(b"conteudo igual")
            dst.write_bytes(b"conteudo igual")
            os.utime(src, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
            os.utime(dst, ns=(1_700_000_123_000_000_000, 1_700_000_123_000_000_000))

            with mock.patch.object(sync_mod, "safe_copy", wraps=sync_mod.safe_copy) as spy_copy:
                copied = sync_mod._sync_single_file_if_changed(src, dst, dry_run=False)

            self.assertFalse(copied)
            spy_copy.assert_not_called()

    def test_t03_missing_destination_triggers_copy(self) -> None:
        with _sync_workspace() as (sync_mod, wsl_root, win_root, _):
            src = wsl_root / "annotations" / "new.pbtxt"
            dst = win_root / "annotations" / "new.pbtxt"
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_bytes(b"novo arquivo")

            copied = sync_mod._sync_single_file_if_changed(src, dst, dry_run=False)
            self.assertTrue(copied)
            self.assertEqual(dst.read_bytes(), b"novo arquivo")

    def test_t04_same_size_and_same_timestamp_reconciled_by_full_sweep(self) -> None:
        with _sync_workspace() as (sync_mod, wsl_root, win_root, _):
            src = wsl_root / "annotations" / "conv-4.pbtxt"
            dst = win_root / "annotations" / "conv-4.pbtxt"
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_bytes(b"AAAA")

            # Primeira sincronizacao popula estado em cache
            stats1 = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-4")
            self.assertEqual(stats1["files_copied"], 1)
            self.assertEqual(dst.read_bytes(), b"AAAA")

            # Divergencia silenciosa no destino com tamanho e timestamp identicos aos do cache/src
            src_ns = src.stat().st_mtime_ns
            src.write_bytes(b"BBBB")
            os.utime(src, ns=(src_ns, src_ns))
            os.utime(dst, ns=(src_ns, src_ns))

            stats2 = sync_mod.repair_and_sync(full=True, dry_run=False)
            self.assertEqual(stats2["mode"], "full_sweep")
            self.assertGreaterEqual(stats2["files_copied"], 1)
            self.assertEqual(dst.read_bytes(), b"BBBB")

    def test_t05_wal_only_commit_syncs_summaries_and_conversation_db(self) -> None:
        with _sync_workspace(db_interval_sec=0) as (sync_mod, wsl_root, win_root, _):
            wsl_db = wsl_root / "conversation_summaries.db"
            win_db = win_root / "conversation_summaries.db"
            conv_src = wsl_root / "conversations" / "conv-wal.db"
            conv_dst = win_root / "conversations" / "conv-wal.db"

            _create_summaries_db(wsl_db, title="Titulo Inicial", wal=True)
            _create_conv_db(conv_src, "turn", "passo-1", wal=True)

            stats1 = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-wal")
            self.assertTrue(stats1["db_copied"])
            self.assertEqual(_query_one(win_db, "SELECT title FROM conversation_summaries WHERE conversation_id='conv-1'"), ("Titulo Inicial",))
            self.assertEqual(_query_one(conv_dst, "SELECT v FROM kv WHERE k='turn'"), ("passo-1",))

            main_st_before = wsl_db.stat()
            conv_st_before = conv_src.stat()

            # Mantem conexoes abertas com autocheckpoint=0 apenas na fixture para commitar somente no -wal
            sum_conn = sqlite3.connect(wsl_db)
            conv_conn = sqlite3.connect(conv_src)
            try:
                sum_conn.execute("PRAGMA wal_autocheckpoint=0")
                sum_conn.execute(
                    "UPDATE conversation_summaries SET title = ? WHERE conversation_id = ?",
                    ("Titulo WAL Novo", "conv-1"),
                )
                sum_conn.commit()

                conv_conn.execute("PRAGMA wal_autocheckpoint=0")
                conv_conn.execute("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)", ("turn", "passo-2"))
                conv_conn.commit()

                main_st_after = wsl_db.stat()
                conv_st_after = conv_src.stat()
                self.assertEqual(main_st_before.st_size, main_st_after.st_size)
                self.assertEqual(main_st_before.st_mtime_ns, main_st_after.st_mtime_ns)
                self.assertEqual(conv_st_before.st_size, conv_st_after.st_size)
                self.assertEqual(conv_st_before.st_mtime_ns, conv_st_after.st_mtime_ns)
                self.assertGreater((wsl_root / "conversation_summaries.db-wal").stat().st_size, 0)
                self.assertGreater((wsl_root / "conversations" / "conv-wal.db-wal").stat().st_size, 0)

                stats2 = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-wal")
                self.assertTrue(stats2["db_copied"])
                self.assertGreaterEqual(stats2["files_copied"], 1)
                self.assertEqual(
                    _query_one(win_db, "SELECT title FROM conversation_summaries WHERE conversation_id='conv-1'"),
                    ("Titulo WAL Novo",),
                )
                self.assertEqual(_query_one(conv_dst, "SELECT v FROM kv WHERE k='turn'"), ("passo-2",))
            finally:
                sum_conn.close()
                conv_conn.close()

    def test_t06_wal_checkpoint_and_truncation_preserve_committed_changes(self) -> None:
        with _sync_workspace(db_interval_sec=0) as (sync_mod, wsl_root, win_root, _):
            wsl_db = wsl_root / "conversation_summaries.db"
            win_db = win_root / "conversation_summaries.db"
            _create_summaries_db(wsl_db, title="Antes Checkpoint", wal=True)
            sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-1")

            conn = sqlite3.connect(wsl_db)
            try:
                conn.execute("PRAGMA wal_autocheckpoint=0")
                conn.execute(
                    "UPDATE conversation_summaries SET title = ? WHERE conversation_id = ?",
                    ("Durante WAL", "conv-1"),
                )
                conn.commit()
                sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-1")
                self.assertEqual(
                    _query_one(win_db, "SELECT title FROM conversation_summaries WHERE conversation_id='conv-1'"),
                    ("Durante WAL",),
                )

                # Novo commit seguido de checkpoint + truncamento do WAL
                conn.execute(
                    "UPDATE conversation_summaries SET title = ? WHERE conversation_id = ?",
                    ("Pos Truncamento", "conv-1"),
                )
                conn.commit()
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                conn.close()

            stats = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-1")
            self.assertTrue(stats["db_copied"])
            self.assertEqual(
                _query_one(win_db, "SELECT title FROM conversation_summaries WHERE conversation_id='conv-1'"),
                ("Pos Truncamento",),
            )

    def test_t07_sqlite_backup_failure_preserves_last_valid_snapshot_and_state(self) -> None:
        with _sync_workspace(db_interval_sec=0) as (sync_mod, wsl_root, win_root, state_file):
            wsl_db = wsl_root / "conversation_summaries.db"
            win_db = win_root / "conversation_summaries.db"
            conv_src = wsl_root / "conversations" / "conv-fail.db"
            conv_dst = win_root / "conversations" / "conv-fail.db"

            _create_summaries_db(wsl_db, title="Snapshot Valido", wal=True)
            _create_conv_db(conv_src, "estado", "valido-1", wal=True)

            stats_ok = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-fail")
            self.assertTrue(stats_ok["db_copied"])
            self.assertFalse(stats_ok.get("db_backup_failed", False))
            state_before_fail = json.loads(state_file.read_text(encoding="utf-8"))

            # Atualiza no WAL e forca falha de sqlite3.Connection.backup
            sum_conn = sqlite3.connect(wsl_db)
            conv_conn = sqlite3.connect(conv_src)
            try:
                sum_conn.execute("PRAGMA wal_autocheckpoint=0")
                sum_conn.execute(
                    "UPDATE conversation_summaries SET title = ? WHERE conversation_id = ?",
                    ("Nao Sincronizado", "conv-1"),
                )
                sum_conn.commit()

                conv_conn.execute("PRAGMA wal_autocheckpoint=0")
                conv_conn.execute("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)", ("estado", "valido-2"))
                conv_conn.commit()

                real_connect = sqlite3.connect

                def failing_connect(target: Any, *args: Any, **kwargs: Any) -> Any:
                    conn_obj = real_connect(target, *args, **kwargs)
                    if Path(str(target)) in (wsl_db, conv_src):
                        return _FailingBackupConn(conn_obj)
                    return conn_obj

                with mock.patch.object(sync_mod.sqlite3, "connect", side_effect=failing_connect):
                    stats_fail = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-fail")

                self.assertFalse(stats_fail["db_copied"])
                self.assertTrue(stats_fail.get("db_backup_failed"))
                # Ultimo snapshot valido permanece intacto no destino (nao houve fallback para safe_copy)
                self.assertEqual(
                    _query_one(win_db, "SELECT title FROM conversation_summaries WHERE conversation_id='conv-1'"),
                    ("Snapshot Valido",),
                )
                self.assertEqual(_query_one(conv_dst, "SELECT v FROM kv WHERE k='estado'"), ("valido-1",))
                self.assertEqual(_integrity_check(win_db), [("ok",)])
                self.assertEqual(_integrity_check(conv_dst), [("ok",)])

                state_after_fail = json.loads(state_file.read_text(encoding="utf-8"))
                self.assertEqual(state_after_fail.get("last_db_signature"), state_before_fail.get("last_db_signature"))
                self.assertEqual(state_after_fail.get("last_db_sync_ts"), state_before_fail.get("last_db_sync_ts"))

                # Recuperacao na execucao seguinte sem falha
                stats_recover = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-fail")
                self.assertTrue(stats_recover["db_copied"])
                self.assertFalse(stats_recover.get("db_backup_failed"))
                self.assertEqual(
                    _query_one(win_db, "SELECT title FROM conversation_summaries WHERE conversation_id='conv-1'"),
                    ("Nao Sincronizado",),
                )
                self.assertEqual(_query_one(conv_dst, "SELECT v FROM kv WHERE k='estado'"), ("valido-2",))
            finally:
                sum_conn.close()
                conv_conn.close()

    def test_t08_idempotent_rerun_without_changes(self) -> None:
        with _sync_workspace(db_interval_sec=0) as (sync_mod, wsl_root, win_root, _):
            _create_summaries_db(wsl_root / "conversation_summaries.db", title="Estavel", wal=True)
            (wsl_root / "agyhub_summaries_proto.pb").write_bytes(b"proto-v1")
            ann = wsl_root / "annotations" / "conv-8.pbtxt"
            ann.parent.mkdir(parents=True, exist_ok=True)
            ann.write_bytes(b"anotacao-v1")
            _create_conv_db(wsl_root / "conversations" / "conv-8.db", "k", "v", wal=True)

            first = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-8")
            self.assertTrue(first["db_copied"])
            self.assertTrue(first["proto_copied"])
            self.assertEqual(first["files_copied"], 2)

            second = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-8")
            self.assertFalse(second["db_copied"])
            self.assertFalse(second["proto_copied"])
            self.assertEqual(second["files_copied"], 0)

    def test_t09_dry_run_persists_nothing(self) -> None:
        with _sync_workspace() as (sync_mod, wsl_root, win_root, state_file):
            _create_summaries_db(wsl_root / "conversation_summaries.db", title="", wal=False)
            (wsl_root / "agyhub_summaries_proto.pb").write_bytes(b"proto")
            ann = wsl_root / "annotations" / "conv-9.pbtxt"
            ann.parent.mkdir(parents=True, exist_ok=True)
            ann.write_bytes(b"dry-run-ann")

            stats = sync_mod.repair_and_sync(full=True, dry_run=True, conversation_id="conv-9")
            self.assertTrue(stats["dry_run"])
            self.assertTrue(stats["db_copied"])
            self.assertTrue(stats["proto_copied"])
            self.assertGreaterEqual(stats["files_copied"], 1)
            self.assertFalse((win_root / "conversation_summaries.db").exists())
            self.assertFalse((win_root / "agyhub_summaries_proto.pb").exists())
            self.assertFalse((win_root / "annotations" / "conv-9.pbtxt").exists())
            self.assertFalse(state_file.exists())

    def test_t10_fast_path_targets_single_conversation_without_global_sweep(self) -> None:
        with _sync_workspace(full_interval_sec=3600) as (sync_mod, wsl_root, win_root, state_file):
            state_file.parent.mkdir(parents=True, exist_ok=True)
            state_file.write_text(json.dumps({"last_full_sweep_ts": 9_999_999_999.0}), encoding="utf-8")

            ann_dir = wsl_root / "annotations"
            ann_dir.mkdir(parents=True, exist_ok=True)
            (ann_dir / "target-conv.pbtxt").write_bytes(b"target")
            (ann_dir / "other-conv.pbtxt").write_bytes(b"other")
            (wsl_root / "brain" / "other-conv").mkdir(parents=True, exist_ok=True)
            (wsl_root / "brain" / "other-conv" / "plan.md").write_text("# Other\n", encoding="utf-8")

            stats = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="target-conv")
            self.assertEqual(stats["mode"], "fast_path_o1")
            self.assertEqual(stats["ninep_stats"], 1)
            self.assertEqual(stats["files_copied"], 1)
            self.assertTrue((win_root / "annotations" / "target-conv.pbtxt").is_file())
            self.assertFalse((win_root / "annotations" / "other-conv.pbtxt").exists())
            self.assertFalse((win_root / "brain" / "other-conv" / "plan.md").exists())

    def test_t11_full_reconciles_all_directories_and_files(self) -> None:
        with _sync_workspace() as (sync_mod, wsl_root, win_root, _):
            _create_summaries_db(wsl_root / "conversation_summaries.db", title="Full DB", wal=True)
            (wsl_root / "agyhub_summaries_proto.pb").write_bytes(b"proto-full")
            (wsl_root / "annotations").mkdir(parents=True, exist_ok=True)
            (wsl_root / "annotations" / "c1.pbtxt").write_bytes(b"c1")
            (wsl_root / "annotations" / "c2.pbtxt").write_bytes(b"c2")
            _create_conv_db(wsl_root / "conversations" / "c1.db", "k", "v1", wal=True)
            (wsl_root / "brain" / "c1").mkdir(parents=True, exist_ok=True)
            (wsl_root / "brain" / "c1" / "notes.md").write_text("# C1\n", encoding="utf-8")

            stats = sync_mod.repair_and_sync(full=True, dry_run=False)
            self.assertEqual(stats["mode"], "full_sweep")
            self.assertTrue(stats["db_copied"])
            self.assertTrue(stats["proto_copied"])
            self.assertEqual(stats["files_copied"], 4)
            self.assertTrue((win_root / "annotations" / "c2.pbtxt").is_file())
            self.assertTrue((win_root / "brain" / "c1" / "notes.md").is_file())

    def test_t12_sync_interval_throttles_frequent_wal_updates(self) -> None:
        with _sync_workspace(db_interval_sec=3600) as (sync_mod, wsl_root, win_root, _):
            wsl_db = wsl_root / "conversation_summaries.db"
            win_db = win_root / "conversation_summaries.db"
            _create_summaries_db(wsl_db, title="Inicial", wal=True)

            first = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-1")
            self.assertTrue(first["db_copied"])

            conn = sqlite3.connect(wsl_db)
            try:
                conn.execute("PRAGMA wal_autocheckpoint=0")
                conn.execute("UPDATE conversation_summaries SET title = ? WHERE conversation_id = ?", ("Novo WAL", "conv-1"))
                conn.commit()

                throttled = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-1")
                self.assertFalse(throttled["db_copied"])
                self.assertEqual(
                    _query_one(win_db, "SELECT title FROM conversation_summaries WHERE conversation_id='conv-1'"),
                    ("Inicial",),
                )

                forced = sync_mod.repair_and_sync(full=True, dry_run=False)
                self.assertTrue(forced["db_copied"])
                self.assertEqual(
                    _query_one(win_db, "SELECT title FROM conversation_summaries WHERE conversation_id='conv-1'"),
                    ("Novo WAL",),
                )
            finally:
                conn.close()

    def test_t13_synced_databases_pass_sqlite_integrity_check(self) -> None:
        with _sync_workspace(db_interval_sec=0) as (sync_mod, wsl_root, win_root, _):
            wsl_db = wsl_root / "conversation_summaries.db"
            conv_db = wsl_root / "conversations" / "conv-13.db"
            _create_summaries_db(wsl_db, title="Integro", wal=True)
            _create_conv_db(conv_db, "integrity", "ok", wal=True)

            sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-13")
            self.assertEqual(_integrity_check(win_root / "conversation_summaries.db"), [("ok",)])
            self.assertEqual(_integrity_check(win_root / "conversations" / "conv-13.db"), [("ok",)])

    def test_t14_destination_active_wal_does_not_revert_or_shadow_backup(self) -> None:
        with _sync_workspace(db_interval_sec=0) as (sync_mod, wsl_root, win_root, _):
            wsl_db = wsl_root / "conversation_summaries.db"
            win_db = win_root / "conversation_summaries.db"
            conv_src = wsl_root / "conversations" / "conv-win-wal.db"
            conv_dst = win_root / "conversations" / "conv-win-wal.db"

            _create_summaries_db(wsl_db, title="Inicial WSL", wal=True)
            _create_conv_db(conv_src, "msg", "inicial-wsl", wal=True)
            first = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-win-wal")
            self.assertTrue(first["db_copied"])

            # Simula app Windows mantendo conexao aberta em WAL com commit pendente no -wal do destino
            win_sum_conn = sqlite3.connect(win_db)
            win_conv_conn = sqlite3.connect(conv_dst)
            try:
                win_sum_conn.execute("PRAGMA journal_mode=WAL")
                win_sum_conn.execute("PRAGMA wal_autocheckpoint=0")
                win_sum_conn.execute(
                    "UPDATE conversation_summaries SET title = ? WHERE conversation_id = ?",
                    ("Valor Antigo Windows", "conv-1"),
                )
                win_sum_conn.commit()

                win_conv_conn.execute("PRAGMA journal_mode=WAL")
                win_conv_conn.execute("PRAGMA wal_autocheckpoint=0")
                win_conv_conn.execute("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)", ("msg", "antigo-win"))
                win_conv_conn.commit()

                # Atualiza origem no WSL e sincroniza enquanto WAL no destino esta ativo
                wsl_sum_conn = sqlite3.connect(wsl_db)
                wsl_conv_conn = sqlite3.connect(conv_src)
                try:
                    wsl_sum_conn.execute(
                        "UPDATE conversation_summaries SET title = ? WHERE conversation_id = ?",
                        ("Valor Novo WSL", "conv-1"),
                    )
                    wsl_sum_conn.commit()
                    wsl_conv_conn.execute("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)", ("msg", "novo-wsl"))
                    wsl_conv_conn.commit()
                finally:
                    wsl_sum_conn.close()
                    wsl_conv_conn.close()

                stats = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-win-wal")
                self.assertTrue(stats["db_copied"])
                self.assertFalse(stats["db_backup_failed"])
                self.assertEqual(stats["files_copied"], 1)

                # Novo leitor no destino deve enxergar imediatamente os dados do WSL
                self.assertEqual(
                    _query_one(win_db, "SELECT title FROM conversation_summaries WHERE conversation_id='conv-1'"),
                    ("Valor Novo WSL",),
                )
                self.assertEqual(_query_one(conv_dst, "SELECT v FROM kv WHERE k='msg'"), ("novo-wsl",))
            finally:
                # Fecha as conexoes antigas no destino (dispara checkpoint no fechamento)
                win_sum_conn.close()
                win_conv_conn.close()

            # Apos fechamento/checkpoint da conexao antiga, novo valor deve permanecer intacto e integro
            self.assertEqual(
                _query_one(win_db, "SELECT title FROM conversation_summaries WHERE conversation_id='conv-1'"),
                ("Valor Novo WSL",),
            )
            self.assertEqual(_query_one(conv_dst, "SELECT v FROM kv WHERE k='msg'"), ("novo-wsl",))
            self.assertEqual(_integrity_check(win_db), [("ok",)])
            self.assertEqual(_integrity_check(conv_dst), [("ok",)])

    def test_t15_locked_destination_respects_backup_deadline_and_continues_sync(self) -> None:
        with _sync_workspace(db_interval_sec=0) as (sync_mod, wsl_root, win_root, state_file):
            wsl_db = wsl_root / "conversation_summaries.db"
            win_db = win_root / "conversation_summaries.db"
            note_src = wsl_root / "brain" / "conv-lock" / "note.md"
            note_src.parent.mkdir(parents=True, exist_ok=True)
            note_src.write_text("v1", encoding="utf-8")

            _create_summaries_db(wsl_db, title="Inicial", wal=True)
            first = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-lock")
            self.assertTrue(first["db_copied"])
            self.assertFalse(first["db_backup_failed"])

            # Atualiza DB e artefato no WSL
            wsl_conn = sqlite3.connect(wsl_db)
            try:
                wsl_conn.execute(
                    "UPDATE conversation_summaries SET title = ? WHERE conversation_id = ?",
                    ("Apos Lock", "conv-1"),
                )
                wsl_conn.commit()
            finally:
                wsl_conn.close()
            note_src.write_text("v2", encoding="utf-8")

            # Mantem transacao de escrita bloqueando o destino
            locker = sqlite3.connect(win_db)
            try:
                locker.execute("PRAGMA journal_mode=WAL")
                locker.execute("BEGIN IMMEDIATE")
                with mock.patch.object(sync_mod, "_SQLITE_BACKUP_TIMEOUT_SEC", 0.4):
                    t0 = time.monotonic()
                    stats = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-lock")
                    elapsed = time.monotonic() - t0
                self.assertLess(elapsed, 2.5)
                self.assertTrue(stats["db_backup_failed"])
                self.assertFalse(stats["db_copied"])
                # O restante dos artefatos e o estado devem continuar sendo processados
                self.assertEqual((win_root / "brain" / "conv-lock" / "note.md").read_text(encoding="utf-8"), "v2")
                self.assertTrue(state_file.is_file())
            finally:
                locker.rollback()
                locker.close()

            # Apos liberar o lock, o proximo sync conclui o backup normalmente
            recovered = sync_mod.repair_and_sync(full=False, dry_run=False, conversation_id="conv-lock")
            self.assertFalse(recovered["db_backup_failed"])
            self.assertTrue(recovered["db_copied"])
            self.assertEqual(
                _query_one(win_db, "SELECT title FROM conversation_summaries WHERE conversation_id='conv-1'"),
                ("Apos Lock",),
            )
            self.assertEqual(_integrity_check(win_db), [("ok",)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
