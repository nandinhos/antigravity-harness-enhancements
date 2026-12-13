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
    (r"\brm\s+-[rRfF]*\s+(?:/|~|\$HOME)(?:" + _PATH_BOUNDARY + r")", "Tentativa de exclusão catastrófica da raiz ou home do sistema."),
    (r"\brm\s+-[rRfF]*\s+\.git\b", "Tentativa de exclusão do diretório de versionamento Git (.git)."),
    (r"\bmkfs\b", "Comando de formatação de sistema de arquivos (mkfs) não permitido."),
    (r"\bdd\s+if=", "Comando de baixo nível 'dd' não permitido."),
    (r"\bchmod\s+-[rRfF]*\s+777\s+/(?:" + _PATH_BOUNDARY + r")", "Permissões abertas e inseguras (chmod 777 /) não permitidas."),
    (r":\(\)\s*\{\s*:\|:&\s*\};:", "Fork bomb detectada e bloqueada."),

    # Banco de Dados - Artisan / Laravel Destrutivo
    (r"\b(?:php\s+)?artisan\s+migrate:fresh\b", "Comando destrutivo 'migrate:fresh' apagaria todas as tabelas e dados. Use 'migrate' incremental."),
    (r"\b(?:php\s+)?artisan\s+migrate:reset\b", "Comando 'migrate:reset' reverteria todas as migrações. Operação proibida."),
    (r"\b(?:php\s+)?artisan\s+db:wipe\b", "Comando 'db:wipe' apagaria completamente o banco de dados. Operação proibida."),

    # Banco de Dados - SQL Destrutivo direto
    (r"\bDROP\s+DATABASE\b", "Comando SQL 'DROP DATABASE' não permitido."),
    (r"\bDROP\s+SCHEMA\b", "Comando SQL 'DROP SCHEMA' não permitido."),
    (r"\bTRUNCATE\s+(?:TABLE\s+)?[`\"']?[a-zA-Z0-9_]+[`\"']?", "Comando 'TRUNCATE TABLE' destrutivo em banco de dados bloqueado."),
    (r"\bDELETE\s+FROM\s+[`\"']?[a-zA-Z0-9_]+[`\"']?\s*(?:;|\s*$)", "Comando 'DELETE' sem cláusula WHERE detectado. Risco de perda total de registros."),

    # Git Destrutivo em Branches Principais
    (r"\bgit\s+push\b.*(?:-f\b|--force\b|--force-with-lease\b).*(?:\bmain\b|\bmaster\b|\bproduction\b|\bprod\b)", "Force push para branches protegidas (main/master/production) estritamente proibido."),
    (r"\bgit\s+push\b.*(?:\bmain\b|\bmaster\b|\bproduction\b|\bprod\b).*(?:-f\b|--force\b|--force-with-lease\b)", "Force push para branches protegidas (main/master/production) estritamente proibido."),
]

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

    # 2. Ausência de metadado: Nunca pressupor shell silenciosamente!
    # 2.1 Análise via AST de Python
    import ast
    try:
        tree = ast.parse(code_clean)
        is_python_indicator = False
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                is_python_indicator = True
                break
            if isinstance(node, ast.Call):
                is_python_indicator = True
                break
            if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                is_python_indicator = True
                break
            if isinstance(node, (ast.If, ast.For, ast.While, ast.Try, ast.With)):
                is_python_indicator = True
                break

        if is_python_indicator:
            return "PYTHON", "AST_VERIFIED"
    except SyntaxError:
        pass

    # 2.2 Análise Léxica de JavaScript / TypeScript
    js_patterns = [
        r"\b(?:const|let|var)\s+[a-zA-Z_$][a-zA-Z0-9_$]*\s*=",
        r"\brequire\s*\(\s*['\"][^'\"]+['\"]\s*\)",
        r"\bimport\s+.*\s+from\s+['\"][^'\"]+['\"]",
        r"\bfunction\s*[a-zA-Z_$]*\s*\(",
        r"\bconsole\.(?:log|error|warn|info|debug)\s*\(",
        r"\bprocess\.(?:env|exit|argv|stdout)\b",
        r"=>\s*\{?",
        r"\bchild_process\b",
    ]
    if any(re.search(pat, code_clean) for pat in js_patterns):
        return "JAVASCRIPT", "LEXICAL_HEURISTIC"

    # 2.3 Análise Léxica de Comandos Shell Atômicos
    shell_command_names = (
        "echo", "git", "cd", "ls", "cat", "grep", "find", "mkdir", "rm", "cp", "mv",
        "curl", "wget", "docker", "cargo", "npm", "pnpm", "yarn", "composer", "php",
        "python", "python3", "which", "chmod", "chown", "tar", "gzip", "sed", "awk"
    )
    shell_pattern = r"(?:^|[;&|]\s*)(?:" + "|".join(shell_command_names) + r")\b"
    if re.search(shell_pattern, code_clean) and not re.search(r"[:=]\s*", code_clean):
        return "SHELL", "LEXICAL_HEURISTIC"

    # 3. Análise inconclusiva
    return "UNKNOWN", "UNRESOLVED"


def _get_func_qualname(node: ast.AST) -> str:
    """Extrai recursivamente o nome qualificado de uma função na AST (ex: 'os.system')."""
    import ast
    if isinstance(node, ast.Name):
        return node.id
    elif isinstance(node, ast.Attribute):
        parent = _get_func_qualname(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""


def inspect_python_code(code_str: str, allow_top_level_await: bool = False) -> Tuple[str, Optional[str]]:
    """
    Inspeção estática estruturada via AST de Python (módulo ast padrão).
    Retorna (verdict, reason):
      - ("DENY", reason): Violação de segurança determinística encontrada.
      - ("UNINSPECTABLE", reason): Metaprogramação opaca ou não compilável.
      - ("ALLOW", None): Código analisado com sucesso e limpo.
    """
    import ast
    try:
        if allow_top_level_await:
            flags = ast.PyCF_ONLY_AST | getattr(ast, "PyCF_ALLOW_TOP_LEVEL_AWAIT", 0)
            tree = compile(code_str, "<workflow>", "exec", flags=flags)
        else:
            tree = ast.parse(code_str)
    except SyntaxError as e:
        return "UNINSPECTABLE", f"Código Python com sintaxe inválida ou fragmento opaco: {e}"

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func_name = _get_func_qualname(node.func)

            # A. Chamadas diretas de SO / Processos
            if func_name in (
                "os.system", "os.popen", "os.kill",
                "subprocess.run", "subprocess.call", "subprocess.Popen",
                "subprocess.check_output", "subprocess.check_call"
            ):
                if node.args:
                    first_arg = node.args[0]
                    cmd_literal: Optional[str] = None
                    if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
                        cmd_literal = first_arg.value.strip()
                    elif isinstance(first_arg, (ast.List, ast.Tuple)) and first_arg.elts:
                        if all(isinstance(el, ast.Constant) and isinstance(el.value, str) for el in first_arg.elts):
                            cmd_literal = " ".join(str(el.value).strip() for el in first_arg.elts).strip()
                    if cmd_literal is not None:
                        # Avalia contra HARD_BLOCK_PATTERNS
                        for pattern, reason in HARD_BLOCK_PATTERNS:
                            if re.search(pattern, cmd_literal, re.IGNORECASE):
                                return "DENY", f"[CEH MCP PYTHON SECURITY] Chamada destrutiva em {func_name}: {reason} ('{cmd_literal}')"
                        # Avalia contra Scoped Execution Guard
                        if _ensure_scoped_guard() and check_unbounded_scan(cmd_literal):
                            return "DENY", f"[CEH MCP PYTHON SECURITY] Varredura não delimitada em {func_name}: '{cmd_literal}'"
                    else:
                        return "UNINSPECTABLE", f"Chamada a {func_name} com comando dinâmico ou variável não estática."
                else:
                    return "UNINSPECTABLE", f"Chamada a {func_name} sem argumentos explícitos."

            # B. Deleção direta de caminhos / filesystem
            if func_name in ("shutil.rmtree", "os.remove", "os.unlink", "os.rmdir", "shutil.move"):
                if node.args:
                    first_arg = node.args[0]
                    if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
                        path_literal = first_arg.value.strip()
                        if path_literal in ("/", "~", "$HOME") or any(path_literal.startswith(d) for d in ("/etc", "/root", "/sys", "/proc", "/bin", "/usr")):
                            return "DENY", f"[CEH MCP PYTHON SECURITY] Tentativa de exclusão de caminho crítico do sistema em {func_name} ('{path_literal}')."
                        if re.search(r"(?:^|/)\.(?:git|ceh)(?:/|$)", path_literal, re.IGNORECASE):
                            return "DENY", f"[CEH MCP PYTHON SECURITY] Tentativa de exclusão de diretório protegido ({path_literal}) em {func_name}."
                    else:
                        return "UNINSPECTABLE", f"Chamada a {func_name} com caminho dinâmico não estático."

            # B. Metaprogramação opaca e evasiva
            if func_name in ("eval", "exec", "__import__", "compile"):
                return "UNINSPECTABLE", f"Uso de função de execução dinâmica/metaprogramação '{func_name}' sem sandbox."

            # C. Tentativa de escrita direta via open() em arquivos protegidos
            if func_name == "open" and node.args:
                first_arg = node.args[0]
                if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
                    path_val = first_arg.value.strip()
                    mode_val = "r"
                    if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
                        mode_val = node.args[1].value.strip()
                    for kw in node.keywords:
                        if kw.arg == "mode" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                            mode_val = kw.value.value.strip()
                    if any(m in mode_val for m in ("w", "a", "x", "+")):
                        if re.search(r"(?:^|/)\.(?:ceh|git)(?:/|$)", path_val, re.IGNORECASE):
                            return "DENY", f"[CEH MCP PYTHON SECURITY] Tentativa de escrita em diretório protegido ({path_val}) via open()."

    return "ALLOW", None


_JS_STR_OR_ARG_PAT = (
    r"('(?:\\.|[^'\\])*'"
    r"|\"(?:\\.|[^\"\\])*\""
    r"|`(?:\\.|[^`\\])*`"
    r"|[^,\)\n]+)"
)
_JS_PROC_CALL_RE = re.compile(
    r"\b(?:Bun\.(?:spawnSync|spawn)|execFileSync|execSync|execFile|spawnSync|spawn|exec)\s*\(\s*"
    + _JS_STR_OR_ARG_PAT
)
_JS_FS_DELETE_RE = re.compile(
    r"\b(?:rmSync|rmdirSync|unlinkSync|rm|rmdir|unlink)\s*\(\s*"
    + _JS_STR_OR_ARG_PAT
)
_JS_FS_WRITE_RE = re.compile(
    r"\b(?:writeFileSync|appendFileSync|writeFile|appendFile)\s*\(\s*('(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|`(?:\\.|[^`\\])*`)"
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
    # 1. Metaprogramação opaca
    if re.search(r"\b(?:eval|Function)\s*\(", code_str):
        return "UNINSPECTABLE", "Uso de eval/Function dinâmica em JavaScript sem sandbox."

    # 2. Todas as invocações de execução de processos (child_process e Bun.spawn)
    for m in _JS_PROC_CALL_RE.finditer(code_str):
        arg_expr = m.group(1).strip()
        tail = code_str[m.end():].lstrip()
        # Concatenação dinâmica após literal (ex: execSync("rm " + target))
        if tail.startswith("+"):
            return "UNINSPECTABLE", "Chamada a processo com concatenação dinâmica em JavaScript."

        cmd_literal, err_reason = _extract_js_static_literal(arg_expr)
        if cmd_literal is None:
            return "UNINSPECTABLE", f"Chamada a processo com argumento dinâmico ou não-literal em JavaScript ({err_reason})."

        full_cmd = cmd_literal
        # Suporte seguro a spawn/execFile com 2º argumento array de flags (ex: spawn("rm", ["-rf", "/"]))
        if tail.startswith(","):
            after_comma = tail[1:].lstrip()
            if after_comma.startswith("["):
                decoded_parts, arr_err = _parse_js_static_array_args(after_comma)
                if arr_err is not None or decoded_parts is None:
                    return "UNINSPECTABLE", arr_err or "Array de argumentos inválido em chamada de processo JavaScript."
                if decoded_parts:
                    full_cmd = f"{cmd_literal} {' '.join(decoded_parts)}"

        for pattern, reason in HARD_BLOCK_PATTERNS:
            if re.search(pattern, full_cmd, re.IGNORECASE):
                return "DENY", f"[CEH MCP JS SECURITY] Execução destrutiva em child_process: {reason} ('{full_cmd}')"
        if _ensure_scoped_guard() and check_unbounded_scan(full_cmd):
            return "DENY", f"[CEH MCP JS SECURITY] Varredura não delimitada em child_process: '{full_cmd}'"

    # 3. Deleção direta de filesystem em Node/Bun (rmSync, rmdirSync, unlinkSync, rm, rmdir, unlink)
    for m in _JS_FS_DELETE_RE.finditer(code_str):
        arg_expr = m.group(1).strip()
        tail = code_str[m.end():].lstrip()
        if tail.startswith("+"):
            return "UNINSPECTABLE", "Deleção de filesystem em JavaScript com concatenação dinâmica."

        path_literal, err_reason = _extract_js_static_literal(arg_expr)
        if path_literal is None:
            return "UNINSPECTABLE", f"Deleção de filesystem em JavaScript com caminho dinâmico ({err_reason})."

        path_clean = path_literal.strip()
        if path_clean in ("/", "~", "$HOME") or any(path_clean.startswith(d) for d in _JS_SYSTEM_PREFIXES):
            return "DENY", f"[CEH MCP JS SECURITY] Tentativa de exclusão de caminho crítico do sistema ('{path_clean}')."
        if re.search(r"(?:^|/)\.(?:git|ceh)(?:/|$)", path_clean, re.IGNORECASE):
            return "DENY", f"[CEH MCP JS SECURITY] Tentativa de exclusão de diretório protegido ('{path_clean}')."

    # 4. Escrita direta em diretórios protegidos (.ceh/, .git/) em JS
    for m in _JS_FS_WRITE_RE.finditer(code_str):
        path_literal, err_reason = _extract_js_static_literal(m.group(1).strip())
        if path_literal is None:
            return "UNINSPECTABLE", f"Escrita de arquivo em JavaScript com template literal dinâmico ({err_reason})."
        if re.search(r"(?:^|/)\.(?:ceh|git)(?:/|$)", path_literal.strip(), re.IGNORECASE):
            return "DENY", f"[CEH MCP JS SECURITY] Tentativa de escrita em diretório protegido ('{path_literal.strip()}')."

    return "ALLOW", None


def inspect_shell_code(cmd_str: str) -> Tuple[str, Optional[str]]:
    """
    Inspeção estática de comandos shell.
    """
    cmd_clean = cmd_str.strip()
    if not cmd_clean:
        return "ALLOW", None

    for pattern, reason in HARD_BLOCK_PATTERNS:
        if re.search(pattern, cmd_clean, re.IGNORECASE):
            return "DENY", f"[GUARDRAIL BLOQUEOU]: {reason}\nComando/Código rejeitado: '{cmd_clean[:100]}'"

    if _ensure_scoped_guard() and check_unbounded_scan(cmd_clean):
        return "DENY", f"[SCOPED GUARD BLOQUEOU]: Varredura irrestrita no sistema detectada ('{cmd_clean[:100]}'). Confinamento ao workspace violado."

    return "ALLOW", None


def check_raw_destructive_patterns(raw_text: str) -> Optional[str]:
    """Varredura de padrões catastróficos imediatos em qualquer string bruta de comando/código."""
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
            if workspace_paths:
                allowed_wf_roots = [Path(p).resolve() for p in workspace_paths if p] + [
                    Path("/tmp").resolve(),
                    (Path.home() / ".gemini").resolve(),
                    (Path.home() / "projects").resolve(),
                ]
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
    allowed_roots: List[Path] = []
    if workspace_paths:
        allowed_roots = [Path(p).resolve() for p in workspace_paths if p]
        allowed_roots.extend([
            Path("/tmp").resolve(),
            (Path.home() / ".gemini" / "antigravity" / "brain").resolve(),
            (Path.home() / "projects").resolve(),
        ])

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

            # Bloqueio de diretórios de sistema críticos
            if any(resolved_str.startswith(d) for d in ("/etc", "/root", "/boot", "/sys", "/proc", "/bin", "/sbin", "/usr")):
                return f"[CEH WORKSPACE CONFINEMENT] ⛔ Tentativa de modificação em diretório restrito do sistema ({resolved_str})."

            # Confinamento ao workspace, artefatos (/brain), repositórios do laboratório (~/projects) e /tmp
            if workspace_paths:
                is_allowed = resolved_str.startswith("/tmp") or any(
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

    if re.search(r"\b(docker compose|docker-compose|docker exec|sail|scripts/|vendor/bin/sail)\b", clean_cmd):
        return None

    for seg in re.split(r"&&|\|\||;|\|", clean_cmd):
        clean_seg = re.sub(r"^[A-Za-z_][A-Za-z0-9_]*=[^\s]*\s+", "", seg.strip()).strip()
        if not clean_seg or re.search(r"\b(docker|sail)\b", clean_seg):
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

    # Elo 1: CEH Safety Gate para run_command e ferramentas de escrita
    if normalized.canonical_name in ("run_command", "write_file", "edit_file", "write_to_file", "replace_file_content", "multi_replace_file_content") and _ensure_safety_gate():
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
                tool_name = data.get("tool_name") or data.get("toolCall", {}).get("name") or "unknown"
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
                m = re.match(r"^(\[[A-Z0-9_\-\s]+\])", reason)
                rule_tag = m.group(1) if m else "BLOCKED_RULE"

        today = time.strftime("%Y-%m-%d", time.gmtime())
        filename = f"{today}-{terminal_id}.jsonl"

        candidates = [
            Path.home() / "projects" / "antigravity-harness-enhancements" / "telemetry" / "runs",
            Path.home() / ".gemini" / "antigravity" / "telemetry" / "runs"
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
