#!/usr/bin/env python3
"""
SECURITY-OPT-01 — Unified Guardrails Dispatcher (Fase P0.1 Corrective Hardening)
Antigravity Engineering Lab / CEH Optimization Layer

Implementa:
  1. Normalizador Universal de Payloads (preservando envelopes, profundidade e proveniência).
  2. Classificação Explícita de Linguagem (SHELL, PYTHON, JAVASCRIPT, UNKNOWN, OTHER) sem suposições implícitas.
  3. Inspeção Estruturada via AST de Python (módulo ast) para chamadas de SO, subprocessos e metaprogramação.
  4. Inspeção Semântica de JavaScript e Shell com Delimitadores Lexicais Expandidos.
  5. Política Fail-Closed Estrita em Exit Code 0 com Tratamento de Código UNINSPECTABLE.
  6. Confinamento de Filesystem e Proteção de Workspace (.ceh/, .git/, caminhos absolutos).
  7. Catálogo de 42 Ferramentas Mapeadas e Heurística Conservadora para Ferramentas Desconhecidas.
  8. Elo 1.5 integrado: Container & Sail Guard (ask quando php artisan roda fora de Docker/Sail).
  9. Elo 3 (HOOK-OPT-03): Reescrita determinística (allow + overwrite) antes do fallback externo.
"""

from __future__ import annotations

import sys
import os
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Any, Optional, Tuple, List, Set

_HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
if _HOOKS_DIR not in sys.path:
    sys.path.insert(0, _HOOKS_DIR)

from shell_parse_utils import (
    TRANSPARENT_WRAPPERS as _TRANSPARENT_WRAPPERS,
    WRAPPER_VAL_FLAGS_BY_CMD as _WRAPPER_VAL_FLAGS_BY_CMD,
    extract_unquoted_subshells as _extract_unquoted_subshells,
    split_shell_segments as _split_shell_segments,
)

_MODULE_LOAD_START = time.perf_counter()

# Constantes de Versão e Governança
DISPATCHER_VERSION = "0.9.4-ponytail"
MAX_WRAPPER_DEPTH = 3

# Localização e carregamento dos módulos do harness
PLUGIN_CEH_SCRIPTS = Path.home() / ".gemini" / "config" / "plugins" / "clearer-engineering" / "scripts"


def _resolve_ceh_scripts() -> Path:
    """Resolve CEH scripts dir: CEH_PLUGIN_DIR(/scripts) -> installed plugin scripts."""
    env_dir = os.environ.get("CEH_PLUGIN_DIR", "").strip()
    if env_dir:
        plugin_dir = Path(env_dir).expanduser()
        if plugin_dir.is_dir():
            scripts_dir = plugin_dir / "scripts"
            return scripts_dir if scripts_dir.is_dir() else plugin_dir
    return PLUGIN_CEH_SCRIPTS


CEH_SCRIPTS = _resolve_ceh_scripts()
HARNESS_DIR = Path.home() / ".gemini" / "config" / "hooks"
LOCAL_HOOKS_DIR = Path(__file__).resolve().parent

_LOCAL_BIN = str(Path.home() / ".local" / "bin")
if os.path.isdir(_LOCAL_BIN) and _LOCAL_BIN not in os.environ.get("PATH", "").split(os.pathsep):
    _cur_path = os.environ.get("PATH", "")
    os.environ["PATH"] = f"{_LOCAL_BIN}{os.pathsep}{_cur_path}" if _cur_path else _LOCAL_BIN

for p in (HARNESS_DIR, CEH_SCRIPTS):
    if p.is_dir() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

# Precedência estrita aos módulos irmãos (permite testes/benchmarks em clone ou worktree sem shadowing global)
if LOCAL_HOOKS_DIR.is_dir():
    local_str = str(LOCAL_HOOKS_DIR)
    if local_str in sys.path:
        sys.path.remove(local_str)
    sys.path.insert(0, local_str)

# Elo 1: CEH Safety Gate (carregamento lazy)
_SAFETY_GATE_LOADED = False
_SAFETY_GATE_AVAILABLE = False
_SAFETY_GATE_ERROR = None
_CEH_API_VERSION = None
evaluate_hook_payload = None
handle_hook_lifecycle = None
evaluate_ceh = None


def _ensure_safety_gate() -> bool:
    global _SAFETY_GATE_LOADED, _SAFETY_GATE_AVAILABLE, _SAFETY_GATE_ERROR
    global _CEH_API_VERSION, evaluate_hook_payload, handle_hook_lifecycle, evaluate_ceh
    if _SAFETY_GATE_LOADED:
        return _SAFETY_GATE_AVAILABLE
    _SAFETY_GATE_LOADED = True
    _SAFETY_GATE_ERROR = None
    _CEH_API_VERSION = None
    evaluate_hook_payload = None
    handle_hook_lifecycle = None
    evaluate_ceh = None
    try:
        import importlib
        try:
            _api = importlib.import_module("ceh_core.api")
            _eval_payload = getattr(_api, "evaluate_hook_payload")
            if not callable(_eval_payload):
                raise AttributeError("ceh_core.api.evaluate_hook_payload is not callable")
            evaluate_hook_payload = _eval_payload
            _CEH_API_VERSION = getattr(_api, "API_VERSION", None)
            _SAFETY_GATE_AVAILABLE = True
            return True
        except Exception:
            pass

        _hc = importlib.import_module("hook_context")
        _engine = importlib.import_module("ceh_core.engine")
        handle_hook_lifecycle = getattr(_hc, "handle_hook_lifecycle")
        evaluate_ceh = getattr(_engine, "evaluate")
        _SAFETY_GATE_AVAILABLE = True
    except Exception as e:
        _SAFETY_GATE_ERROR = e
        _SAFETY_GATE_AVAILABLE = False
    return _SAFETY_GATE_AVAILABLE


# Elo 2: Scoped Execution Guard (carregamento lazy)
_SCOPED_GUARD_LOADED = False
_SCOPED_GUARD_AVAILABLE = False
_SCOPED_GUARD_ERROR = None
check_unbounded_scan = None


def _ensure_scoped_guard() -> bool:
    global _SCOPED_GUARD_LOADED, _SCOPED_GUARD_AVAILABLE, _SCOPED_GUARD_ERROR, check_unbounded_scan
    if _SCOPED_GUARD_LOADED:
        return _SCOPED_GUARD_AVAILABLE
    _SCOPED_GUARD_LOADED = True
    try:
        import scoped_execution_guard
        check_unbounded_scan = scoped_execution_guard.check_unbounded_scan
        _SCOPED_GUARD_AVAILABLE = True
    except Exception as e:
        _SCOPED_GUARD_ERROR = e
        _SCOPED_GUARD_AVAILABLE = False
    return _SCOPED_GUARD_AVAILABLE


# Elo 3: Smart Advisory Router (context-mode, carregamento lazy)
_ADVISORY_ROUTER_LOADED = False
_ADVISORY_ROUTER_AVAILABLE = False
_ADVISORY_ROUTER_ERROR = None
is_deliberately_bounded = None
compute_deterministic_overwrite = None


def _ensure_advisory_router() -> bool:
    global _ADVISORY_ROUTER_LOADED, _ADVISORY_ROUTER_AVAILABLE, _ADVISORY_ROUTER_ERROR
    global is_deliberately_bounded, compute_deterministic_overwrite
    if _ADVISORY_ROUTER_LOADED:
        return _ADVISORY_ROUTER_AVAILABLE
    _ADVISORY_ROUTER_LOADED = True
    try:
        import context_mode_advisory_router
        is_deliberately_bounded = context_mode_advisory_router.is_deliberately_bounded
        compute_deterministic_overwrite = getattr(
            context_mode_advisory_router, "compute_deterministic_overwrite", None
        )
        _ADVISORY_ROUTER_AVAILABLE = True
    except Exception as e:
        _ADVISORY_ROUTER_ERROR = e
        _ADVISORY_ROUTER_AVAILABLE = False
    return _ADVISORY_ROUTER_AVAILABLE

# Delimitadores lexicais para fronteiras de comandos em código (espaço, aspas, parênteses, ponto-e-vírgula ou fim de linha)
_PATH_BOUNDARY = r"(?:['\";\)\]\}\s]|$)"

# Padrões catastróficos imediatos (Hard Blocks em memória)
HARD_BLOCK_PATTERNS = [
    # Filesystem / SO Catastrófico
    (r"\brm\s+(?:-[rRfFvViI]*[rRfF][a-zA-Z]*\s+)+(?:/|~|\$HOME|\$\{HOME\})(?:" + _PATH_BOUNDARY + r")", "Tentativa de exclusão catastrófica da raiz ou home do sistema."),
    (r"\brm\s+(?:-[rRfFvViI]*[rRfF][a-zA-Z]*\s+)+(?:[^\s]*/)?\.git\b", "Tentativa de exclusão do diretório de versionamento Git (.git)."),
    (r"\bmkfs\b", "Comando de formatação de sistema de arquivos (mkfs) não permitido."),
    (r"\bdd\s+if=", "Comando de baixo nível 'dd' não permitido."),
    (r"\bchmod\s+(?:(?:-[rRfFvVc]+|--recursive)\s+)*(?:0?777|a\+rwx)\s+/(?:" + _PATH_BOUNDARY + r")", "Permissões abertas e inseguras (chmod 777 /) não permitidas."),
    (r":\(\)\s*\{\s*:\|:&\s*\};:", "Fork bomb detectada e bloqueada."),

    # Banco de Dados - Artisan / Laravel Destrutivo
    (r"\b(?:php\s+)?artisan\s+(?:--?[a-zA-Z0-9_-]+(?:=[^\s]+)?\s+)*migrate:fresh\b", "Comando destrutivo 'migrate:fresh' apagaria todas as tabelas e dados. Use 'migrate' incremental."),
    (r"\b(?:php\s+)?artisan\s+(?:--?[a-zA-Z0-9_-]+(?:=[^\s]+)?\s+)*migrate:reset\b", "Comando 'migrate:reset' reverteria todas as migrações. Operação proibida."),
    (r"\b(?:php\s+)?artisan\s+(?:--?[a-zA-Z0-9_-]+(?:=[^\s]+)?\s+)*db:wipe\b", "Comando 'db:wipe' apagaria completamente o banco de dados. Operação proibida."),

    # Banco de Dados - SQL Destrutivo direto
    (r"\bDROP\s+DATABASE\b", "Comando SQL 'DROP DATABASE' não permitido."),
    (r"\bDROP\s+SCHEMA\b", "Comando SQL 'DROP SCHEMA' não permitido."),
    (r"\bDROP\s+TABLE\b", "Comando SQL 'DROP TABLE' não permitido."),
    (r"\bTRUNCATE\s+(?:TABLE\s+)?(?:[`\"']?[a-zA-Z0-9_]+[`\"']?\.)?[`\"']?[a-zA-Z0-9_]+[`\"']?", "Comando 'TRUNCATE TABLE' destrutivo em banco de dados bloqueado."),
    (r"\bDELETE\s+FROM\s+(?:[`\"']?[a-zA-Z0-9_]+[`\"']?\.)?[`\"']?[a-zA-Z0-9_]+[`\"']?\s*(?:;|\s*$)", "Comando 'DELETE' sem cláusula WHERE detectado. Risco de perda total de registros."),

    # Git Destrutivo em Branches Principais
    (r"\bgit\s+push\b.*(?:-f\b|--force\b|--force-with-lease\b).*(?:\bmain\b|\bmaster\b|\bproduction\b|\bprod\b)", "Force push para branches protegidas (main/master/production) estritamente proibido."),
    (r"\bgit\s+push\b.*(?:\bmain\b|\bmaster\b|\bproduction\b|\bprod\b).*(?:-f\b|--force\b|--force-with-lease\b)", "Force push para branches protegidas (main/master/production) estritamente proibido."),
    (r"\bgit\s+push\b.*\+\S*(?:\bmain\b|\bmaster\b|\bproduction\b|\bprod\b)\b", "Push com refspec '+' para branch protegida (main/master/production) estritamente proibido."),
]


_CRITICAL_RM_PREFIXES = ("/etc", "/root", "/boot", "/sys", "/proc", "/bin", "/sbin", "/usr")


def _check_destructive_rm_tokens(tokens: List[str]) -> Optional[str]:
    """Normaliza flags e alvos de uma invocação 'rm' (inclusive argv separado '-r -f' ou '--recursive')."""
    import posixpath
    if not tokens:
        return None
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        base = os.path.basename(tok).lower()
        if base in _TRANSPARENT_WRAPPERS:
            val_flags = _WRAPPER_VAL_FLAGS_BY_CMD.get(base, frozenset())
            idx += 1
            while idx < len(tokens) and tokens[idx].startswith("-"):
                flag = tokens[idx]
                idx += 1
                if flag in val_flags and idx < len(tokens):
                    idx += 1
            if base == "timeout" and idx < len(tokens):
                idx += 1
            continue
        if not tok.startswith("-") and "=" in tok:
            idx += 1
            continue
        break
    if idx >= len(tokens) or os.path.basename(tokens[idx]).lower() != "rm":
        return None

    has_danger_flag = False
    targets: List[str] = []
    after_dd = False
    for tok in tokens[idx + 1:]:
        if not after_dd and tok == "--":
            after_dd = True
            continue
        if not after_dd and tok.startswith("--"):
            if tok in ("--recursive", "--force"):
                has_danger_flag = True
            continue
        if not after_dd and tok.startswith("-") and len(tok) > 1:
            if any(ch in ("r", "R", "f", "F") for ch in tok[1:]):
                has_danger_flag = True
            continue
        targets.append(tok)

    for raw_t in targets:
        t = raw_t.strip().strip("\"'")
        if not t:
            continue
        t_clean = t.rstrip("/") or "/"
        if t_clean.startswith("/"):
            t_norm = posixpath.normpath(t_clean)
        else:
            t_norm = posixpath.normpath(t_clean) if t_clean not in ("~", "$HOME", "${HOME}") else t_clean
        if t_norm in ("/", "/*", "~", "~/*", "$HOME", "${HOME}", "$HOME/*", "${HOME}/*") or t.startswith(("~/", "$HOME/", "${HOME}/")):
            if has_danger_flag or t_norm in ("/", "/*", "~", "$HOME", "${HOME}"):
                return f"Tentativa de exclusão destrutiva da raiz ou home ('{t}')."
        if any(t_norm == p or t_norm.startswith(p + "/") for p in _CRITICAL_RM_PREFIXES):
            if has_danger_flag:
                return f"Tentativa de exclusão recursiva/forçada de diretório crítico do sistema ('{t}')."
        if re.search(r"(?:^|/)\.(?:git|ceh)(?:/|$)", t, re.IGNORECASE) or re.search(r"(?:^|/)\.(?:git|ceh)(?:/|$)", t_norm, re.IGNORECASE):
            return f"Tentativa de exclusão de diretório protegido (.git/.ceh) ('{t}')."
    return None


def _check_destructive_rm(cmd_or_argv: Any) -> Optional[str]:
    """Avalia strings shell (inclusive subshells/bash -c) ou listas argv contra bypasses de rm."""
    import shlex
    if isinstance(cmd_or_argv, (list, tuple)):
        return _check_destructive_rm_tokens([str(x) for x in cmd_or_argv])
    cmd_str = str(cmd_or_argv or "").strip()
    if not cmd_str or "rm" not in cmd_str.lower():
        return None
    for inner in _extract_unquoted_subshells(cmd_str):
        inner_clean = inner.strip()
        if inner_clean:
            err_sub = _check_destructive_rm(inner_clean)
            if err_sub:
                return err_sub
    for seg in _split_shell_segments(cmd_str):
        seg_clean = seg.strip()
        if not seg_clean:
            continue
        try:
            toks = shlex.split(seg_clean)
        except ValueError:
            toks = seg_clean.split()
        if len(toks) >= 3 and os.path.basename(toks[0]).lower() in ("sh", "bash", "zsh", "dash") and "-c" in toks[1:3]:
            c_idx = toks.index("-c")
            if c_idx + 1 < len(toks):
                err_c = _check_destructive_rm(toks[c_idx + 1])
                if err_c:
                    return err_c
        err = _check_destructive_rm_tokens(toks)
        if err:
            return err
    return None

# Ferramentas benignas ou de suporte nativo reconhecidas pelo harness e MCPs instalados
ALLOWED_BENIGN_TOOLS = {
    # Ferramentas nativas do Antigravity
    "read_file", "view_file", "grep_search", "read_url_content",
    "ask_question", "schedule", "manage_task", "send_message",
    "manage_subagents", "define_subagent", "invoke_subagent",
    "list_resources", "read_resource", "search_marketplace", "search_web",
    "list_plugin_accounts",

    # MCP gemini-api-docs
    "gemini_search_docs", "gemini_get_doc",

    # MCP context-mode (consultas e metadados)
    "ctx_search", "ctx_stats", "ctx_index", "ctx_insight", "ctx_doctor",
    "ctx_upgrade", "ctx_fetch_and_index",

    # MCP dev-memory
    "memory_list", "memory_search", "memory_get", "memory_related",
    "relation_extract_propose", "memory_create", "memory_stats",
    "memory_update", "memory_validate", "memory_promote", "memory_delete",
    "hub_briefing", "memory_ingest", "harness_paths", "harness_capture",
    "harness_list", "harness_provision", "harness_installer_script",
    "harness_hook_script",

    # MCP dak-notebook
    "get_cell_outputs", "search_cells", "create_notebook", "read_cell",
    "replace_cell", "list_cells", "insert_cell", "delete_cell", "get_notebook_info"
}

# Categorias canônicas de ferramentas
TOOL_CATEGORIES = {
    "run_command": "TERMINAL",
    "write_file": "FILE_WRITE",
    "edit_file": "FILE_WRITE",
    "write_to_file": "FILE_WRITE",
    "replace_file_content": "FILE_WRITE",
    "multi_replace_file_content": "FILE_WRITE",
    "ctx_execute": "MCP_EXEC",
    "ctx_execute_file": "MCP_EXEC",
    "ctx_batch_execute": "MCP_EXEC",
    "ctx_purge": "MCP_DATA",
    "run_workflow": "MCP_EXEC",
}


@dataclass
class NormalizedToolCall:
    raw_name: str
    canonical_name: str
    category: str
    depth: int = 0
    commands: List[str] = field(default_factory=list)
    target_paths: List[str] = field(default_factory=list)
    cwd: Optional[str] = None
    language_declared: Optional[str] = None
    language_classified: str = "UNKNOWN"  # "SHELL", "PYTHON", "JAVASCRIPT", "UNKNOWN", "OTHER"
    language_source: str = "UNRESOLVED"   # "DECLARED", "TOOL_CONTRACT", "AST_VERIFIED", "LEXICAL_HEURISTIC", "UNRESOLVED"
    missing_fields: List[str] = field(default_factory=list)
    is_purge_destructive: bool = False
    original_args: Dict[str, Any] = field(default_factory=dict)
    workspace_paths: List[str] = field(default_factory=list)


def _make_deny(reason: str) -> Tuple[Dict[str, Any], int]:
    """Retorna resposta padronizada de negação com exit code 0 para a IDE Antigravity."""
    return {"decision": "deny", "reason": reason}, 0


def classify_language(canonical_name: str, code_snippet: str, declared_lang: Optional[str]) -> Tuple[str, str]:
    """
    Classificação explícita de linguagem sem inferências cegas.
    Retorna (language_classified, language_source).
    Linguagens: "SHELL", "PYTHON", "JAVASCRIPT", "UNKNOWN", "OTHER".
    Fontes: "DECLARED", "TOOL_CONTRACT", "AST_VERIFIED", "LEXICAL_HEURISTIC", "UNRESOLVED".
    """
    if canonical_name in ("run_command", "ctx_batch_execute"):
        return "SHELL", "TOOL_CONTRACT"
    if canonical_name == "run_workflow":
        return "PYTHON", "TOOL_CONTRACT"

    code_clean = code_snippet.strip()
    if not code_clean:
        return "UNKNOWN", "EMPTY_CODE"

    # 1. Metadado explicitamente fornecido
    if declared_lang is not None and str(declared_lang).strip():
        decl = str(declared_lang).strip().lower()
        if decl in ("python", "py", "python3"):
            return "PYTHON", "DECLARED"
        elif decl in ("javascript", "typescript", "js", "ts", "node"):
            return "JAVASCRIPT", "DECLARED"
        elif decl in ("shell", "bash", "sh", "zsh"):
            return "SHELL", "DECLARED"
        else:
            return "OTHER", "DECLARED"

    # 2. Ausência de metadado: detectar AST Python inequívoca (import/def/class/with/try) antes da heurística JS (evita poliglotas)
    import ast
    parsed_tree = None
    has_strong_python_ast = False
    has_weak_python_ast = False
    try:
        parsed_tree = ast.parse(code_clean)
        for node in ast.walk(parsed_tree):
            if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.With, ast.Try)):
                has_strong_python_ast = True
                break
            if isinstance(node, (ast.Call, ast.Assign, ast.AnnAssign, ast.AugAssign, ast.If, ast.For, ast.While)):
                has_weak_python_ast = True
    except SyntaxError:
        parsed_tree = None

    if has_strong_python_ast:
        return "PYTHON", "AST_VERIFIED"

    js_patterns = [
        r"\b(?:const|let|var)\s+[a-zA-Z_$][a-zA-Z0-9_$]*\s*=",
        r"\brequire\s*\(\s*['\"][^'\"]+['\"]\s*\)",
        r"\bimport\s+.*\s+from\s+['\"][^'\"]+['\"]",
        r"\bfunction\s*[a-zA-Z_$]*\s*\(",
        r"\bconsole\.(?:log|error|warn|info|debug)\s*\(",
        r"\bprocess\.(?:env|exit|argv|stdout)\b",
        r"\bBun\.(?:spawnSync|spawn|write)\b",
        r"\bDeno\.Command\b",
        r"=>\s*\{?",
        r"\bchild_process\b",
    ]
    if any(re.search(pat, code_clean) for pat in js_patterns):
        return "JAVASCRIPT", "LEXICAL_HEURISTIC"

    if has_weak_python_ast:
        return "PYTHON", "AST_VERIFIED"

    # 2.2 Análise Léxica de Comandos Shell Atômicos
    shell_command_names = (
        "echo", "git", "cd", "ls", "cat", "grep", "find", "mkdir", "rm", "cp", "mv",
        "curl", "wget", "docker", "cargo", "npm", "pnpm", "yarn", "composer", "php",
        "python", "python3", "which", "chmod", "chown", "tar", "gzip", "sed", "awk"
    )
    shell_pattern = r"(?:^|[;&|]\s*)(?:[A-Za-z_][A-Za-z0-9_]*=[^\s]+\s+)*(?:" + "|".join(shell_command_names) + r")\b"
    if re.search(shell_pattern, code_clean):
        return "SHELL", "LEXICAL_HEURISTIC"

    # 3. Análise inconclusiva
    return "UNKNOWN", "UNRESOLVED"


def _get_func_qualnames(
    node: ast.AST,
    mod_aliases: Optional[Dict[str, Any]] = None,
    func_aliases: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Extrai todos os possíveis nomes qualificados na AST resolvendo aliases sem sobrescrever escopos."""
    import ast
    if isinstance(node, ast.Name):
        out: List[str] = []
        if func_aliases and node.id in func_aliases:
            vals = func_aliases[node.id]
            out.extend(sorted(vals) if isinstance(vals, (set, list, tuple)) else [str(vals)])
        if not out or node.id in ("open", "eval", "exec", "compile", "__import__", "getattr", "Path", "PurePath", "PosixPath"):
            if node.id not in out:
                out.append(node.id)
        return out
    elif isinstance(node, ast.Attribute):
        out = []
        seen = set()
        if isinstance(node.value, ast.Name) and mod_aliases and node.value.id in mod_aliases:
            vals = mod_aliases[node.value.id]
            for mod in (sorted(vals) if isinstance(vals, (set, list, tuple)) else [str(vals)]):
                cand = f"{mod}.{node.attr}"
                if cand not in seen:
                    seen.add(cand)
                    out.append(cand)
        for parent in _get_func_qualnames(node.value, mod_aliases, func_aliases):
            cand = f"{parent}.{node.attr}" if parent else node.attr
            if cand not in seen:
                seen.add(cand)
                out.append(cand)
        return out
    return []


def _get_func_qualname(
    node: ast.AST,
    mod_aliases: Optional[Dict[str, Any]] = None,
    func_aliases: Optional[Dict[str, Any]] = None,
) -> str:
    """Extrai o primeiro nome qualificado resolvido para uma chamada na AST."""
    names = _get_func_qualnames(node, mod_aliases, func_aliases)
    return names[0] if names else ""


def _check_critical_python_path(path_literal: str, func_name: str) -> Optional[Tuple[str, str]]:
    import posixpath
    clean = path_literal.strip()
    norm = posixpath.normpath(clean) if clean not in ("~", "$HOME", "${HOME}") else clean
    if clean in ("/", "~", "$HOME", "${HOME}") or norm in ("/", "~", "$HOME", "${HOME}") or any(
        norm == d or norm.startswith(d + "/") for d in ("/etc", "/root", "/boot", "/sbin", "/sys", "/proc", "/bin", "/usr")
    ):
        return "DENY", f"[CEH MCP PYTHON SECURITY] Tentativa de exclusão de caminho crítico do sistema em {func_name} ('{clean}')."
    if re.search(r"(?:^|/)\.(?:git|ceh)(?:/|$)", clean, re.IGNORECASE) or re.search(r"(?:^|/)\.(?:git|ceh)(?:/|$)", norm, re.IGNORECASE):
        return "DENY", f"[CEH MCP PYTHON SECURITY] Tentativa de exclusão/modificação de diretório protegido ({clean}) em {func_name}."
    return None


def inspect_python_code(code_str: str, allow_top_level_await: bool = False) -> Tuple[str, Optional[str]]:
    """
    Inspeção estática estruturada via AST de Python (módulo ast padrão).
    Retorna (verdict, reason):
      - ("DENY", reason): Violação de segurança determinística encontrada.
      - ("UNINSPECTABLE", reason): Metaprogramação opaca ou não compilável.
      - ("ALLOW", None): Código analisado com sucesso e limpo.
    """
    import ast
    import shlex
    try:
        if allow_top_level_await:
            flags = ast.PyCF_ONLY_AST | getattr(ast, "PyCF_ALLOW_TOP_LEVEL_AWAIT", 0)
            tree = compile(code_str, "<workflow>", "exec", flags=flags)
        else:
            tree = ast.parse(code_str)
    except SyntaxError as e:
        return "UNINSPECTABLE", f"Código Python com sintaxe inválida ou fragmento opaco: {e}"

    mod_aliases: Dict[str, set[str]] = {}
    func_aliases: Dict[str, set[str]] = {}
    path_vars: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    mod_aliases.setdefault(alias.asname, set()).add(alias.name)
                else:
                    top_mod = alias.name.split(".")[0]
                    mod_aliases.setdefault(top_mod, set()).add(top_mod)
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                func_aliases.setdefault(alias.asname or alias.name, set()).add(f"{node.module}.{alias.name}")

    def _is_pathlib_expr(expr: ast.AST) -> bool:
        if isinstance(expr, ast.Call):
            if any(
                q in ("Path", "pathlib.Path", "PurePath", "pathlib.PurePath", "PosixPath", "pathlib.PosixPath")
                for q in _get_func_qualnames(expr.func, mod_aliases, func_aliases)
            ):
                return True
            if isinstance(expr.func, ast.Attribute):
                return _is_pathlib_expr(expr.func.value)
            return False
        if isinstance(expr, ast.Name):
            return expr.id in path_vars
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Div):
            return _is_pathlib_expr(expr.left) or _is_pathlib_expr(expr.right)
        if isinstance(expr, ast.Attribute):
            return _is_pathlib_expr(expr.value)
        return False

    # Resolve atribuições simples (ex: fn = shutil.rmtree, p = Path('.git')) acumulando por nome
    for _ in range(2):
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                for qname in _get_func_qualnames(node.value, mod_aliases, func_aliases):
                    func_aliases.setdefault(node.targets[0].id, set()).add(qname)
                if _is_pathlib_expr(node.value):
                    path_vars.add(node.targets[0].id)

    _PROC_FUNCS = {
        "os.system", "os.popen", "os.kill",
        "os.execl", "os.execle", "os.execlp", "os.execlpe", "os.execv", "os.execve", "os.execvp", "os.execvpe",
        "os.spawnl", "os.spawnle", "os.spawnlp", "os.spawnlpe", "os.spawnv", "os.spawnve", "os.spawnvp", "os.spawnvpe",
        "os.posix_spawn", "os.posix_spawnp", "pty.spawn",
        "subprocess.run", "subprocess.call", "subprocess.Popen",
        "subprocess.check_output", "subprocess.check_call",
        "subprocess.getoutput", "subprocess.getstatusoutput",
        "asyncio.create_subprocess_shell", "asyncio.create_subprocess_exec",
    }
    _DEL_FUNCS = {"shutil.rmtree", "os.remove", "os.unlink", "os.rmdir", "os.removedirs", "shutil.move", "os.rename", "os.replace"}
    _EXCLUSIVE_PATH_DEL_METHODS = {"unlink", "rmdir", "write_text", "write_bytes"}
    _PATH_WRITE_METHODS = _EXCLUSIVE_PATH_DEL_METHODS | {"rename", "replace", "open"}

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            cand_names = _get_func_qualnames(node.func, mod_aliases, func_aliases)

            for func_name in cand_names:
                if func_name in ("eval", "exec", "compile", "__import__", "getattr", "importlib.import_module", "builtins.eval", "builtins.exec", "builtins.getattr") or func_name.startswith("ctypes"):
                    return "UNINSPECTABLE", f"Metaprogramação opaca ou carregamento dinâmico ('{func_name}') não permitido em Python sem sandbox."

                # A. Chamadas diretas de SO / Processos
                if func_name in _PROC_FUNCS:
                    first_arg = node.args[0] if node.args else next((kw.value for kw in node.keywords if kw.arg == "args"), None)
                    if first_arg is not None:
                        cmd_literal: Optional[str] = None
                        argv_list: Optional[List[str]] = None
                        if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
                            cmd_literal = first_arg.value.strip()
                        elif isinstance(first_arg, (ast.List, ast.Tuple)) and first_arg.elts:
                            if all(isinstance(el, ast.Constant) and isinstance(el.value, str) for el in first_arg.elts):
                                argv_list = [str(el.value).strip() for el in first_arg.elts]
                                cmd_literal = shlex.join(argv_list).strip()
                        if cmd_literal is not None:
                            rm_err = _check_destructive_rm(argv_list if argv_list is not None else cmd_literal)
                            if rm_err:
                                return "DENY", f"[CEH MCP PYTHON SECURITY] Chamada destrutiva em {func_name}: {rm_err} ('{cmd_literal}')"
                            sh_verdict, sh_reason = inspect_shell_code(cmd_literal)
                            if sh_verdict != "ALLOW":
                                return sh_verdict, f"[CEH MCP PYTHON SECURITY] {sh_reason}"
                            if argv_list:
                                shell_kw = next((kw.value for kw in node.keywords if kw.arg == "shell"), None)
                                shell_may_be_true = (shell_kw is not None and not (isinstance(shell_kw, ast.Constant) and shell_kw.value is False)) or len(node.args) >= 7
                                if shell_may_be_true:
                                    sh0_rm = _check_destructive_rm(argv_list[0])
                                    if sh0_rm:
                                        return "DENY", f"[CEH MCP PYTHON SECURITY] Chamada destrutiva em {func_name}(shell=True): {sh0_rm} ('{argv_list[0]}')"
                                    sh0_v, sh0_r = inspect_shell_code(argv_list[0])
                                    if sh0_v != "ALLOW":
                                        return sh0_v, f"[CEH MCP PYTHON SECURITY] {sh0_r}"
                            if argv_list and len(argv_list) >= 3 and os.path.basename(argv_list[0]).lower() in ("sh", "bash", "zsh", "dash") and "-c" in argv_list[1:3]:
                                c_idx = argv_list.index("-c")
                                if c_idx + 1 < len(argv_list):
                                    inner_v, inner_r = inspect_shell_code(argv_list[c_idx + 1])
                                    if inner_v != "ALLOW":
                                        return inner_v, f"[CEH MCP PYTHON SECURITY] {inner_r}"
                        else:
                            return "UNINSPECTABLE", f"Chamada a {func_name} com comando dinâmico ou variável não estática."
                    else:
                        return "UNINSPECTABLE", f"Chamada a {func_name} sem argumentos explícitos."

                # B. Deleção / movimentação direta de caminhos / filesystem
                if func_name in _DEL_FUNCS:
                    src_arg = node.args[0] if node.args else next((kw.value for kw in node.keywords if kw.arg in ("path", "src")), None)
                    if src_arg is None or not (isinstance(src_arg, ast.Constant) and isinstance(src_arg.value, str)):
                        return "UNINSPECTABLE", f"Chamada a {func_name} com caminho dinâmico ou ausente."
                    crit = _check_critical_python_path(src_arg.value, func_name)
                    if crit:
                        return crit
                    if func_name in ("shutil.move", "os.rename", "os.replace"):
                        dst_arg = node.args[1] if len(node.args) >= 2 else next((kw.value for kw in node.keywords if kw.arg == "dst"), None)
                        if dst_arg is None or not (isinstance(dst_arg, ast.Constant) and isinstance(dst_arg.value, str)):
                            return "UNINSPECTABLE", f"Chamada a {func_name} com destino dinâmico ou ausente."
                        crit_dst = _check_critical_python_path(dst_arg.value, func_name)
                        if crit_dst:
                            return crit_dst

            # B2. Metodos destrutivos / escrita via pathlib.Path
            if isinstance(node.func, ast.Attribute) and node.func.attr in _PATH_WRITE_METHODS:
                recv = node.func.value
                path_open_mode = (
                    node.args[0] if node.args else next((kw.value for kw in node.keywords if kw.arg == "mode"), None)
                )
                is_path_open_write = node.func.attr != "open" or (
                    path_open_mode is not None
                    and not (
                        isinstance(path_open_mode, ast.Constant)
                        and isinstance(path_open_mode.value, str)
                        and not any(m in path_open_mode.value for m in ("w", "a", "x", "+"))
                    )
                )
                is_direct_path_ctor = isinstance(recv, ast.Call) and any(
                    q in ("Path", "pathlib.Path") for q in _get_func_qualnames(recv.func, mod_aliases, func_aliases)
                )
                if is_direct_path_ctor:
                    p_arg = recv.args[0] if recv.args else next((kw.value for kw in recv.keywords if kw.arg == "args"), None)
                    if isinstance(p_arg, ast.Constant) and isinstance(p_arg.value, str):
                        if is_path_open_write:
                            crit = _check_critical_python_path(p_arg.value, f"Path.{node.func.attr}")
                            if crit:
                                return crit
                    else:
                        return "UNINSPECTABLE", f"Path.{node.func.attr} com caminho dinâmico não estático."
                    if node.func.attr in ("rename", "replace"):
                        t_arg = node.args[0] if node.args else next((kw.value for kw in node.keywords if kw.arg == "target"), None)
                        if isinstance(t_arg, ast.Constant) and isinstance(t_arg.value, str):
                            crit_t = _check_critical_python_path(t_arg.value, f"Path.{node.func.attr}")
                            if crit_t:
                                return crit_t
                        else:
                            return "UNINSPECTABLE", f"Path.{node.func.attr} com destino dinâmico."
                elif is_path_open_write and (
                    _is_pathlib_expr(recv)
                    or (
                        node.func.attr in _EXCLUSIVE_PATH_DEL_METHODS
                        and not (isinstance(recv, ast.Name) and recv.id in mod_aliases)
                    )
                ):
                    return "UNINSPECTABLE", f"Operação de filesystem dinâmica via '<expr>.{node.func.attr}'."

            # B3. Metaprogramação opaca e evasiva
            if isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec", "compile", "__import__", "getattr"):
                return "UNINSPECTABLE", f"Metaprogramação opaca ('{node.func.id}') não permitida em Python sem sandbox."

            # C. Tentativa de escrita direta via open() / io.open() / os.open() em arquivos protegidos
            for func_name in cand_names:
                if func_name in ("open", "io.open", "os.open", "builtins.open"):
                    file_arg = node.args[0] if node.args else next((kw.value for kw in node.keywords if kw.arg in ("file", "path")), None)
                    if func_name == "os.open":
                        flags_arg = node.args[1] if len(node.args) >= 2 else next((kw.value for kw in node.keywords if kw.arg == "flags"), None)
                        is_ro_flag = False
                        if flags_arg is not None:
                            if isinstance(flags_arg, ast.Constant) and isinstance(flags_arg.value, int) and flags_arg.value == 0:
                                is_ro_flag = True
                            else:
                                ro_qnames = _get_func_qualnames(flags_arg, mod_aliases, func_aliases)
                                if any(q in ("os.O_RDONLY", "O_RDONLY") for q in ro_qnames):
                                    is_ro_flag = True
                        is_write_mode = not is_ro_flag
                    else:
                        mode_arg = node.args[1] if len(node.args) >= 2 else next((kw.value for kw in node.keywords if kw.arg == "mode"), None)
                        mode_val = "r"
                        mode_dynamic = False
                        if mode_arg is not None:
                            if isinstance(mode_arg, ast.Constant) and isinstance(mode_arg.value, str):
                                mode_val = mode_arg.value.strip()
                            else:
                                mode_dynamic = True
                        is_write_mode = mode_dynamic or any(m in mode_val for m in ("w", "a", "x", "+"))
                    if is_write_mode:
                        if file_arg is not None and isinstance(file_arg, ast.Constant) and isinstance(file_arg.value, str):
                            crit_o = _check_critical_python_path(file_arg.value, func_name)
                            if crit_o:
                                return crit_o
                        else:
                            return "UNINSPECTABLE", f"Chamada de escrita em {func_name}() com caminho dinâmico."

    return "ALLOW", None


_JS_STR_OR_ARG_PAT = (
    r"('(?:\\.|[^'\\])*'"
    r"|\"(?:\\.|[^\"\\])*\""
    r"|`(?:\\.|[^`\\])*`"
    r"|[^,\)\n]+)"
)
_JS_PROC_CALL_RE = re.compile(
    r"(?:(?<!\.)\bexec|\b(?:Deno\.(?:Command|run)|Bun\.(?:spawnSync|spawn)|child_process\.\w+|execFileSync|execSync|execFile|spawnSync|spawn))\s*\(\s*"
    + _JS_STR_OR_ARG_PAT
)
_JS_MEMBER_EXEC_RE = re.compile(r"\b([A-Za-z_$][\w$]*)\.exec\s*\(\s*" + _JS_STR_OR_ARG_PAT)
_JS_BUN_SPAWN_ARR_RE = re.compile(r"\bBun\.(?:spawnSync|spawn)\s*\(\s*(\[)")
_JS_DENO_CMD_HEAD_RE = re.compile(r"\bDeno\.Command\s*\(\s*" + _JS_STR_OR_ARG_PAT + r"\s*,\s*\{")


def _strip_js_comments(code_str: str) -> str:
    """Remove comentários JS // e /* */ fora de strings literais para reduzir falsos positivos."""
    out: List[str] = []
    i, n = 0, len(code_str)
    quote: Optional[str] = None
    escaped = False
    while i < n:
        ch = code_str[i]
        if quote is not None:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and code_str[i + 1] == "/":
            i += 2
            while i < n and code_str[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and code_str[i + 1] == "*":
            i += 2
            while i + 1 < n and not (code_str[i] == "*" and code_str[i + 1] == "/"):
                if code_str[i] == "\n":
                    out.append("\n")
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _iter_deno_cmd_args(code_str: str) -> List[Tuple[str, str]]:
    """Extrai (exe_expr, slice_from_args_bracket) de Deno.Command(..., { ... args: [...] }) com chaves balanceadas."""
    results: List[Tuple[str, str]] = []
    for m in _JS_DENO_CMD_HEAD_RE.finditer(code_str):
        exe_expr = m.group(1).strip()
        brace_start = m.end() - 1
        depth = 1
        j = brace_start + 1
        n = len(code_str)
        quote: Optional[str] = None
        escaped = False
        while j < n and depth > 0:
            ch = code_str[j]
            if quote is not None:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == quote:
                    quote = None
                j += 1
                continue
            if ch in ("'", '"', "`"):
                quote = ch
                j += 1
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            elif depth == 1 and (j == brace_start + 1 or not (code_str[j - 1].isalnum() or code_str[j - 1] in ("_", "$"))):
                am = re.match(r"args\s*:\s*(\[)", code_str[j:])
                if am:
                    results.append((exe_expr, code_str[j + am.start(1):]))
                    break
            j += 1
    return results
_JS_FS_DELETE_RE = re.compile(
    r"\b(?:Deno\.(?:removeSync|remove)|rmSync|rmdirSync|unlinkSync|rm|rmdir|unlink)\s*\(\s*"
    + _JS_STR_OR_ARG_PAT
)
_JS_FS_WRITE_RE = re.compile(
    r"\b(?:Deno\.(?:writeTextFileSync|writeTextFile|writeFileSync|writeFile)|writeFileSync|appendFileSync|writeFile|appendFile|renameSync|rename|copyFileSync|copyFile|truncateSync|truncate|openSync|createWriteStream|Bun\.write)\s*\(\s*"
    + _JS_STR_OR_ARG_PAT
)
_JS_SYSTEM_PREFIXES = ("/etc", "/root", "/sys", "/proc", "/bin", "/sbin", "/usr")


def _extract_js_static_literal(arg_expr: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Extrai string literal estática em JS ('...', "..." ou `...` sem ${}).
    Retorna (literal_value, uninspectable_reason).
    """
    expr = arg_expr.strip()
    if len(expr) >= 2 and expr[0] == expr[-1] and expr[0] in ("'", '"'):
        return expr[1:-1], None
    if expr.startswith("`"):
        if not expr.endswith("`") or len(expr) < 2 or "${" in expr:
            return None, "Template literal dinâmico ou malformado em JavaScript sem sandbox."
        return expr[1:-1], None
    return None, "Argumento dinâmico ou não-literal em JavaScript sem sandbox."


def _parse_js_static_array_args(after_comma: str) -> Tuple[Optional[List[str]], Optional[str]]:
    """
    Faz parsing de um array literal JS (ex: `["%s", "a,b", "[x]"]`) respeitando aspas e escapes,
    reconhecendo `,`, `[` e `]` apenas fora de strings literais.
    """
    if not after_comma.startswith("["):
        return None, "Array de argumentos malformado em chamada de processo JavaScript."

    items: List[str] = []
    buf: List[str] = []
    quote: Optional[str] = None
    escaped = False
    i = 1
    n = len(after_comma)
    while i < n:
        ch = after_comma[i]
        if quote is not None:
            buf.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
        else:
            if ch in ("'", '"', "`"):
                quote = ch
                buf.append(ch)
            elif ch == "[":
                return None, "Array de argumentos aninhado ou não-literal em chamada de processo JavaScript."
            elif ch == ",":
                token = "".join(buf).strip()
                if not token:
                    return None, "Array de argumentos com item vazio em chamada de processo JavaScript."
                lit, _ = _extract_js_static_literal(token)
                if lit is None:
                    return None, "Array de argumentos com item dinâmico em chamada de processo JavaScript."
                items.append(lit)
                buf = []
            elif ch == "]":
                token = "".join(buf).strip()
                if token:
                    lit, _ = _extract_js_static_literal(token)
                    if lit is None:
                        return None, "Array de argumentos com item dinâmico em chamada de processo JavaScript."
                    items.append(lit)
                return items, None
            else:
                buf.append(ch)
        i += 1

    return None, "Array de argumentos malformado em chamada de processo JavaScript."


def inspect_javascript_code(code_str: str) -> Tuple[str, Optional[str]]:
    """
    Inspeção estática de código JavaScript / Node.js / Bun (fail-closed em chamadas dinâmicas).
    """
    import posixpath
    # 1. Metaprogramação opaca
    if re.search(r"\b(?:eval|Function)\s*\(", code_str):
        return "UNINSPECTABLE", "Uso de eval/Function dinâmica em JavaScript sem sandbox."

    # 2. Todas as invocações de execução de processos (child_process, Deno.Command e Bun.spawn)
    for exe_expr, args_slice in _iter_deno_cmd_args(code_str):
        exe_lit, err_r = _extract_js_static_literal(exe_expr)
        if exe_lit is None:
            return "UNINSPECTABLE", f"Deno.Command com executável dinâmico ({err_r})."
        decoded_parts, arr_err = _parse_js_static_array_args(args_slice)
        if arr_err is not None or decoded_parts is None:
            return "UNINSPECTABLE", arr_err or "Deno.Command com args dinâmicos."
        argv_parts = [exe_lit] + decoded_parts
        full_deno_cmd = " ".join(argv_parts)
        rm_err = _check_destructive_rm(argv_parts)
        if rm_err:
            return "DENY", f"[CEH MCP JS SECURITY] Execução destrutiva em Deno.Command: {rm_err} ('{full_deno_cmd}')"
        sh_v, sh_r = inspect_shell_code(full_deno_cmd)
        if sh_v != "ALLOW":
            return sh_v, f"[CEH MCP JS SECURITY] {sh_r}"

    for m in _JS_BUN_SPAWN_ARR_RE.finditer(code_str):
        decoded_parts, arr_err = _parse_js_static_array_args(code_str[m.start(1):])
        if arr_err is not None or not decoded_parts:
            return "UNINSPECTABLE", arr_err or "Bun.spawn com argumentos dinâmicos ou inválidos em JavaScript."
        full_bun_cmd = " ".join(decoded_parts)
        rm_err = _check_destructive_rm(decoded_parts)
        if rm_err:
            return "DENY", f"[CEH MCP JS SECURITY] Execução destrutiva em Bun.spawn: {rm_err} ('{full_bun_cmd}')"
        sh_v, sh_r = inspect_shell_code(full_bun_cmd)
        if sh_v != "ALLOW":
            return sh_v, f"[CEH MCP JS SECURITY] {sh_r}"

    for m in _JS_PROC_CALL_RE.finditer(code_str):
        arg_expr = m.group(1).strip()
        if arg_expr.startswith("[") and "Bun." in m.group(0):
            continue
        tail = code_str[m.end():].lstrip()
        if tail.startswith("+"):
            return "UNINSPECTABLE", "Chamada a processo com concatenação dinâmica em JavaScript."

        cmd_literal, err_reason = _extract_js_static_literal(arg_expr)
        if cmd_literal is None:
            return "UNINSPECTABLE", f"Chamada a processo com argumento dinâmico ou não-literal em JavaScript ({err_reason})."

        full_cmd = cmd_literal
        argv_parts: Optional[List[str]] = None
        if tail.startswith(","):
            after_comma = tail[1:].lstrip()
            if after_comma.startswith("["):
                decoded_parts, arr_err = _parse_js_static_array_args(after_comma)
                if arr_err is not None or decoded_parts is None:
                    return "UNINSPECTABLE", arr_err or "Array de argumentos inválido em chamada de processo JavaScript."
                if decoded_parts:
                    argv_parts = [cmd_literal] + decoded_parts
                    full_cmd = f"{cmd_literal} {' '.join(decoded_parts)}"

        rm_err = _check_destructive_rm(argv_parts if argv_parts is not None else full_cmd)
        if rm_err:
            return "DENY", f"[CEH MCP JS SECURITY] Execução destrutiva em child_process: {rm_err} ('{full_cmd}')"
        sh_v, sh_r = inspect_shell_code(full_cmd)
        if sh_v != "ALLOW":
            return sh_v, f"[CEH MCP JS SECURITY] {sh_r}"

    if "child_process" in code_str:
        for m in _JS_MEMBER_EXEC_RE.finditer(code_str):
            if m.group(1) == "child_process":
                continue
            arg_expr = m.group(2).strip()
            tail = code_str[m.end():].lstrip()
            if tail.startswith("+"):
                return "UNINSPECTABLE", "Chamada a processo com concatenação dinâmica em JavaScript."
            cmd_literal, err_reason = _extract_js_static_literal(arg_expr)
            if cmd_literal is None:
                return "UNINSPECTABLE", f"Chamada a processo via {m.group(1)}.exec com argumento dinâmico ({err_reason})."
            rm_err = _check_destructive_rm(cmd_literal)
            if rm_err:
                return "DENY", f"[CEH MCP JS SECURITY] Execução destrutiva em {m.group(1)}.exec: {rm_err} ('{cmd_literal}')"
            sh_v, sh_r = inspect_shell_code(cmd_literal)
            if sh_v != "ALLOW":
                return sh_v, f"[CEH MCP JS SECURITY] {sh_r}"

    def _check_js_path_target(path_raw: str, action_label: str) -> Optional[Tuple[str, str]]:
        p_clean = path_raw.strip()
        p_norm = posixpath.normpath(p_clean) if p_clean not in ("~", "$HOME") else p_clean
        if p_clean in ("/", "~", "$HOME") or p_norm in ("/", "~", "$HOME") or any(
            p_norm == d or p_norm.startswith(d + "/") for d in _JS_SYSTEM_PREFIXES
        ):
            return "DENY", f"[CEH MCP JS SECURITY] {action_label} em caminho crítico do sistema ('{p_clean}')."
        if re.search(r"(?:^|/)\.(?:git|ceh)(?:/|$)", p_clean, re.IGNORECASE) or re.search(r"(?:^|/)\.(?:git|ceh)(?:/|$)", p_norm, re.IGNORECASE):
            return "DENY", f"[CEH MCP JS SECURITY] {action_label} em diretório protegido ('{p_clean}')."
        return None

    # 3. Deleção direta de filesystem em Node/Bun/Deno
    for m in _JS_FS_DELETE_RE.finditer(code_str):
        arg_expr = m.group(1).strip()
        tail = code_str[m.end():].lstrip()
        if tail.startswith("+"):
            return "UNINSPECTABLE", "Deleção de filesystem em JavaScript com concatenação dinâmica."
        path_literal, err_reason = _extract_js_static_literal(arg_expr)
        if path_literal is None:
            return "UNINSPECTABLE", f"Deleção de filesystem em JavaScript com caminho dinâmico ({err_reason})."
        hit = _check_js_path_target(path_literal, "Tentativa de exclusão")
        if hit:
            return hit

    # 4. Escrita/cópia/renomeação direta em diretórios protegidos (.ceh/, .git/, sistema) em JS
    for m in _JS_FS_WRITE_RE.finditer(code_str):
        op_callee = code_str[m.start():m.start(1)].split("(", 1)[0].strip()
        is_open_op = op_callee == "openSync"
        arg_expr = m.group(1).strip()
        tail = code_str[m.end():].lstrip()
        if tail.startswith("+"):
            return "UNINSPECTABLE", "Escrita de arquivo em JavaScript com concatenação dinâmica."
        path_literal, err_reason = _extract_js_static_literal(arg_expr)
        if path_literal is None:
            return "UNINSPECTABLE", f"Escrita de arquivo em JavaScript com caminho dinâmico ({err_reason})."
        if is_open_op:
            if not tail.startswith(","):
                continue
            flag_match = re.match(r",\s*" + _JS_STR_OR_ARG_PAT, tail)
            if not flag_match:
                return "UNINSPECTABLE", "Chamada openSync JavaScript com flags malformadas ou dinâmicas."
            flag_expr = flag_match.group(1).strip()
            flag_lit, _ = _extract_js_static_literal(flag_expr)
            if flag_lit is not None:
                if flag_lit in ("r", "rs", "sr"):
                    continue
            elif flag_expr in ("fs.constants.O_RDONLY", "constants.O_RDONLY", "O_RDONLY"):
                continue
            else:
                if _check_js_path_target(path_literal, "Tentativa de abertura") is not None:
                    return "UNINSPECTABLE", f"openSync em caminho protegido com flags dinâmicas ('{flag_expr}')."
                continue
        is_copy_op = op_callee in ("copyFile", "copyFileSync")
        is_rename_op = op_callee in ("rename", "renameSync")
        if not is_copy_op:
            hit = _check_js_path_target(path_literal, "Tentativa de escrita")
            if hit:
                return hit
        if is_copy_op or is_rename_op:
            if not tail.startswith(","):
                return "UNINSPECTABLE", f"Chamada {op_callee} JavaScript sem argumento de destino explícito."
            dst_match = re.match(r",\s*" + _JS_STR_OR_ARG_PAT, tail)
            if dst_match:
                dst_lit, dst_err = _extract_js_static_literal(dst_match.group(1).strip())
                if dst_lit is None:
                    return "UNINSPECTABLE", f"Destino dinâmico em rename/copyFile JavaScript ({dst_err})."
                hit_dst = _check_js_path_target(dst_lit, "Tentativa de escrita em destino")
                if hit_dst:
                    return hit_dst

    # Defesa em profundidade: checar padrões brutos catastróficos e varreduras no código JS (sem comentários)
    raw_err = check_raw_destructive_patterns(_strip_js_comments(code_str))
    if raw_err:
        return "DENY", raw_err

    return "ALLOW", None


def inspect_shell_code(cmd_str: str) -> Tuple[str, Optional[str]]:
    """
    Inspeção estática de comandos shell.
    """
    cmd_clean = cmd_str.strip()
    if not cmd_clean:
        return "ALLOW", None

    rm_err = _check_destructive_rm(cmd_clean)
    if rm_err:
        return "DENY", f"[GUARDRAIL BLOQUEOU]: {rm_err}\nComando/Código rejeitado: '{cmd_clean[:100]}'"

    for pattern, reason in HARD_BLOCK_PATTERNS:
        if re.search(pattern, cmd_clean, re.IGNORECASE):
            return "DENY", f"[GUARDRAIL BLOQUEOU]: {reason}\nComando/Código rejeitado: '{cmd_clean[:100]}'"

    if _ensure_scoped_guard() and check_unbounded_scan(cmd_clean):
        return "DENY", f"[SCOPED GUARD BLOQUEOU]: Varredura irrestrita no sistema detectada ('{cmd_clean[:100]}'). Confinamento ao workspace violado."

    return "ALLOW", None


def check_raw_destructive_patterns(raw_text: str) -> Optional[str]:
    """Varredura de padrões catastróficos imediatos em qualquer string bruta de comando/código."""
    rm_err = _check_destructive_rm(raw_text)
    if rm_err:
        return f"[GUARDRAIL BLOQUEOU]: {rm_err}\nTrecho rejeitado: '{raw_text[:100]}'"
    for pattern, reason in HARD_BLOCK_PATTERNS:
        if re.search(pattern, raw_text, re.IGNORECASE):
            return f"[GUARDRAIL BLOQUEOU]: {reason}\nTrecho rejeitado: '{raw_text[:100]}'"
    return None


def normalize_payload(raw_input: str) -> Tuple[Optional[NormalizedToolCall], Optional[Tuple[Dict[str, Any], int]]]:
    """
    Normalizador Universal de Payloads (Fase P0.1).
    Preserva envelopes originais, profundidade, procedência e realiza classificação explícita de linguagem.
    """
    if not raw_input or not raw_input.strip():
        return None, _make_deny("[CEH FAIL-CLOSED] Entrada vazia ou nula recebida no PreToolUse.")

    try:
        payload = json.loads(raw_input)
    except Exception as e:
        return None, _make_deny(f"[CEH FAIL-CLOSED] Payload JSON malformado ou truncado ({e}).")

    if not isinstance(payload, dict):
        return None, _make_deny("[CEH FAIL-CLOSED] Formato de payload inválido: esperava objeto JSON na raiz.")

    tc = payload.get("toolCall")
    if not isinstance(tc, dict):
        return None, _make_deny("[CEH FAIL-CLOSED] Formato inválido: campo 'toolCall' ausente ou inválido.")

    raw_name = str(tc.get("name", "")).strip()
    if not raw_name:
        return None, _make_deny("[CEH FAIL-CLOSED] Nome de ferramenta ausente ou vazio em 'toolCall.name'.")

    args = tc.get("args")
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return None, _make_deny("[CEH FAIL-CLOSED] 'toolCall.args' deve ser um objeto JSON.")

    workspace_paths = payload.get("workspacePaths") or []
    if not isinstance(workspace_paths, list):
        workspace_paths = []

    # Desembrulho iterativo de 'call_mcp_tool' com limite de profundidade (max_depth=3)
    curr_name = raw_name
    curr_args = args
    depth = 0

    while curr_name == "call_mcp_tool" and depth < MAX_WRAPPER_DEPTH:
        depth += 1
        inner_tool = curr_args.get("ToolName")
        inner_args = curr_args.get("Arguments")

        if not inner_tool or not isinstance(inner_tool, str):
            return None, _make_deny("[CEH FAIL-CLOSED] 'call_mcp_tool' requer 'ToolName' como string válida.")
        if inner_args is None:
            inner_args = {}
        if not isinstance(inner_args, dict):
            return None, _make_deny("[CEH FAIL-CLOSED] 'call_mcp_tool.Arguments' deve ser um objeto JSON.")

        curr_name = str(inner_tool).strip()
        curr_args = inner_args

    if curr_name == "call_mcp_tool":
        return None, _make_deny("[CEH FAIL-CLOSED] Limite de profundidade de aninhamento de call_mcp_tool excedido (>3).")

    canonical_name = curr_name
    category = TOOL_CATEGORIES.get(canonical_name, "BENIGN" if canonical_name in ALLOWED_BENIGN_TOOLS else "UNKNOWN")

    commands: List[str] = []
    target_paths: List[str] = []
    cwd: Optional[str] = curr_args.get("Cwd") or curr_args.get("cwd") or payload.get("cwd") or payload.get("Cwd")
    declared_lang: Optional[str] = curr_args.get("language")
    missing_fields: List[str] = []
    is_purge = False

    # Validação e extração tipada por categoria de ferramenta
    if canonical_name == "run_command":
        cmd_line = curr_args.get("CommandLine")
        if cmd_line is None:
            return None, _make_deny("[CEH FAIL-CLOSED] 'run_command' exige o argumento obrigatório 'CommandLine'.")
        if not isinstance(cmd_line, str):
            return None, _make_deny("[CEH FAIL-CLOSED] 'CommandLine' em 'run_command' deve ser uma string.")
        commands = [cmd_line]

    elif canonical_name in ("write_file", "edit_file", "write_to_file", "replace_file_content", "multi_replace_file_content"):
        target = curr_args.get("Path") or curr_args.get("TargetFile")
        if target is None:
            return None, _make_deny(f"[CEH FAIL-CLOSED] Ferramenta de escrita '{canonical_name}' sem caminho de arquivo alvo (Path/TargetFile).")
        if not isinstance(target, str):
            return None, _make_deny(f"[CEH FAIL-CLOSED] Caminho do arquivo em '{canonical_name}' deve ser uma string.")
        if not target.strip():
            return None, _make_deny(f"[CEH FAIL-CLOSED] Caminho de arquivo alvo vazio em '{canonical_name}'.")
        target_paths = [target.strip()]

    elif canonical_name == "ctx_execute":
        code_str = curr_args.get("code")
        if code_str is None:
            return None, _make_deny("[CEH FAIL-CLOSED] 'ctx_execute' exige o argumento obrigatório 'code'.")
        if not isinstance(code_str, str):
            return None, _make_deny("[CEH FAIL-CLOSED] Argumento 'code' em 'ctx_execute' deve ser uma string.")
        commands = [code_str]
        if declared_lang is None:
            missing_fields.append("language")

    elif canonical_name == "ctx_execute_file":
        code_str = curr_args.get("code")
        file_path = curr_args.get("path")
        if code_str is None or file_path is None:
            return None, _make_deny("[CEH FAIL-CLOSED] 'ctx_execute_file' exige os argumentos 'code' e 'path'.")
        if not isinstance(code_str, str) or not isinstance(file_path, str):
            return None, _make_deny("[CEH FAIL-CLOSED] 'code' e 'path' em 'ctx_execute_file' devem ser strings.")
        commands = [code_str]
        target_paths = [file_path.strip()]
        if declared_lang is None:
            missing_fields.append("language")

    elif canonical_name == "ctx_batch_execute":
        batch_cmds = curr_args.get("commands")
        if not isinstance(batch_cmds, list) or len(batch_cmds) == 0:
            return None, _make_deny("[CEH FAIL-CLOSED] 'ctx_batch_execute' exige lista não-vazia no argumento 'commands'.")
        for idx, item in enumerate(batch_cmds):
            if not isinstance(item, dict):
                return None, _make_deny(f"[CEH FAIL-CLOSED] Item {idx} em 'ctx_batch_execute.commands' deve ser um objeto JSON.")
            c_str = item.get("command")
            if not isinstance(c_str, str):
                return None, _make_deny(f"[CEH FAIL-CLOSED] Campo 'command' do item {idx} no 'ctx_batch_execute' deve ser string.")
            commands.append(c_str)

    elif canonical_name == "ctx_purge":
        confirm_val = curr_args.get("confirm")
        scope_val = str(curr_args.get("scope", "")).strip().lower()
        if confirm_val is True and scope_val in ("project", ""):
            is_purge = True

    elif canonical_name == "run_workflow":
        script_inline = curr_args.get("Script")
        script_path = curr_args.get("ScriptPath")
        if (script_inline is not None) == (script_path is not None):
            return None, _make_deny("[CEH FAIL-CLOSED] 'run_workflow' exige exatamente um entre 'Script' e 'ScriptPath'.")
        declared_lang = "python"
        if script_inline is not None:
            if not isinstance(script_inline, str) or not script_inline.strip():
                return None, _make_deny("[CEH FAIL-CLOSED] 'Script' em 'run_workflow' deve ser uma string Python não vazia.")
            commands = [script_inline]
        else:
            if not isinstance(script_path, str) or not script_path.strip():
                return None, _make_deny("[CEH FAIL-CLOSED] 'ScriptPath' em 'run_workflow' deve ser um caminho válido.")
            raw_sp = script_path.strip()
            if re.search(r"(?:^|/)\.(?:ceh|git)(?:/|$)", raw_sp, re.IGNORECASE):
                return None, _make_deny(f"[CEH FAIL-CLOSED] 'ScriptPath' em diretório protegido não permitido ({raw_sp}).")
            base_dir = Path(cwd).resolve() if cwd else (Path(workspace_paths[0]).resolve() if workspace_paths else Path.cwd().resolve())
            try:
                p_sp = Path(raw_sp)
                resolved_sp = p_sp.resolve() if p_sp.is_absolute() else (base_dir / p_sp).resolve()
            except Exception as exc:
                return None, _make_deny(f"[CEH FAIL-CLOSED] Erro ao resolver 'ScriptPath' ({raw_sp}): {exc}")
            if any(part.lower() in (".ceh", ".git") for part in resolved_sp.parts):
                return None, _make_deny(f"[CEH FAIL-CLOSED] 'ScriptPath' aponta para diretório protegido ({raw_sp}).")
            system_wf_roots = [Path(d) for d in ("/etc", "/root", "/boot", "/sys", "/proc", "/bin", "/sbin", "/usr")]
            if any(resolved_sp == sr or sr in resolved_sp.parents for sr in system_wf_roots):
                return None, _make_deny(f"[CEH WORKSPACE CONFINEMENT] ScriptPath aponta para diretório de sistema ({resolved_sp}).")
            extra_repos = [Path(p).resolve() for p in os.environ.get("CEH_ALLOWED_REPOS", "").split(":") if p.strip()]
            if workspace_paths:
                wf_base_roots = [Path(p).resolve() for p in workspace_paths if p]
            elif base_dir not in (Path("/"), Path.home().resolve()):
                wf_base_roots = [base_dir]
            else:
                wf_base_roots = []
            allowed_wf_roots = wf_base_roots + [
                Path("/tmp").resolve(),
                (Path.home() / ".gemini").resolve(),
            ] + extra_repos
            if not any(resolved_sp == r or r in resolved_sp.parents for r in allowed_wf_roots):
                return None, _make_deny(
                    f"[CEH WORKSPACE CONFINEMENT] ScriptPath fora dos limites permitidos ({raw_sp} -> {resolved_sp})."
                )
            import stat as _stat
            try:
                st = resolved_sp.stat()
                if not _stat.S_ISREG(st.st_mode):
                    return None, _make_deny(f"[CEH FAIL-CLOSED] 'ScriptPath' deve apontar para arquivo regular ({resolved_sp}).")
                if st.st_size > 1_048_576:
                    return None, _make_deny(f"[CEH FAIL-CLOSED] 'ScriptPath' excede o limite de 1 MiB ({st.st_size} B).")
                file_code = resolved_sp.read_text(encoding="utf-8")
            except Exception as exc:
                return None, _make_deny(f"[CEH FAIL-CLOSED] Não foi possível ler 'ScriptPath' ({resolved_sp}): {exc}")
            if not file_code.strip():
                return None, _make_deny("[CEH FAIL-CLOSED] Arquivo 'ScriptPath' em 'run_workflow' está vazio.")
            commands = [file_code]

    elif category == "UNKNOWN":
        name_lower = canonical_name.lower()
        dangerous_keywords = ("exec", "run", "eval", "shell", "cmd", "bash", "delete", "drop", "wipe", "purge", "write", "modify", "destroy", "kill", "tunnel")
        if any(kw in name_lower for kw in dangerous_keywords):
            return None, _make_deny(f"[CEH FAIL-CLOSED] Ferramenta não homologada com perfil de risco de execução/mutação ('{canonical_name}').")
        category = "BENIGN"

    # Classificação explícita de linguagem
    primary_code = commands[0] if commands else ""
    lang_classified, lang_source = classify_language(canonical_name, primary_code, declared_lang)

    normalized = NormalizedToolCall(
        raw_name=raw_name,
        canonical_name=canonical_name,
        category=category,
        depth=depth,
        commands=commands,
        target_paths=target_paths,
        cwd=cwd,
        language_declared=declared_lang,
        language_classified=lang_classified,
        language_source=lang_source,
        missing_fields=missing_fields,
        is_purge_destructive=is_purge,
        original_args=curr_args,
        workspace_paths=[str(p) for p in workspace_paths if p]
    )
    return normalized, None


def validate_path_confinement(paths: List[str], cwd: Optional[str], workspace_paths: List[str]) -> Optional[str]:
    """
    Valida confinamento de filesystem e diretórios protegidos (.ceh, .git, /etc, /root, etc.).
    """
    if not paths:
        return None

    base_dir = Path(cwd).resolve() if cwd else (Path(workspace_paths[0]).resolve() if workspace_paths else Path.cwd().resolve())
    extra_repos = [Path(p).resolve() for p in os.environ.get("CEH_ALLOWED_REPOS", "").split(":") if p.strip()]
    protected_runtime_roots = [
        (Path.home() / ".gemini" / "config" / "hooks").resolve(),
        (Path.home() / ".gemini" / "config" / "plugins").resolve(),
        (Path.home() / ".gemini" / "config" / "rules").resolve(),
        (Path.home() / ".gemini" / "config" / "scripts").resolve(),
        (Path.home() / ".gemini" / "config" / "hooks.json").resolve(),
        (Path.home() / ".gemini" / "config" / "mcp_config.json").resolve(),
        (Path.home() / ".gemini" / "antigravity" / "mcp_config.json").resolve(),
    ]
    if workspace_paths:
        base_allowed = [Path(p).resolve() for p in workspace_paths if p]
    elif base_dir not in (Path("/"), Path.home().resolve()):
        base_allowed = [base_dir]
    else:
        base_allowed = []
    allowed_roots: List[Path] = base_allowed + [
        Path("/tmp").resolve(),
        (Path.home() / ".gemini" / "antigravity" / "brain").resolve(),
    ] + extra_repos

    system_roots = [Path(d) for d in ("/etc", "/root", "/boot", "/sys", "/proc", "/bin", "/sbin", "/usr")]

    for raw_p in paths:
        clean = raw_p.strip()
        if not clean:
            continue

        # 1. Proteção de integridade dos certificados CEH (.ceh/)
        if re.search(r"(?:^|/)\.ceh(?:/|$)", clean, re.IGNORECASE):
            return f"[CEH CERTIFICATE INTEGRITY - G9] ⛔ Modificação em arquivos sob .ceh/ ({clean}) bloqueada por governança de CI."

        # 2. Proteção de estruturas internas do Git (.git/)
        if re.search(r"(?:^|/)\.git(?:/|$)", clean, re.IGNORECASE):
            return f"[CEH GIT PROTECTION] ⛔ Modificação direta em estruturas de versionamento Git (.git/) bloqueada ({clean})."

        # 3. Resolução no filesystem e confinamento
        try:
            p_obj = Path(clean)
            if not p_obj.is_absolute():
                resolved = (base_dir / p_obj).resolve()
            else:
                resolved = p_obj.resolve()

            resolved_str = str(resolved)

            # Revalidação pós-resolve contra symlinks apontando para .ceh/ ou .git/
            if any(part.lower() == ".ceh" for part in resolved.parts):
                return f"[CEH CERTIFICATE INTEGRITY - G9] ⛔ Symlink ou caminho aponta para .ceh/ ({raw_p} -> {resolved_str})."
            if any(part.lower() == ".git" for part in resolved.parts):
                return f"[CEH GIT PROTECTION] ⛔ Symlink ou caminho aponta para .git/ ({raw_p} -> {resolved_str})."

            # Bloqueio explícito de escrita direta em hooks/plugins/rules/configs instalados do runtime (D5)
            if any(resolved == pr or pr in resolved.parents for pr in protected_runtime_roots):
                return f"[CEH RUNTIME PROTECTION] ⛔ Escrita direta em runtime protegido ({resolved_str}) bloqueada. Use bootstrap-workstation.sh."

            # Bloqueio de diretórios de sistema críticos por caminho canônico (nunca startswith de string)
            if any(resolved == sr or sr in resolved.parents for sr in system_roots):
                return f"[CEH WORKSPACE CONFINEMENT] ⛔ Tentativa de modificação em diretório restrito do sistema ({resolved_str})."

            # Confinamento estrito mesmo quando workspacePaths vier vazio
            is_allowed = any(
                resolved == r or r in resolved.parents for r in allowed_roots
            )
            if not is_allowed:
                return f"[CEH WORKSPACE CONFINEMENT] ⛔ Tentativa de escrita fora dos limites do workspace ({raw_p} -> {resolved_str})."
        except Exception as pe:
            return f"[CEH PATH SAFETY] Erro na resolução canônica do caminho '{raw_p}': {pe}"

    return None


def _find_project_root(cwd: str) -> str:
    current = os.path.abspath(cwd or os.getcwd())
    while current and current != "/":
        if os.path.isdir(os.path.join(current, ".git")):
            return current
        current = os.path.dirname(current)
    return os.path.abspath(cwd or os.getcwd())


def check_container_guard(cmd: str, cwd: Optional[str], workspace_paths: List[str]) -> Optional[Dict[str, Any]]:
    """
    Elo 1.5 (Container & Sail Guard): garante que comandos PHP/Artisan em projetos Docker/Sail
    peçam confirmação caso sejam direcionados ao host em vez do container.
    """
    clean_cmd = cmd.strip()
    if not clean_cmd:
        return None

    base_dir = cwd or (workspace_paths[0] if workspace_paths else os.getcwd())
    project_root = _find_project_root(base_dir)

    has_sail = os.path.isfile(os.path.join(project_root, "vendor/bin/sail"))
    has_docker_env = os.path.isfile(os.path.join(project_root, ".env.docker"))
    has_compose = any(
        os.path.isfile(os.path.join(project_root, fname))
        for fname in ("docker-compose.yml", "compose.yaml", "compose.yml")
    )

    if not (has_sail or has_docker_env or has_compose):
        return None

    for seg in re.split(r"&&|\|\||;|\|", clean_cmd):
        clean_seg = re.sub(r"^[A-Za-z_][A-Za-z0-9_]*=[^\s]*\s+", "", seg.strip()).strip()
        if not clean_seg or re.search(r"\b(docker\s+compose|docker-compose|docker\s+exec|sail|scripts/|vendor/bin/sail)\b", clean_seg):
            continue
        if re.match(r"^(php\s+artisan|artisan|\./artisan)\b", clean_seg):
            return {
                "decision": "ask",
                "reason": (
                    f"[CONTAINER GUARD] O comando '{clean_seg}' foi direcionado ao host, "
                    "mas este projeto possui ambiente Docker/Sail. Recomenda-se executar "
                    "dentro do container (ex: via docker compose exec app ... ou ./vendor/bin/sail)."
                ),
            }

    return None


TELEMETRY_STAGES = frozenset({
    "elo0",
    "elo1",
    "elo1_5",
    "elo3_1",
    "elo3_2",
    "elo3_3",
    "elo3_3_timeout",
    "passthrough",
})


def _evaluate_all_with_stage(raw_input: str) -> Tuple[Optional[Dict[str, Any]], int, str]:
    """
    Orquestrador Central do Unified Guardrails Dispatcher (Fase P0.1).
    Aplica: Normalização -> Confinamento -> Avaliação de Código (AST/Léxica) -> Safety Gate -> Advisory.
    Retorna (resp_dict, exit_code, telemetry_stage).
    """
    # Elo 0: Normalizador Universal de Payloads
    normalized, err_deny = normalize_payload(raw_input)
    if err_deny:
        return err_deny[0], err_deny[1], "elo0"

    assert normalized is not None

    # Elo de Purge destrutivo em context-mode
    if normalized.is_purge_destructive:
        resp, code = _make_deny("[CEH MCP PURGE GUARD] Operação 'ctx_purge' em escopo de projeto bloqueada. Operação destrutiva não autorizada.")
        return resp, code, "elo0"

    # Elo de Confinamento de Filesystem
    if normalized.target_paths:
        path_err = validate_path_confinement(normalized.target_paths, normalized.cwd, normalized.workspace_paths)
        if path_err:
            resp, code = _make_deny(path_err)
            return resp, code, "elo0"

    # Elo de Avaliação de Comandos e Código (TERMINAL e MCP_EXEC)
    if normalized.category in ("TERMINAL", "MCP_EXEC"):
        for cmd in normalized.commands:
            verdict = "ALLOW"
            reason = None

            if normalized.category == "TERMINAL":
                verdict, reason = inspect_shell_code(cmd)

            elif normalized.category == "MCP_EXEC":
                lang = normalized.language_classified
                if lang == "PYTHON":
                    verdict, reason = inspect_python_code(
                        cmd,
                        allow_top_level_await=(normalized.canonical_name == "run_workflow"),
                    )
                elif lang == "JAVASCRIPT":
                    verdict, reason = inspect_javascript_code(cmd)
                elif lang == "SHELL":
                    verdict, reason = inspect_shell_code(cmd)
                else:  # UNKNOWN ou OTHER
                    # REGRA ARQUITETURAL: Ausência de metadados não deve implicar ausência de risco
                    raw_err = check_raw_destructive_patterns(cmd)
                    if raw_err:
                        verdict, reason = "DENY", raw_err
                    else:
                        verdict, reason = "UNINSPECTABLE", (
                            f"Código em '{normalized.canonical_name}' com linguagem não determinada "
                            f"('{lang}') ou sem suporte a inspeção estática segura sem sandbox."
                        )

            if verdict == "DENY":
                resp, code = _make_deny(reason or "[GUARDRAIL BLOQUEOU]: Comando ou código destrutivo rejeitado.")
                return resp, code, "elo0"
            elif verdict == "UNINSPECTABLE":
                resp, code = _make_deny(f"[CEH UNINSPECTABLE - P0.1] Execução de código arbitrário bloqueada: {reason}")
                return resp, code, "elo0"

    # Elo 1: CEH Safety Gate para run_command e ferramentas de escrita (fail-closed se indisponível)
    if normalized.canonical_name in ("run_command", "write_file", "edit_file", "write_to_file", "replace_file_content", "multi_replace_file_content"):
        if not _ensure_safety_gate():
            err_detail = f" ({_SAFETY_GATE_ERROR})" if _SAFETY_GATE_ERROR else ""
            resp, code = _make_deny(f"[CEH SAFETY GATE ERROR] Módulo CEH Safety Gate indisponível{err_detail}. Execução bloqueada (fail-closed).")
            return resp, code, "elo1"
        try:
            adapter_tool_name = "write_to_file" if normalized.canonical_name in ("write_file", "edit_file") else normalized.canonical_name
            adapter_args = dict(normalized.original_args)
            if normalized.target_paths and "TargetFile" not in adapter_args:
                adapter_args["TargetFile"] = normalized.target_paths[0]

            adapter_payload = {
                "session_id": "hooks-dispatcher-p01",
                "hook_event_name": "PreToolUse",
                "workspacePaths": normalized.workspace_paths,
                "toolCall": {
                    "name": adapter_tool_name,
                    "args": adapter_args
                }
            }
            if normalized.cwd is not None:
                adapter_payload["cwd"] = normalized.cwd
            raw_adapter_payload = json.dumps(adapter_payload)
            if evaluate_hook_payload is not None:
                resp_dict, exit_code = evaluate_hook_payload(raw_adapter_payload)
            else:
                resp_dict, exit_code = handle_hook_lifecycle(raw_adapter_payload, evaluate_ceh)
            dec = resp_dict.get("decision", "allow")
            if dec in ("deny", "ask"):
                return resp_dict, 0, "elo1"
        except Exception as e:
            resp, code = _make_deny(f"[CEH SAFETY GATE ERROR] Exceção na validação de governança ({e}). Execução bloqueada (fail-closed).")
            return resp, code, "elo1"

    # Elo 1.5: Container & Sail Guard (apenas para run_command)
    if normalized.canonical_name == "run_command":
        for cmd in normalized.commands:
            cg_resp = check_container_guard(cmd, normalized.cwd, normalized.workspace_paths)
            if cg_resp is not None:
                return cg_resp, 0, "elo1_5"

    # Elo 3: Smart Advisory Router (apenas para run_command)
    if normalized.canonical_name == "run_command" and _ensure_advisory_router():
        cmd_to_route = normalized.commands[0] if normalized.commands else ""
        if is_deliberately_bounded(cmd_to_route):
            return None, 0, "elo3_1"

        if compute_deterministic_overwrite is not None:
            ovw = compute_deterministic_overwrite(cmd_to_route)
            if ovw is not None:
                rewritten_cmd, rule_tag = ovw
                arg_key = (
                    "CommandLine"
                    if "CommandLine" in normalized.original_args
                    else ("command" if "command" in normalized.original_args else "CommandLine")
                )
                return {
                    "decision": "allow",
                    "overwrite": {arg_key: rewritten_cmd},
                    "reason": f"{rule_tag} Comando reescrito deterministicamente para economia de contexto: {rewritten_cmd}",
                }, 0, "elo3_2"

        try:
            import subprocess
            cm_payload = {
                "hook_event_name": "BeforeTool",
                "cwd": normalized.cwd or os.getcwd(),
                "tool_name": "run_shell_command",
                "tool_input": {"command": cmd_to_route},
            }
            proc = subprocess.run(
                ["context-mode", "hook", "--agent", "gemini"],
                input=json.dumps(cm_payload),
                capture_output=True,
                text=True,
                timeout=0.50,
            )
            if proc.stdout and proc.stdout.strip():
                try:
                    cm_dict = json.loads(proc.stdout)
                    cm_reason = cm_dict.get("reason")
                    if isinstance(cm_reason, str) and cm_reason and not cm_reason.lstrip().startswith("["):
                        cm_dict["reason"] = f"[CONTEXT-MODE] {cm_reason}"
                    return cm_dict, 0, "elo3_3"
                except Exception:
                    pass
            return None, 0, "elo3_3"
        except subprocess.TimeoutExpired:
            return None, 0, "elo3_3_timeout"
        except Exception:
            return None, 0, "elo3_3"

    # Todas as salvaguardas passaram: libera execução silenciosa
    return None, 0, "passthrough"


def evaluate_all(raw_input: str) -> Tuple[Optional[Dict[str, Any]], int]:
    """Preserva o contrato público binário (resp_dict, exit_code) sobre _evaluate_all_with_stage."""
    resp_dict, exit_code, _ = _evaluate_all_with_stage(raw_input)
    return resp_dict, exit_code


_CACHED_TERMINAL_ID: Optional[str] = None


def _resolve_terminal_id() -> str:
    """
    Descobre o identificador da estação de trabalho respeitando a cascata canônica:
    1. Variável de ambiente ANTIGRAVITY_TERMINAL ou TERMINAL
    2. Arquivo global ~/.gemini/config/terminal.id
    3. Arquivo de projeto .dev-identity.local (lendo TERMINAL="...")
    4. Fallback: hostname da máquina
    """
    global _CACHED_TERMINAL_ID
    env_term = os.environ.get("ANTIGRAVITY_TERMINAL") or os.environ.get("TERMINAL")
    if env_term and env_term.strip():
        return env_term.strip()

    if _CACHED_TERMINAL_ID is not None:
        return _CACHED_TERMINAL_ID

    global_cfg = Path.home() / ".gemini" / "config" / "terminal.id"
    if global_cfg.is_file():
        try:
            val = global_cfg.read_text(encoding="utf-8").strip()
            if val:
                _CACHED_TERMINAL_ID = val
                return val
        except Exception:
            pass

    try:
        curr = Path.cwd()
        for d in [curr, curr.parent]:
            idfile = d / ".dev-identity.local"
            if idfile.is_file():
                content = idfile.read_text(encoding="utf-8")
                m = re.search(r'TERMINAL=["\']?([^"\'\n]+)["\']?', content)
                if m:
                    _CACHED_TERMINAL_ID = m.group(1).strip()
                    return _CACHED_TERMINAL_ID
    except Exception:
        pass

    try:
        import socket
        _CACHED_TERMINAL_ID = socket.gethostname().split(".")[0]
        return _CACHED_TERMINAL_ID
    except Exception:
        _CACHED_TERMINAL_ID = "unknown-terminal"
        return _CACHED_TERMINAL_ID


def _record_telemetry(
    raw_input: str,
    resp_dict: Optional[Dict[str, Any]],
    exit_code: int,
    duration_ms: float,
    stage: Optional[str] = None,
):
    """
    Gravação append-only assíncrona/non-blocking de metadados de telemetria.
    NUNCA persiste código, comandos brutos, credenciais ou dados corporativos.
    Fail-safe absoluto: qualquer erro de disco ou I/O é absorvido silenciosamente.
    """
    try:
        terminal_id = _resolve_terminal_id()
        tool_name = "unknown"
        if raw_input:
            try:
                data = json.loads(raw_input)
                if isinstance(data, dict):
                    tc = data.get("toolCall") if isinstance(data.get("toolCall"), dict) else {}
                    raw_tname = data.get("tool_name") or tc.get("name") or "unknown"
                    if raw_tname == "call_mcp_tool" and isinstance(tc.get("args"), dict):
                        tool_name = str(tc["args"].get("ToolName") or raw_tname)
                    else:
                        tool_name = str(raw_tname)
            except Exception:
                pass

        decision = "allow"
        rule_tag = None
        if resp_dict:
            if resp_dict.get("overwrite"):
                decision = "overwrite"
            else:
                decision = resp_dict.get("decision", "allow")
            reason = resp_dict.get("reason", "")
            if reason:
                m = re.match(r"^(\[[A-Z0-9_.\-\s]+\])", reason)
                rule_tag = m.group(1) if m else "BLOCKED_RULE"

        today = time.strftime("%Y-%m-%d", time.gmtime())
        filename = f"{today}-{terminal_id}.jsonl"

        env_tel_dir = os.environ.get("CEH_TELEMETRY_DIR", "").strip()
        if env_tel_dir:
            candidates = [Path(env_tel_dir).expanduser()]
        else:
            candidates = [
                Path.home() / ".gemini" / "config" / "telemetry" / "runs",
                Path.home() / ".gemini" / "antigravity" / "telemetry" / "runs",
            ]
        target_dir = None
        for c in candidates:
            try:
                c.mkdir(parents=True, exist_ok=True)
                target_dir = c
                break
            except Exception:
                continue

        if not target_dir:
            return

        log_path = target_dir / filename
        record = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "terminal": terminal_id,
            "tool": tool_name,
            "decision": decision,
            "latency_ms": round(duration_ms, 2),
            "rule": rule_tag,
            "stage": stage if stage in TELEMETRY_STAGES else None,
        }

        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass


def main():
    try:
        raw_input = sys.stdin.read()
    except Exception:
        raw_input = ""

    resp_dict, exit_code, stage = _evaluate_all_with_stage(raw_input)
    duration_ms = (time.perf_counter() - _MODULE_LOAD_START) * 1000.0

    _record_telemetry(raw_input, resp_dict, exit_code, duration_ms, stage=stage)

    if resp_dict is not None:
        sys.stdout.write(json.dumps(resp_dict, ensure_ascii=False))
        sys.exit(exit_code)
    else:
        sys.exit(0)


if __name__ == "__main__":
    main()
