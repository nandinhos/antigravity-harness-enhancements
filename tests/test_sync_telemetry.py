from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_SRC = REPO_ROOT / "scripts" / "sync_telemetry.sh"
TELEMETRY_BRANCH = "dev-security-opt-01-p01"


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        check=check,
        capture_output=True,
        text=True,
    )


class SyncTelemetryScriptTests(unittest.TestCase):
    def _setup_repos(self) -> tuple[Path, Path, Path]:
        base = Path(tempfile.mkdtemp(prefix="test-sync-telemetry-")).resolve()
        self.addCleanup(lambda: shutil.rmtree(base, ignore_errors=True))

        remote_dir = base / "origin.git"
        seed_dir = base / "seed"
        clone_dir = base / "clone"

        subprocess.run(["git", "init", "--bare", str(remote_dir)], check=True, capture_output=True, text=True)
        subprocess.run(["git", "clone", str(remote_dir), str(seed_dir)], check=True, capture_output=True, text=True)
        _git(seed_dir, "config", "user.name", "Test User")
        _git(seed_dir, "config", "user.email", "test@example.com")
        _git(seed_dir, "config", "core.hooksPath", "/dev/null")

        _git(seed_dir, "checkout", "-b", "main")
        (seed_dir / "README.md").write_text("# Test\n", encoding="utf-8")
        (seed_dir / "scripts").mkdir(parents=True, exist_ok=True)
        (seed_dir / "telemetry" / "runs").mkdir(parents=True, exist_ok=True)
        (seed_dir / "telemetry" / "runs" / ".gitkeep").write_text("", encoding="utf-8")
        shutil.copy2(SCRIPT_SRC, seed_dir / "scripts" / "sync_telemetry.sh")
        (seed_dir / "scripts" / "sync_telemetry.sh").chmod(
            (seed_dir / "scripts" / "sync_telemetry.sh").stat().st_mode | stat.S_IXUSR
        )
        _git(seed_dir, "add", ".")
        _git(seed_dir, "commit", "-m", "chore (init): base commit")
        _git(seed_dir, "push", "-u", "origin", "main")

        _git(seed_dir, "checkout", "-b", TELEMETRY_BRANCH)
        _git(seed_dir, "push", "-u", "origin", TELEMETRY_BRANCH)

        subprocess.run(["git", "clone", str(remote_dir), str(clone_dir)], check=True, capture_output=True, text=True)
        _git(clone_dir, "config", "user.name", "Test User")
        _git(clone_dir, "config", "user.email", "test@example.com")
        _git(clone_dir, "config", "core.hooksPath", "/dev/null")
        _git(clone_dir, "checkout", "-b", TELEMETRY_BRANCH, f"origin/{TELEMETRY_BRANCH}")
        _git(clone_dir, "checkout", "main")

        return remote_dir, seed_dir, clone_dir

    def test_refuses_to_run_on_non_telemetry_branch(self) -> None:
        remote_dir, _, clone_dir = self._setup_repos()
        main_head_before = _git(clone_dir, "rev-parse", "HEAD").stdout.strip()
        remote_tel_before = _git(remote_dir, "rev-parse", f"refs/heads/{TELEMETRY_BRANCH}").stdout.strip()

        sample = clone_dir / "telemetry" / "runs" / "sample.jsonl"
        sample.write_text('{"event":"test"}\n', encoding="utf-8")

        proc = subprocess.run(
            ["bash", str(clone_dir / "scripts" / "sync_telemetry.sh")],
            capture_output=True,
            text=True,
        )

        self.assertNotEqual(proc.returncode, 0)
        self.assertIn(TELEMETRY_BRANCH, proc.stderr)
        self.assertIn("main", proc.stderr)
        self.assertEqual(_git(clone_dir, "rev-parse", "HEAD").stdout.strip(), main_head_before)
        self.assertEqual(
            _git(remote_dir, "rev-parse", f"refs/heads/{TELEMETRY_BRANCH}").stdout.strip(),
            remote_tel_before,
        )
        self.assertIn("?? telemetry/runs/sample.jsonl", _git(clone_dir, "status", "--short").stdout)

    def test_refuses_to_run_on_detached_head(self) -> None:
        _, _, clone_dir = self._setup_repos()
        _git(clone_dir, "checkout", "--detach", "HEAD")
        head_before = _git(clone_dir, "rev-parse", "HEAD").stdout.strip()

        (clone_dir / "telemetry" / "runs" / "detached.jsonl").write_text('{"event":"detached"}\n', encoding="utf-8")

        proc = subprocess.run(
            ["bash", str(clone_dir / "scripts" / "sync_telemetry.sh")],
            capture_output=True,
            text=True,
        )

        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("DETACHED_HEAD", proc.stderr)
        self.assertEqual(_git(clone_dir, "rev-parse", "HEAD").stdout.strip(), head_before)

    def test_syncs_and_rebases_on_telemetry_branch(self) -> None:
        remote_dir, seed_dir, clone_dir = self._setup_repos()

        # Outro terminal publica commit remoto na branch de telemetria
        _git(seed_dir, "checkout", TELEMETRY_BRANCH)
        (seed_dir / "telemetry" / "runs" / "remote.jsonl").write_text('{"terminal":"remote"}\n', encoding="utf-8")
        _git(seed_dir, "add", "telemetry/runs/remote.jsonl")
        _git(seed_dir, "commit", "-m", "chore (telemetry): log remoto")
        _git(seed_dir, "push", "origin", TELEMETRY_BRANCH)

        # Terminal local na branch correta sincroniza alteracao nova
        _git(clone_dir, "checkout", TELEMETRY_BRANCH)
        (clone_dir / "telemetry" / "runs" / "local.jsonl").write_text('{"terminal":"local"}\n', encoding="utf-8")

        proc = subprocess.run(
            ["bash", str(clone_dir / "scripts" / "sync_telemetry.sh")],
            capture_output=True,
            text=True,
            env={**os.environ, "CEH_TELEMETRY_DIR": str(clone_dir / "telemetry" / "runs")},
        )

        self.assertEqual(proc.returncode, 0, msg=f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")
        remote_files = _git(remote_dir, "ls-tree", "-r", "--name-only", f"refs/heads/{TELEMETRY_BRANCH}").stdout
        self.assertIn("telemetry/runs/remote.jsonl", remote_files)
        self.assertIn("telemetry/runs/local.jsonl", remote_files)

    def test_collects_logs_from_external_ceh_telemetry_dir(self) -> None:
        remote_dir, _, clone_dir = self._setup_repos()
        ext_dir = clone_dir.parent / "external-telemetry"
        ext_dir.mkdir(parents=True, exist_ok=True)
        (ext_dir / "2026-12-15-estacao.jsonl").write_text('{"terminal":"ext"}\n', encoding="utf-8")

        _git(clone_dir, "checkout", TELEMETRY_BRANCH)
        proc = subprocess.run(
            ["bash", str(clone_dir / "scripts" / "sync_telemetry.sh")],
            capture_output=True,
            text=True,
            env={**os.environ, "CEH_TELEMETRY_DIR": str(ext_dir)},
        )

        self.assertEqual(proc.returncode, 0, msg=f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")
        remote_files = _git(remote_dir, "ls-tree", "-r", "--name-only", f"refs/heads/{TELEMETRY_BRANCH}").stdout
        self.assertIn("telemetry/runs/2026-12-15-estacao.jsonl", remote_files)

    def test_merges_external_telemetry_dir_without_loss_or_duplicates(self) -> None:
        remote_dir, _, clone_dir = self._setup_repos()
        _git(clone_dir, "checkout", TELEMETRY_BRANCH)

        existing_file = clone_dir / "telemetry" / "runs" / "2026-12-18-test.jsonl"
        existing_file.write_text('{"ts":"2026-12-18T01:00:00Z","n":1}\n{"ts":"2026-12-18T02:00:00Z","n":2}\n', encoding="utf-8")
        _git(clone_dir, "add", "telemetry/runs/2026-12-18-test.jsonl")
        _git(clone_dir, "commit", "-m", "chore (telemetry): historico inicial")
        _git(clone_dir, "push", "origin", TELEMETRY_BRANCH)

        ext_dir = clone_dir.parent / "ext-telemetry"
        ext_dir.mkdir(parents=True, exist_ok=True)
        (ext_dir / "2026-12-18-test.jsonl").write_text(
            '{"ts":"2026-12-18T02:00:00Z","n":2}\n{"ts":"2026-12-18T08:00:00Z","n":3}\n',
            encoding="utf-8",
        )
        (ext_dir / "2026-12-21-test.jsonl").write_text('{"ts":"2026-12-21T10:00:00Z","n":1}\n', encoding="utf-8")
        (ext_dir / "ignored.jsonl").symlink_to(ext_dir / "2026-12-21-test.jsonl")

        env = {**os.environ, "CEH_TELEMETRY_DIR": str(ext_dir)}
        proc = subprocess.run(
            ["bash", str(clone_dir / "scripts" / "sync_telemetry.sh")],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(proc.returncode, 0, msg=f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")

        merged_lines = (clone_dir / "telemetry" / "runs" / "2026-12-18-test.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(
            merged_lines,
            [
                '{"ts":"2026-12-18T01:00:00Z","n":1}',
                '{"ts":"2026-12-18T02:00:00Z","n":2}',
                '{"ts":"2026-12-18T08:00:00Z","n":3}',
            ],
        )
        remote_files = _git(remote_dir, "ls-tree", "-r", "--name-only", f"refs/heads/{TELEMETRY_BRANCH}").stdout
        self.assertIn("telemetry/runs/2026-12-21-test.jsonl", remote_files)
        self.assertNotIn("telemetry/runs/ignored.jsonl", remote_files)

        head_before = _git(clone_dir, "rev-parse", "HEAD").stdout.strip()
        proc2 = subprocess.run(
            ["bash", str(clone_dir / "scripts" / "sync_telemetry.sh")],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(proc2.returncode, 0, msg=f"stdout:\n{proc2.stdout}\nstderr:\n{proc2.stderr}")
        self.assertEqual(_git(clone_dir, "rev-parse", "HEAD").stdout.strip(), head_before)
        self.assertIn("Nenhum log novo para commitar.", proc2.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
