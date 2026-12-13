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
            empty_plugin = Path(tmp) / "empty-plugin"
            empty_plugin.mkdir()

            with load_isolated_dispatcher(ceh_plugin_dir=empty_plugin) as hd:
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

                runs_dir = fake_home / "projects" / "antigravity-harness-enhancements" / "telemetry" / "runs"
                files = list(runs_dir.glob("*-test-stage.jsonl"))
                self.assertEqual(len(files), 1)
                lines = [json.loads(line) for line in files[0].read_text(encoding="utf-8").splitlines() if line.strip()]
                self.assertEqual(len(lines), 2)
                self.assertEqual(lines[0]["stage"], "elo3_1")
                self.assertIsNone(lines[1]["stage"])
                self.assertNotIn("gh pr view", files[0].read_text(encoding="utf-8"))

    def test_hook_opt_04_allowlist_and_safety_boundaries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty_plugin = Path(tmp) / "empty-plugin"
            empty_plugin.mkdir()

            with load_isolated_dispatcher(ceh_plugin_dir=empty_plugin) as hd:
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
            empty_plugin = Path(tmp) / "empty-plugin"
            empty_plugin.mkdir()

            with load_isolated_dispatcher(ceh_plugin_dir=empty_plugin) as hd:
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


if __name__ == "__main__":
    unittest.main()
