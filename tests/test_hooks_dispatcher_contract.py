from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, Iterator, Optional
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
DISPATCHER_PATH = REPO_ROOT / "hooks" / "hooks_dispatcher.py"
RULES_PATH = REPO_ROOT / "rules" / "guardrails-safety.md"

_ISOLATED_MODULES = (
    "hooks_dispatcher",
    "ceh_core",
    "ceh_core.api",
    "ceh_core.engine",
    "hook_context",
    "scoped_execution_guard",
    "context_mode_advisory_router",
)


@contextlib.contextmanager
def load_isolated_dispatcher(
    ceh_plugin_dir: Optional[Path] = None,
    fake_home: Optional[Path] = None,
) -> Iterator[Any]:
    """Carrega hooks_dispatcher em ambiente isolado sem depender de ~/.gemini/config."""
    saved_sys_path = sys.path[:]
    saved_modules = {name: sys.modules.get(name) for name in _ISOLATED_MODULES}

    for name in _ISOLATED_MODULES:
        sys.modules.pop(name, None)

    # Remove quaisquer caminhos reais do usuario (~/.gemini ou repos CEH) durante o teste
    sys.path[:] = [
        p for p in sys.path
        if ".gemini" not in p and "clearer-engineering" not in p
    ]

    with tempfile.TemporaryDirectory() as tmp_home_dir:
        resolved_home = fake_home if fake_home is not None else Path(tmp_home_dir)
        env_updates: Dict[str, str] = {}
        env_remove = []
        if ceh_plugin_dir is not None:
            env_updates["CEH_PLUGIN_DIR"] = str(ceh_plugin_dir)
        else:
            env_remove.append("CEH_PLUGIN_DIR")

        saved_env = {k: os.environ.get(k) for k in set(env_updates) | set(env_remove)}
        for k in env_remove:
            os.environ.pop(k, None)
        for k, v in env_updates.items():
            os.environ[k] = v

        try:
            with mock.patch.object(Path, "home", return_value=resolved_home):
                spec = importlib.util.spec_from_file_location("hooks_dispatcher", DISPATCHER_PATH)
                assert spec is not None and spec.loader is not None
                mod = importlib.util.module_from_spec(spec)
                sys.modules["hooks_dispatcher"] = mod
                spec.loader.exec_module(mod)
                yield mod
        finally:
            for k, old_val in saved_env.items():
                if old_val is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = old_val
            sys.path[:] = saved_sys_path
            for name in _ISOLATED_MODULES:
                sys.modules.pop(name, None)
                if saved_modules[name] is not None:
                    sys.modules[name] = saved_modules[name]


def _create_allow_plugin(base_dir: Path) -> Path:
    plugin_dir = base_dir / "allow-plugin"
    pkg_dir = plugin_dir / "scripts" / "ceh_core"
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
    (pkg_dir / "api.py").write_text(
        'API_VERSION = "1.0"\ndef evaluate_hook_payload(raw_payload):\n    return {"decision": "allow"}, 0\n',
        encoding="utf-8",
    )
    return plugin_dir


class TestHooksDispatcherContract(unittest.TestCase):
    def test_resolve_ceh_scripts_with_scripts_subdir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plugin_dir = Path(tmp) / "ceh-plugin"
            scripts_dir = plugin_dir / "scripts"
            scripts_dir.mkdir(parents=True)

            with load_isolated_dispatcher(ceh_plugin_dir=plugin_dir) as hd:
                resolved = hd._resolve_ceh_scripts()
                self.assertEqual(resolved, scripts_dir)
                self.assertEqual(hd.CEH_SCRIPTS, scripts_dir)

    def test_resolve_ceh_scripts_without_scripts_subdir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plugin_dir = Path(tmp) / "ceh-plugin-flat"
            plugin_dir.mkdir(parents=True)

            with load_isolated_dispatcher(ceh_plugin_dir=plugin_dir) as hd:
                resolved = hd._resolve_ceh_scripts()
                self.assertEqual(resolved, plugin_dir)
                self.assertEqual(hd.CEH_SCRIPTS, plugin_dir)

    def test_resolve_ceh_scripts_fallback_without_projects_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            fake_home.mkdir()

            with load_isolated_dispatcher(ceh_plugin_dir=None, fake_home=fake_home) as hd:
                resolved = hd._resolve_ceh_scripts()
                expected = fake_home / ".gemini" / "config" / "plugins" / "clearer-engineering" / "scripts"
                self.assertEqual(resolved, expected)
                self.assertNotIn("projects", resolved.parts)

                # CEH_PLUGIN_DIR apontando para caminho inexistente tambem cai no fallback padrao
                with mock.patch.dict(os.environ, {"CEH_PLUGIN_DIR": str(Path(tmp) / "missing")}):
                    self.assertEqual(hd._resolve_ceh_scripts(), expected)

    def test_safety_gate_uses_ceh_core_api_v1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plugin_dir = Path(tmp) / "ceh-api-plugin"
            pkg_dir = plugin_dir / "scripts" / "ceh_core"
            pkg_dir.mkdir(parents=True)
            (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
            (pkg_dir / "api.py").write_text(
                "\n".join(
                    [
                        "import json",
                        'API_VERSION = "1.0"',
                        "CALLS = []",
                        "def evaluate_hook_payload(raw_payload):",
                        "    payload = json.loads(raw_payload)",
                        "    CALLS.append(payload)",
                        "    tc = payload.get('toolCall', {})",
                        "    cmd = tc.get('args', {}).get('CommandLine', '')",
                        "    if 'force-deny' in cmd:",
                        "        return {'decision': 'deny', 'reason': '[CEH-API] blocked'}, 0",
                        "    if 'force-ask' in cmd:",
                        "        return {'decision': 'ask', 'reason': '[CEH-API] confirm'}, 0",
                        "    return {'decision': 'allow'}, 0",
                    ]
                ),
                encoding="utf-8",
            )

            with load_isolated_dispatcher(ceh_plugin_dir=plugin_dir) as hd:
                self.assertTrue(hd._ensure_safety_gate())
                self.assertEqual(hd._CEH_API_VERSION, "1.0")
                self.assertIsNotNone(hd.evaluate_hook_payload)
                self.assertIsNone(hd.handle_hook_lifecycle)

                deny_payload = json.dumps(
                    {
                        "cwd": "/tmp/ws",
                        "workspacePaths": ["/tmp/ws"],
                        "toolCall": {"name": "run_command", "args": {"CommandLine": "echo force-deny"}},
                    }
                )
                resp, code = hd.evaluate_all(deny_payload)
                self.assertEqual(code, 0)
                self.assertEqual(resp, {"decision": "deny", "reason": "[CEH-API] blocked"})

                write_payload = json.dumps(
                    {
                        "cwd": "/tmp/ws",
                        "workspacePaths": ["/tmp/ws"],
                        "toolCall": {"name": "write_file", "args": {"Path": "/tmp/ws/app.py"}},
                    }
                )
                resp_w, code_w = hd.evaluate_all(write_payload)
                self.assertEqual(code_w, 0)
                self.assertIsNone(resp_w)

                api_mod = sys.modules["ceh_core.api"]
                self.assertEqual(len(api_mod.CALLS), 2)
                adapted_write = api_mod.CALLS[1]
                self.assertEqual(adapted_write["hook_event_name"], "PreToolUse")
                self.assertEqual(adapted_write["cwd"], "/tmp/ws")
                self.assertEqual(adapted_write["toolCall"]["name"], "write_to_file")
                self.assertEqual(adapted_write["toolCall"]["args"]["TargetFile"], "/tmp/ws/app.py")

    def test_safety_gate_falls_back_to_legacy_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plugin_dir = Path(tmp) / "ceh-legacy-plugin"
            scripts_dir = plugin_dir / "scripts"
            pkg_dir = scripts_dir / "ceh_core"
            pkg_dir.mkdir(parents=True)
            (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
            (pkg_dir / "engine.py").write_text(
                "\n".join(
                    [
                        "def evaluate(payload):",
                        "    return {'decision': 'allow'}",
                    ]
                ),
                encoding="utf-8",
            )
            (scripts_dir / "hook_context.py").write_text(
                "\n".join(
                    [
                        "import json",
                        "CALLS = []",
                        "def handle_hook_lifecycle(raw_payload, eval_fn):",
                        "    payload = json.loads(raw_payload)",
                        "    CALLS.append((payload, callable(eval_fn)))",
                        "    cmd = payload.get('toolCall', {}).get('args', {}).get('CommandLine', '')",
                        "    if 'legacy-deny' in cmd:",
                        "        return {'decision': 'deny', 'reason': '[LEGACY] blocked'}, 0",
                        "    return eval_fn(payload), 0",
                    ]
                ),
                encoding="utf-8",
            )

            with load_isolated_dispatcher(ceh_plugin_dir=plugin_dir) as hd:
                self.assertTrue(hd._ensure_safety_gate())
                self.assertIsNone(hd.evaluate_hook_payload)
                self.assertIsNone(hd._CEH_API_VERSION)
                self.assertIsNotNone(hd.handle_hook_lifecycle)
                self.assertIsNotNone(hd.evaluate_ceh)

                payload = json.dumps(
                    {
                        "toolCall": {
                            "name": "run_command",
                            "args": {"CommandLine": "echo legacy-deny"},
                        }
                    }
                )
                resp, code = hd.evaluate_all(payload)
                self.assertEqual(code, 0)
                self.assertEqual(resp, {"decision": "deny", "reason": "[LEGACY] blocked"})

                hc_mod = sys.modules["hook_context"]
                self.assertEqual(len(hc_mod.CALLS), 1)
                self.assertTrue(hc_mod.CALLS[0][1])

    def test_elo3_context_mode_adapter_gemini(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            allow_plugin = _create_allow_plugin(Path(tmp))

            with load_isolated_dispatcher(ceh_plugin_dir=allow_plugin) as hd:
                payload = json.dumps(
                    {
                        "cwd": "/tmp/fake-workspace",
                        "toolCall": {
                            "name": "run_command",
                            "args": {"CommandLine": "npm run build"},
                        },
                    }
                )

                completed = mock.Mock(
                    stdout=json.dumps({"decision": "deny", "reason": "Use ctx_execute for npm build"}),
                    returncode=0,
                )
                with mock.patch("subprocess.run", return_value=completed) as mock_run:
                    resp, code = hd.evaluate_all(payload)

                self.assertEqual(code, 0)
                self.assertEqual(
                    resp,
                    {"decision": "deny", "reason": "[CONTEXT-MODE] Use ctx_execute for npm build"},
                )
                mock_run.assert_called_once()
                call_args, call_kwargs = mock_run.call_args
                self.assertEqual(call_args[0], ["context-mode", "hook", "--agent", "gemini"])
                self.assertTrue(call_kwargs["capture_output"])
                self.assertTrue(call_kwargs["text"])
                self.assertEqual(call_kwargs["timeout"], 0.50)

                sent_payload = json.loads(call_kwargs["input"])
                self.assertEqual(
                    sent_payload,
                    {
                        "hook_event_name": "BeforeTool",
                        "cwd": "/tmp/fake-workspace",
                        "tool_name": "run_shell_command",
                        "tool_input": {"command": "npm run build"},
                    },
                )

                # Fail-open quando context-mode nao esta disponivel
                with mock.patch("subprocess.run", side_effect=FileNotFoundError("context-mode")):
                    resp_err, code_err = hd.evaluate_all(payload)
                self.assertEqual((resp_err, code_err), (None, 0))

    def test_no_forbidden_legacy_strings_and_rules_budget(self) -> None:
        dispatcher_src = DISPATCHER_PATH.read_text(encoding="utf-8")
        self.assertNotIn("antigravity-clearer-engineering-harness", dispatcher_src)
        self.assertNotIn("DEV_CEH_SCRIPTS", dispatcher_src)
        self.assertIsNone(re.search(r"context-mode.*antigravity-cli", dispatcher_src))

        rules_bytes = RULES_PATH.read_bytes()
        self.assertGreater(len(rules_bytes), 0)
        self.assertLessEqual(len(rules_bytes), 1000)

    def test_js_spawn_array_args_respect_quoted_delimiters(self) -> None:
        with load_isolated_dispatcher() as hd:
            def _eval_js(code_str: str):
                payload = json.dumps({
                    "hook_event_name": "PreToolUse",
                    "cwd": "/tmp/fake-workspace",
                    "workspacePaths": ["/tmp/fake-workspace"],
                    "toolCall": {
                        "name": "ctx_execute",
                        "args": {"language": "javascript", "code": code_str},
                    },
                })
                return hd.evaluate_all(payload)

            for safe_js in (
                'require("child_process").spawnSync("printf", ["%s", "a,b"])',
                'require("child_process").spawnSync("grep", ["[a-z]", "file.txt"])',
                'require("child_process").spawnSync("printf", ["\\"a,b]\\"", "ok"])',
            ):
                resp, code = _eval_js(safe_js)
                self.assertEqual((resp, code), (None, 0), f"Falhou para JS seguro: {safe_js}")

            resp_deny, code_deny = _eval_js('require("child_process").spawnSync("rm", ["-rf", "/"])')
            self.assertEqual(code_deny, 0)
            self.assertIsNotNone(resp_deny)
            self.assertEqual(resp_deny.get("decision"), "deny")

            resp_uninsp, code_uninsp = _eval_js('require("child_process").spawnSync("rm", ["-rf", target])')
            self.assertEqual(code_uninsp, 0)
            self.assertIsNotNone(resp_uninsp)
            self.assertEqual(resp_uninsp.get("decision"), "deny")
            self.assertIn("UNINSPECTABLE", resp_uninsp.get("reason", ""))

    def test_telemetry_stage_classification_and_jsonl_field(self) -> None:
        import subprocess as real_subprocess

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            fake_home = tmp_root / "home"
            fake_home.mkdir()
            plugin_dir = tmp_root / "ceh-plugin"
            pkg_dir = plugin_dir / "scripts" / "ceh_core"
            pkg_dir.mkdir(parents=True)
            (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
            (pkg_dir / "api.py").write_text(
                "\n".join(
                    [
                        "import json",
                        'API_VERSION = "1.0"',
                        "def evaluate_hook_payload(raw_payload):",
                        "    cmd = json.loads(raw_payload).get('toolCall', {}).get('args', {}).get('CommandLine', '')",
                        "    if 'trigger-elo1' in cmd:",
                        "        return {'decision': 'deny', 'reason': '[CEH-API] blocked'}, 0",
                        "    return {'decision': 'allow'}, 0",
                    ]
                ),
                encoding="utf-8",
            )
            sail_ws = tmp_root / "sail-ws"
            sail_ws.mkdir()
            (sail_ws / "docker-compose.yml").write_text("services:\n  app:\n    image: php:8.4\n", encoding="utf-8")

            with load_isolated_dispatcher(ceh_plugin_dir=plugin_dir, fake_home=fake_home) as hd:
                def _cmd_payload(cmd: str, cwd: str = "/tmp/ws") -> str:
                    return json.dumps({
                        "hook_event_name": "PreToolUse",
                        "cwd": cwd,
                        "workspacePaths": [cwd],
                        "toolCall": {"name": "run_command", "args": {"CommandLine": cmd}},
                    })

                _, _, s_elo0 = hd._evaluate_all_with_stage(_cmd_payload("rm -rf /"))
                _, _, s_elo1 = hd._evaluate_all_with_stage(_cmd_payload("echo trigger-elo1"))
                _, _, s_elo1_5 = hd._evaluate_all_with_stage(_cmd_payload("php artisan migrate:status", cwd=str(sail_ws)))
                _, _, s_elo3_1 = hd._evaluate_all_with_stage(_cmd_payload("gh pr view 1 --repo owner/repo"))
                with mock.patch("shutil.which", return_value="/usr/local/bin/rtk"):
                    _, _, s_elo3_2 = hd._evaluate_all_with_stage(_cmd_payload("git diff HEAD~1"))
                with mock.patch("subprocess.run", return_value=mock.Mock(stdout="", returncode=0)):
                    _, _, s_elo3_3 = hd._evaluate_all_with_stage(_cmd_payload("npm run build"))
                with mock.patch("subprocess.run", side_effect=real_subprocess.TimeoutExpired("context-mode", 0.5)):
                    _, _, s_timeout = hd._evaluate_all_with_stage(_cmd_payload("npm run build"))
                _, _, s_pass = hd._evaluate_all_with_stage(json.dumps({
                    "hook_event_name": "PreToolUse",
                    "cwd": "/tmp/ws",
                    "workspacePaths": ["/tmp/ws"],
                    "toolCall": {"name": "read_file", "args": {"Path": "/tmp/ws/README.md"}},
                }))

                self.assertEqual(
                    {s_elo0, s_elo1, s_elo1_5, s_elo3_1, s_elo3_2, s_elo3_3, s_timeout, s_pass},
                    hd.TELEMETRY_STAGES,
                )

                # Verifica persistencia segura de stage no JSONL (sem expor comandos brutos) e sanitizacao
                with mock.patch.dict(os.environ, {"ANTIGRAVITY_TERMINAL": "test-stage"}):
                    hd._record_telemetry(_cmd_payload("gh pr view 1"), None, 0, 12.34, stage="elo3_1")
                    hd._record_telemetry(_cmd_payload("gh pr view 1"), None, 0, 5.0, stage="invalid_stage")

                runs_dir = fake_home / ".gemini" / "config" / "telemetry" / "runs"
                files = list(runs_dir.glob("*-test-stage.jsonl"))
                self.assertEqual(len(files), 1)
                lines = [json.loads(line) for line in files[0].read_text(encoding="utf-8").splitlines() if line.strip()]
                self.assertEqual(len(lines), 2)
                self.assertEqual(lines[0]["stage"], "elo3_1")
                self.assertIsNone(lines[1]["stage"])
                self.assertNotIn("gh pr view", files[0].read_text(encoding="utf-8"))

    def test_hook_opt_04_allowlist_and_safety_boundaries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            allow_plugin = _create_allow_plugin(Path(tmp))

            with load_isolated_dispatcher(ceh_plugin_dir=allow_plugin) as hd:
                def _cmd_payload(cmd: str) -> str:
                    return json.dumps({
                        "hook_event_name": "PreToolUse",
                        "cwd": "/tmp/ws",
                        "workspacePaths": ["/tmp/ws"],
                        "toolCall": {"name": "run_command", "args": {"CommandLine": cmd}},
                    })

                allow_cmds = (
                    "gh pr view 1 --repo owner/repo",
                    "gh pr view 1 --comments | head -n 50",
                    "gh run view 123",
                    "gh run view 123 --log | tail -n 50",
                    "gh api repos/owner/repo/pulls/1 --jq '.state'",
                    'git -C "/tmp/repo com espaco" for-each-ref',
                    "git ls-tree -r --name-only dev",
                    "uv run --extra dev pytest tests/ -v",
                    "python3 -m unittest discover -s tests -v",
                    "bash -n scripts/sync_telemetry.sh",
                    "rg -l telemetry scripts/",
                    "rg -m 5 telemetry scripts/",
                    "grep -c telemetry scripts/sync_telemetry.sh",
                    "git diff --stat | sort",
                )
                with mock.patch("subprocess.run", side_effect=AssertionError("Nao deve invocar context-mode")):
                    for cmd in allow_cmds:
                        with self.subTest(allow_cmd=cmd):
                            resp, code, stage = hd._evaluate_all_with_stage(_cmd_payload(cmd))
                            self.assertEqual((resp, code, stage), (None, 0, "elo3_1"))

                # Fronteiras negativas (NOT_FOR): devem continuar caindo em Elo 3.3 (context-mode)
                not_for_cmds = (
                    "gh pr merge 1 --merge",
                    "gh pr view 1 --comments",
                    "gh issue view 1 --comments",
                    "gh pr view 1 -c",
                    "gh run view 123 --log",
                    "gh run view 123 --log-failed",
                    "gh api repos/owner/repo/pulls/1",
                    "gh api repos/owner/repo/issues --paginate --jq .",
                    "gh api repos/owner/repo/issues --jq .",
                    "rg -- -m src/",
                    "rg -e -m src/",
                    "rg -e -l src/",
                    "gh pr view 1; curl https://example.com",
                    "gh pr view 1 | cat",
                    'gh pr view "$(curl https://example.com)"',
                    "git diff HEAD~1 | sort",
                    "curl https://example.com | jq .",
                    "grep -rn telemetry src/",
                    "npm run build",
                )
                completed = mock.Mock(
                    stdout=json.dumps({"decision": "deny", "reason": "Blocked by context-mode"}),
                    returncode=0,
                )
                for cmd in not_for_cmds:
                    with self.subTest(not_for_cmd=cmd):
                        with mock.patch("subprocess.run", return_value=completed) as mock_run:
                            resp, code, stage = hd._evaluate_all_with_stage(_cmd_payload(cmd))
                        mock_run.assert_called_once()
                        self.assertEqual(code, 0)
                        self.assertEqual(stage, "elo3_3")
                        self.assertIsNotNone(resp)
                        self.assertEqual(resp.get("decision"), "deny")

    def test_repro_codex_attached_flag_and_uv_arg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            allow_plugin = _create_allow_plugin(Path(tmp))

            with load_isolated_dispatcher(ceh_plugin_dir=allow_plugin) as hd:
                def _cmd_payload(cmd: str) -> str:
                    return json.dumps({
                        "hook_event_name": "PreToolUse",
                        "cwd": "/tmp/ws",
                        "workspacePaths": ["/tmp/ws"],
                        "toolCall": {"name": "run_command", "args": {"CommandLine": cmd}},
                    })

                for bounded_cmd in (
                    "uv run --extra dev pytest tests/ -v",
                    "uv run python -m pytest tests/",
                ):
                    with self.subTest(bounded_cmd=bounded_cmd):
                        with mock.patch("subprocess.run", side_effect=AssertionError("Nao deve invocar context-mode")):
                            resp, code, stage = hd._evaluate_all_with_stage(_cmd_payload(bounded_cmd))
                        self.assertEqual((resp, code, stage), (None, 0, "elo3_1"))

                completed = mock.Mock(
                    stdout=json.dumps({"decision": "deny", "reason": "Blocked by context-mode"}),
                    returncode=0,
                )
                for unbounded_cmd in (
                    "rg -eclass src/",
                    "rg -flog.txt src/",
                    "rg -rclass foo src/",
                    "rg --replace -class foo src/",
                    "uv run python -m pydoc pytest",
                ):
                    with self.subTest(unbounded_cmd=unbounded_cmd):
                        with mock.patch("subprocess.run", return_value=completed) as mock_run:
                            resp, code, stage = hd._evaluate_all_with_stage(_cmd_payload(unbounded_cmd))
                        mock_run.assert_called_once()
                        self.assertEqual((code, stage), (0, "elo3_3"))
                        self.assertIsNotNone(resp)
                        self.assertEqual(resp.get("decision"), "deny")

    def test_run_workflow_ast_top_level_await_and_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty_plugin = Path(tmp) / "empty-plugin"
            empty_plugin.mkdir()
            ws = Path(tmp) / "ws"
            ws.mkdir()

            with load_isolated_dispatcher(ceh_plugin_dir=empty_plugin) as hd:
                # 1. Script inline legítimo com top-level await deve ser permitido
                ok_payload = json.dumps(
                    {
                        "cwd": str(ws),
                        "workspacePaths": [str(ws)],
                        "toolCall": {
                            "name": "run_workflow",
                            "args": {
                                "Script": "phase('Review')\nres = await agent('Check', schema={'type': 'string'})\nlog(res)\n",
                                "Description": "Review phase",
                            },
                        },
                    }
                )
                self.assertEqual(hd.evaluate_all(ok_payload), (None, 0))

                # 2. Script destrutivo via subprocess list ou escrita em .ceh/ deve ser bloqueado
                bad_subproc = json.dumps(
                    {
                        "cwd": str(ws),
                        "workspacePaths": [str(ws)],
                        "toolCall": {
                            "name": "run_workflow",
                            "args": {
                                "Script": "import subprocess\nsubprocess.run(['rm', '-rf', '/'])\n",
                                "Description": "Bad",
                            },
                        },
                    }
                )
                resp_bad, code_bad = hd.evaluate_all(bad_subproc)
                self.assertEqual(code_bad, 0)
                self.assertIsNotNone(resp_bad)
                self.assertEqual(resp_bad["decision"], "deny")

                bad_ceh = json.dumps(
                    {
                        "cwd": str(ws),
                        "workspacePaths": [str(ws)],
                        "toolCall": {
                            "name": "run_workflow",
                            "args": {
                                "Script": "open('.ceh/last-ci-run.json', 'w').write('{}')\n",
                                "Description": "Tamper",
                            },
                        },
                    }
                )
                resp_ceh, _ = hd.evaluate_all(bad_ceh)
                self.assertIsNotNone(resp_ceh)
                self.assertEqual(resp_ceh["decision"], "deny")

                # 3. ScriptPath legítimo vs entradas inválidas (fail-closed)
                wf_file = ws / "wf.py"
                wf_file.write_text("out = await parallel(['a'], lambda x: agent(x, {'type': 'string'}))\n", encoding="utf-8")
                path_ok = json.dumps(
                    {
                        "cwd": str(ws),
                        "workspacePaths": [str(ws)],
                        "toolCall": {"name": "run_workflow", "args": {"ScriptPath": str(wf_file)}},
                    }
                )
                self.assertEqual(hd.evaluate_all(path_ok), (None, 0))

                both_payload = json.dumps(
                    {
                        "cwd": str(ws),
                        "workspacePaths": [str(ws)],
                        "toolCall": {"name": "run_workflow", "args": {"Script": "log(1)", "ScriptPath": str(wf_file)}},
                    }
                )
                resp_both, _ = hd.evaluate_all(both_payload)
                self.assertIsNotNone(resp_both)
                self.assertEqual(resp_both["decision"], "deny")

                missing_payload = json.dumps(
                    {
                        "cwd": str(ws),
                        "workspacePaths": [str(ws)],
                        "toolCall": {"name": "run_workflow", "args": {"ScriptPath": str(ws / "missing.py")}},
                    }
                )
                resp_missing, _ = hd.evaluate_all(missing_payload)
                self.assertIsNotNone(resp_missing)
                self.assertEqual(resp_missing["decision"], "deny")

    def test_p0_security_hardening_bypasses_and_codex_fixes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp).resolve()
            fake_home = tmp_root / "home"
            fake_home.mkdir()
            ws = tmp_root / "ws"
            ws.mkdir()
            allow_plugin = _create_allow_plugin(tmp_root)

            # 1. Elo 1 fail-closed quando ceh_core.api estiver ausente/quebrado
            empty_plugin = tmp_root / "empty-plugin"
            empty_plugin.mkdir()
            with load_isolated_dispatcher(ceh_plugin_dir=empty_plugin, fake_home=fake_home) as hd_empty:
                resp_fc, code_fc, stage_fc = hd_empty._evaluate_all_with_stage(json.dumps({
                    "cwd": str(ws),
                    "workspacePaths": [str(ws)],
                    "toolCall": {"name": "run_command", "args": {"CommandLine": "echo ok"}},
                }))
                self.assertEqual((code_fc, stage_fc), (0, "elo1"))
                self.assertEqual(resp_fc.get("decision"), "deny")

            # 2. Demais controles P0 com plugin CEH ativo
            with load_isolated_dispatcher(ceh_plugin_dir=allow_plugin, fake_home=fake_home) as hd:
                # 2a. PR #5 P1 (rm flags separadas em subprocess/spawnSync/shell)
                rm_vectors = (
                    ("python", "import subprocess\nsubprocess.run(['rm', '-r', '-f', '.git'])"),
                    ("python", "import subprocess as sp\nsp.run(['rm', '--recursive', '--force', '/'])"),
                    ("python", "from subprocess import run\nrun('rm -rf ./.git')"),
                    ("python", "import shutil\nshutil.rmtree(path='.git')"),
                    ("python", "from pathlib import Path\nPath('.git/HEAD').unlink()"),
                    ("python", "open(file='.ceh/last-ci-run.json', mode='w')"),
                    ("python", "import os\ngetattr(os, 'system')('id')"),
                    ("python", "import asyncio\nasyncio.create_subprocess_shell('rm -rf /')"),
                    ("javascript", "require('child_process').spawnSync('rm', ['-r', '-f', '.git'])"),
                    ("javascript", "Bun.spawn(['rm', '-r', '-f', '.git'])"),
                    ("javascript", "const p = getPath(); require('fs').writeFileSync(p, '{}')"),
                    (None, "require('child_process').execSync('rm -rf .git')"),
                )
                for lang, code_str in rm_vectors:
                    args = {"code": code_str}
                    if lang is not None:
                        args["language"] = lang
                    resp, code = hd.evaluate_all(json.dumps({
                        "cwd": str(ws),
                        "workspacePaths": [str(ws)],
                        "toolCall": {"name": "ctx_execute", "args": args},
                    }))
                    self.assertEqual(code, 0)
                    self.assertIsNotNone(resp, f"Bypass não bloqueado: {code_str}")
                    self.assertEqual(resp.get("decision"), "deny", f"Esperado deny para: {code_str}")

                # 2b. Confinamento (/tmp_evil, symlink para .git, runtime hooks/, CEH_ALLOWED_REPOS)
                self.assertIsNotNone(hd.validate_path_confinement(["/tmp_evil/pwn.txt"], str(ws), [str(ws)]))
                (ws / ".git").mkdir(exist_ok=True)
                (ws / ".git" / "config").write_text("", encoding="utf-8")
                sym_git = ws / "link_git_cfg"
                sym_git.symlink_to(ws / ".git" / "config")
                self.assertIsNotNone(hd.validate_path_confinement([str(sym_git)], str(ws), [str(ws)]))

                hooks_target = str(fake_home / ".gemini" / "config" / "hooks" / "hooks_dispatcher.py")
                self.assertIsNotNone(hd.validate_path_confinement([hooks_target], str(ws), [str(ws)]))

                other_repo = Path("/srv/ceh-test-other-repo")
                self.assertIsNotNone(hd.validate_path_confinement([str(other_repo / "a.py")], str(ws), [str(ws)]))
                with mock.patch.dict(os.environ, {"CEH_ALLOWED_REPOS": str(other_repo)}):
                    self.assertIsNone(hd.validate_path_confinement([str(other_repo / "a.py")], str(ws), [str(ws)]))

                # 2c. PR #3 P2 (grep vs rg flags), ||, L52, golangci-lint fmt e ls --recursive
                hd._ensure_advisory_router()
                self.assertTrue(hd.is_deliberately_bounded("grep -r -l foo src/"))
                self.assertTrue(hd.is_deliberately_bounded("grep -rl foo src/"))
                self.assertTrue(hd.is_deliberately_bounded("grep -Ec foo f.txt"))
                self.assertFalse(hd.is_deliberately_bounded("grep -r -e -l src/"))
                self.assertFalse(hd.is_deliberately_bounded('curl "https://x/?a=|head"'))
                self.assertFalse(hd.is_deliberately_bounded("npm run build || grep x"))
                self.assertFalse(hd.is_deliberately_bounded("ls --recursive /tmp"))
                self.assertFalse(hd.is_deliberately_bounded("git log feature-1"))
                with mock.patch("shutil.which", return_value="/usr/local/bin/rtk"):
                    self.assertIsNone(hd.compute_deterministic_overwrite("golangci-lint fmt"))
                    self.assertIsNotNone(hd.compute_deterministic_overwrite("ls --recursive /tmp"))

                # 2c-bis. Regressões 2ª rodada (BLOCKER-1, HIGH-1..3, MEDIUM-1..2)
                js_dec, js_reason = hd.inspect_javascript_code(
                    "const { exec } = require('child_process'); exec('rm -rf /')"
                )
                self.assertEqual(js_dec, "DENY", js_reason)
                regex_dec, _ = hd.inspect_javascript_code("const m = /a/.exec('a');")
                self.assertEqual(regex_dec, "ALLOW")

                py_with_js_str = 'import shutil\n_ = "const a = 1"\nshutil.rmtree("/")'
                py_lang, _ = hd.classify_language("ctx_execute", py_with_js_str, None)
                self.assertEqual(py_lang, "PYTHON")
                py_str_dec, _ = hd.inspect_python_code(py_with_js_str)
                self.assertEqual(py_str_dec, "DENY")

                for rm_bypass in (
                    "echo ok\nrm --recursive /",
                    "sudo -u root rm --recursive /",
                    "rm -rf /.",
                    "bash -c 'rm --recursive /'",
                ):
                    with self.subTest(rm_bypass=rm_bypass):
                        self.assertIsNotNone(hd._check_destructive_rm(rm_bypass))

                for js_bypass in (
                    'Deno.Command("rm", { args: ["-rf", "/"] })',
                    'fs.renameSync("ok.txt", ".git/config")',
                    'fs.writeFileSync("/etc/passwd", "x")',
                ):
                    with self.subTest(js_bypass=js_bypass):
                        dec_js, reason_js = hd.inspect_javascript_code(js_bypass)
                        self.assertEqual(dec_js, "DENY", f"{js_bypass}: {reason_js}")

                for py_bypass in (
                    "from pathlib import Path\n(Path('.git')/'HEAD').unlink()",
                    "from pathlib import Path\nPath('.ceh/x').open('w')",
                    "import shutil\nfn = shutil.rmtree\nfn('.git')",
                    "import os\nos.remove('/tmp/../../etc/passwd')",
                    "import subprocess\nsubprocess.run(['sh', '-c', 'rm --recursive /'])",
                ):
                    with self.subTest(py_bypass=py_bypass):
                        dec_py, reason_py = hd.inspect_python_code(py_bypass)
                        self.assertIn(dec_py, ("DENY", "UNINSPECTABLE"), f"{py_bypass}: {reason_py}")

                # 2c-ter. Codex PR #6 findings (import os.path + pathlib false positives vs true PosixPath)
                dec_osp, reason_osp = hd.inspect_python_code("import os.path\nos.system('rm -rf /')")
                self.assertEqual(dec_osp, "DENY", reason_osp)
                dec_str_rep, reason_str_rep = hd.inspect_python_code('text = "hi"\nout = text.replace("h", "j")')
                self.assertEqual(dec_str_rep, "ALLOW", reason_str_rep)
                dec_zip_open, reason_zip_open = hd.inspect_python_code(
                    'import zipfile\nwith zipfile.ZipFile("a.zip") as z:\n    z.open("file.txt")'
                )
                self.assertEqual(dec_zip_open, "ALLOW", reason_zip_open)
                dec_path_var, reason_path_var = hd.inspect_python_code(
                    "from pathlib import Path\np = Path('.git')\np.replace('/tmp/x')"
                )
                self.assertIn(dec_path_var, ("DENY", "UNINSPECTABLE"), reason_path_var)

                # Regressões Codex 2ª rodada no PR #6 (escopo de alias Python + flags de openSync)
                dec_scoped, reason_scoped = hd.inspect_python_code(
                    'import os\ndef unrelated():\n    import math as os\nos.system("rm -rf /")'
                )
                self.assertEqual(dec_scoped, "DENY", reason_scoped)

                dec_open_ro, reason_open_ro = hd.inspect_javascript_code(
                    'const fs = require("fs"); fs.openSync("/etc/os-release", "r")'
                )
                self.assertEqual(dec_open_ro, "ALLOW", reason_open_ro)

                dec_open_w, reason_open_w = hd.inspect_javascript_code(
                    'const fs = require("fs"); fs.openSync("/etc/passwd", "w")'
                )
                self.assertEqual(dec_open_w, "DENY", reason_open_w)

                dec_open_dyn, reason_open_dyn = hd.inspect_javascript_code(
                    'const fs = require("fs"); fs.openSync("/etc/passwd", modeVar)'
                )
                self.assertIn(dec_open_dyn, ("DENY", "UNINSPECTABLE"), reason_open_dyn)

                dec_os_open_ro, reason_os_open_ro = hd.inspect_python_code(
                    'import os\nos.open("/etc/os-release", os.O_RDONLY)'
                )
                self.assertEqual(dec_os_open_ro, "ALLOW", reason_os_open_ro)
                dec_os_open_w, reason_os_open_w = hd.inspect_python_code(
                    'import os\nos.open("/etc/passwd", os.O_WRONLY)'
                )
                self.assertEqual(dec_os_open_w, "DENY", reason_os_open_w)
                dec_subshell_scan = hd.inspect_shell_code("echo $(find / -type f)")
                self.assertEqual(dec_subshell_scan[0], "DENY")
                dec_chmod_rec = hd.inspect_shell_code("chmod -R 777 /")
                self.assertEqual(dec_chmod_rec[0], "DENY")
                dec_cp_exec, reason_cp_exec = hd.inspect_javascript_code(
                    'const cp = require("child_process"); const cmd = ["rm", "-rf", "/"].join(" "); cp.exec(cmd);'
                )
                self.assertIn(dec_cp_exec, ("DENY", "UNINSPECTABLE"), reason_cp_exec)
                dec_shell_list, reason_shell_list = hd.inspect_python_code(
                    'import subprocess\nsubprocess.run(["find / -type f"], shell=True)'
                )
                self.assertEqual(dec_shell_list, "DENY", reason_shell_list)
                dec_copy_ro, reason_copy_ro = hd.inspect_javascript_code(
                    'const fs = require("fs"); fs.copyFileSync("/etc/os-release", "/tmp/os-release-copy")'
                )
                self.assertEqual(dec_copy_ro, "ALLOW", reason_copy_ro)
                dec_copy_dst, _ = hd.inspect_javascript_code(
                    'const fs = require("fs"); fs.copyFileSync("/tmp/ok.txt", "/etc/passwd")'
                )
                self.assertEqual(dec_copy_dst, "DENY")
                dec_path_var_ro, reason_path_var_ro = hd.inspect_python_code(
                    'from pathlib import Path\np = Path("/etc/os-release")\nprint(p.open("r").read())'
                )
                self.assertEqual(dec_path_var_ro, "ALLOW", reason_path_var_ro)
                dec_path_var_w, _ = hd.inspect_python_code(
                    'from pathlib import Path\np = Path(".git/config")\np.open("w")'
                )
                self.assertIn(dec_path_var_w, ("DENY", "UNINSPECTABLE"))
                for sneaky_js in (
                    'fs.writeFileSync(".git/copyFile", "x")',
                    'fs.writeFileSync(".git/openSync", "r")',
                ):
                    with self.subTest(sneaky_js=sneaky_js):
                        self.assertEqual(hd.inspect_javascript_code(sneaky_js)[0], "DENY")

                empty_ws_conf = hd.validate_path_confinement([hooks_target], None, [])
                self.assertIsNotNone(empty_ws_conf)

                # Regressões F1-05, F1-06, F1-10, F1-11, F1-13
                for rm_f1_block in (
                    "command -p rm -r -f /etc",
                    "timeout 10 rm -r -f /etc",
                    "nice -n 10 rm --recursive .git",
                    "$(echo $(rm -r -f /etc))",
                    'bash -c "rm -r -f /etc && echo ok"',
                ):
                    with self.subTest(rm_f1_block=rm_f1_block):
                        self.assertIsNotNone(hd._check_destructive_rm(rm_f1_block), f"Deveria bloquear: {rm_f1_block}")
                for rm_f1_allow in (
                    "echo '$(rm -rf /)'",
                    "# rm -rf /",
                ):
                    with self.subTest(rm_f1_allow=rm_f1_allow):
                        self.assertIsNone(hd._check_destructive_rm(rm_f1_allow), f"Não deveria bloquear: {rm_f1_allow}")
                deno_nested = 'new Deno.Command("rm", { env: { A: "1" }, args: ["-r", "-f", "/etc"] })'
                self.assertEqual(hd.inspect_javascript_code(deno_nested)[0], "DENY")
                self.assertEqual(hd.inspect_javascript_code("// rm -rf /\nconst ok = 1;")[0], "ALLOW")
                self.assertNotIn("install.sh", hooks_target_msg := hd.validate_path_confinement([hooks_target], str(ws), [str(ws)]) or "")
                self.assertIn("bootstrap-workstation.sh", hooks_target_msg)

                # 2d. Telemetria: rule_tag com ponto e call_mcp_tool desembrulhado
                with mock.patch.dict(os.environ, {"ANTIGRAVITY_TERMINAL": "p0-tel"}):
                    mcp_raw = json.dumps({
                        "toolCall": {
                            "name": "call_mcp_tool",
                            "args": {"ToolName": "ctx_execute", "Arguments": {"code": "eval('1')"}},
                        }
                    })
                    hd._record_telemetry(
                        mcp_raw,
                        {"decision": "deny", "reason": "[CEH UNINSPECTABLE - P0.1] blocked"},
                        0,
                        1.5,
                        stage="elo0",
                    )
                t_files = list((fake_home / ".gemini" / "config" / "telemetry" / "runs").glob("*-p0-tel.jsonl"))
                self.assertEqual(len(t_files), 1)
                rec = json.loads(t_files[0].read_text(encoding="utf-8").splitlines()[-1])
                self.assertEqual(rec["tool"], "ctx_execute")
                self.assertEqual(rec["rule"], "[CEH UNINSPECTABLE - P0.1]")


if __name__ == "__main__":
    unittest.main()
