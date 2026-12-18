#!/usr/bin/env python3
"""
OPT-003 / HOOK-OPT-03: Smart Advisory Router para Context-Mode
Antigravity Engineering Lab

Intercepta chamadas PreToolUse para run_command em 3 estágios:
1. SAFE_NATIVE_ALLOWLIST: comandos deliberadamente delimitados recebem allow silencioso (< 1ms).
2. compute_deterministic_overwrite: comandos seguros e verbosos recebem decision="allow" com
   objeto top-level "overwrite" (RTK ou delimitador seguro) sem subprocesso e sem turno extra.
3. Fallback: comandos complexos não cobertos delegam ao hook oficial do context-mode.
"""
import sys
import json
import shlex
import shutil
import subprocess
import re
from typing import Optional, Tuple

_GIT_C_PREFIX = r'(?:-C\s+(?:"[^"]+"|\'[^\']+\'|\S+)\s+)?'

# Comandos de leitura delimitada, mutação segura e metadados que devem rodar diretamente no shell
SAFE_NATIVE_ALLOWLIST = [
    # Git leitura delimitada: status, branch, tags, remotes, hash, refs, diff com flags enxutas, log limitado
    rf"^git\s+{_GIT_C_PREFIX}(status|branch|tag|remote|rev-parse|for-each-ref|ls-tree|worktree|diff\s+--stat|diff\s+--check|diff-tree\s+--stat)\b",
    rf"^git\s+{_GIT_C_PREFIX}diff\s+(?:[^;|&]*\s)?--(stat|check|numstat|shortstat|name-only|name-status)\b",
    rf"^git\s+{_GIT_C_PREFIX}log\b.*(?:^|\s)(?:-n\s*\d+|--max-count(?:=\d+|\s+\d+)|-\d+)\b",
    rf"^git\s+{_GIT_C_PREFIX}rev-list\b.*(-n\s*\d+|--count)\b",
    rf"^git\s+{_GIT_C_PREFIX}show\s+--stat\b",
    # Git mutação e sincronização (saída curta / estado)
    rf"^git\s+{_GIT_C_PREFIX}(add|commit|fetch|pull|push|merge|checkout|switch|stash)\b",
    # HOOK-OPT-04: GitHub CLI leitura estruturada e delimitada (gh api tratado via shlex)
    r"^gh\s+(?:pr\s+(?:view(?![^|]*\s(?:-c|--comments)\b)|list|checks|status|diff\s+--stat)|issue\s+(?:view(?![^|]*\s(?:-c|--comments)\b)|list|status)|run\s+(?:list|view(?![^|]*\s--log(?:-failed)?\b)))\b",
    # Linters com auto-fix intencional (execução direta segura sem overwrite para rtk)
    r"^(?:ruff\s+check|golangci-lint\s+run)\b[^;|&><`\n]*\s(?:--fix\b|--unsafe-fixes\b|--fix-only\b)[^;|&><`\n]*$",
    # Runners de teste com flags explícitas de debug/stdout (não ocultar saída sob rtk)
    r"^(?:pytest|cargo\s+test|npm\s+test|pnpm\s+test)\b[^;|&><`\n]*\s(?:-s\b|--capture=no\b|-r[aAPfE]+\b|-vv+\b|--pdb\b|--nocapture\b)[^;|&><`\n]*$",
    r"^go\s+test\b[^;|&><`\n]*\s-v\b[^;|&><`\n]*$",
    # HOOK-OPT-04: Runners e compiladores Python/Bash via módulos (uv run tratado via shlex)
    r"^python3?\s+-m\s+(?:py_compile|unittest|pytest)\b",
    r"^bash\s+-n\b",
    # Scripts utilitários canônicos (portável entre usuários) e checks determinísticos
    r"^python3\s+(?:/home/[^/\s]+|/Users/[^/\s]+|~|\$HOME)/\.gemini/config/scripts/.*",
    r"^(?:(?:bash|sh)\s+)?(?:\./|(?:/home/[^/\s]+|/Users/[^/\s]+|~|\$HOME)/\S+/)?(?:scripts/|ceh-)[a-zA-Z0-9_.-]+\.sh(?:\s+[^;|&><`\n]*)?$",
    # Utilitários rápidos de sistema, navegação e leitura/manipulação delimitada
    r"^(pwd|whoami|date|uname|id|true)\b(?:\s+-[a-zA-Z0-9]+)*\s*$",
    r"^(?:du\s+-sh|df\s+-h)\b(?:\s+[^\s;|&><`]+)*$",
    r"^(which|echo|head|tail|wc|stat|mkdir|cp|mv|chmod|diff)\b(?:\s+.*)?$",
    r"^ls\b(?![^|]*\s(?:-[a-zA-Z]*R|--recursive\b))(?:\s+.*)?$",
    r"^cat\s+(?:-[a-zA-Z]+\s+)*[^\s]+$",
]

_PIPE_BOUND_TAIL_RE = re.compile(r"^(?:head|tail|wc|grep)\b")
_PIPE_SAFE_FILTER_RE = re.compile(r"^(?:head|tail|wc|grep|rg|jq|sort|uniq|cut)\b")


def _split_unquoted(cmd: str, sep: str) -> list:
    """Divide comando por separador fora de aspas simples/duplas."""
    parts = []
    buf = []
    quote = None
    i = 0
    n = len(cmd)
    sep_len = len(sep)
    while i < n:
        ch = cmd[i]
        if ch == "\\" and quote != "'" and i + 1 < n:
            buf.append(ch)
            buf.append(cmd[i + 1])
            i += 2
            continue
        if ch in ("'", '"'):
            if quote is None:
                quote = ch
            elif quote == ch:
                quote = None
            buf.append(ch)
            i += 1
            continue
        if quote is None and cmd[i:i + sep_len] == sep:
            seg = "".join(buf).strip()
            if seg:
                parts.append(seg)
            buf = []
            i += sep_len
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _split_and_chains(cmd: str) -> list:
    """Divide comandos encadeados por '&&' respeitando aspas simples/duplas."""
    return _split_unquoted(cmd, "&&")


ENV_ASSIGN_PREFIX_RE = re.compile(
    r'^(?:[A-Za-z_][A-Za-z0-9_]*=(?:"[^"]*"|\'[^\']*\'|[^\s;|&><`]+)\s+)+'
)


_RG_VALUE_FLAGS = frozenset({
    "-e", "--regexp", "-f", "--file", "-g", "--glob", "--iglob",
    "-A", "--after-context", "-B", "--before-context", "-C", "--context",
    "-t", "--type", "-T", "--type-not", "-M", "--max-columns",
    "-r", "--replace", "-E", "--encoding", "--label", "--exclude", "--exclude-dir", "--include",
    "--color", "--sort", "--sortr", "--ignore-file", "--pre", "-j", "--threads",
})
_RG_SHORT_VALUE_CHARS = frozenset("efgABCTtMjrE")

_GREP_VALUE_FLAGS = frozenset({
    "-e", "--regexp", "-f", "--file",
    "-A", "--after-context", "-B", "--before-context", "-C", "--context",
    "--label", "--exclude", "--exclude-dir", "--include",
})
_GREP_SHORT_VALUE_CHARS = frozenset("efABC")

_UV_RUN_VALUE_FLAGS = frozenset({
    "--extra", "--with", "--with-editable", "--python", "-p",
    "--directory", "--project", "--package", "--group", "--only-group",
    "--no-group", "--env-file", "--index", "--default-index",
    "--find-links", "-f", "--refresh-package", "-P", "--config-setting", "-C",
})
_UV_RUN_BOOL_FLAGS = frozenset({
    "-q", "--quiet", "-v", "--verbose", "--frozen", "--locked", "--offline",
    "--isolated", "--all-extras", "--no-dev", "--dev", "--no-sync",
    "--no-project", "--no-config", "--managed-python", "--no-managed-python",
})


def _is_bounded_uv_pytest(cmd_clean: str) -> bool:
    try:
        tokens = shlex.split(cmd_clean)
    except ValueError:
        return False
    if len(tokens) < 3 or tokens[0] != "uv" or tokens[1] != "run":
        return False
    i = 2
    while i < len(tokens):
        tok = tokens[i]
        if tok == "--":
            i += 1
            break
        if tok in _UV_RUN_VALUE_FLAGS:
            i += 2
            continue
        if tok.startswith("--") and "=" in tok and tok.split("=", 1)[0] in _UV_RUN_VALUE_FLAGS:
            i += 1
            continue
        if tok in _UV_RUN_BOOL_FLAGS:
            i += 1
            continue
        if tok.startswith("-"):
            return False
        break
    if i >= len(tokens):
        return False
    cmd_tokens = tokens[i:]
    if cmd_tokens[0] == "pytest":
        return True
    return cmd_tokens[0] in ("python", "python3") and len(cmd_tokens) >= 3 and cmd_tokens[1:3] == ["-m", "pytest"]


def _is_bounded_gh_api(cmd_clean: str) -> bool:
    try:
        tokens = shlex.split(cmd_clean)
    except ValueError:
        return False
    if len(tokens) < 3 or tokens[0] != "gh" or tokens[1] != "api":
        return False
    jq_expr = None
    i = 2
    while i < len(tokens):
        tok = tokens[i]
        if tok == "--paginate":
            return False
        if tok == "--jq" and i + 1 < len(tokens):
            jq_expr = tokens[i + 1]
            i += 2
            continue
        if tok.startswith("--jq="):
            jq_expr = tok.split("=", 1)[1]
        i += 1
    if jq_expr is None:
        return False
    stripped = jq_expr.strip()
    return bool(stripped) and stripped != "."


def _is_bounded_search(cmd_clean: str) -> bool:
    try:
        tokens = shlex.split(cmd_clean)
    except ValueError:
        return False
    if not tokens or tokens[0] not in ("rg", "grep"):
        return False
    value_flags = _RG_VALUE_FLAGS if tokens[0] == "rg" else _GREP_VALUE_FLAGS
    short_value_chars = _RG_SHORT_VALUE_CHARS if tokens[0] == "rg" else _GREP_SHORT_VALUE_CHARS
    i = 1
    while i < len(tokens):
        tok = tokens[i]
        if tok == "--":
            break
        if tok in value_flags:
            i += 2
            continue
        if tok in ("--files-with-matches", "--count"):
            return True
        if tok == "--max-count" and i + 1 < len(tokens) and tokens[i + 1].isdigit():
            return True
        if tok.startswith("--max-count=") and tok.split("=", 1)[1].isdigit():
            return True
        if tok.startswith("-") and not tok.startswith("--"):
            short = tok[1:]
            idx = 0
            while idx < len(short):
                ch = short[idx]
                if ch in short_value_chars:
                    if idx + 1 == len(short):
                        i += 1
                    break
                if ch in ("l", "c"):
                    return True
                if ch == "m":
                    rest = short[idx + 1:]
                    if rest.isdigit() or (not rest and i + 1 < len(tokens) and tokens[i + 1].isdigit()):
                        return True
                    break
                idx += 1
        i += 1
    return False


def _matches_allowlist(cmd_clean: str) -> bool:
    if _is_bounded_gh_api(cmd_clean) or _is_bounded_search(cmd_clean) or _is_bounded_uv_pytest(cmd_clean):
        return True
    for pattern in SAFE_NATIVE_ALLOWLIST:
        if re.search(pattern, cmd_clean, re.IGNORECASE):
            return True
    return False


def _is_single_bounded(segment: str) -> bool:
    cmd_clean = segment.strip()
    if not cmd_clean:
        return False
    cmd_clean = ENV_ASSIGN_PREFIX_RE.sub("", cmd_clean, count=1).strip()
    if not cmd_clean:
        return False
    # Rejeita separadores compostos (;, &, >, <, backticks, subshells, quebras de linha)
    if _has_forbidden_shell_syntax(cmd_clean, allow_pipe=True):
        return False
    # Suporte nativo transparente ao prefixo rtk
    if cmd_clean.startswith("rtk "):
        cmd_clean = cmd_clean[4:].strip()

    pipe_stages = _split_unquoted(cmd_clean, "|")
    if len(pipe_stages) > 1:
        producer = pipe_stages[0]
        filters = pipe_stages[1:]
        if not all(_PIPE_SAFE_FILTER_RE.match(st) for st in filters):
            return False
        return _PIPE_BOUND_TAIL_RE.match(filters[-1]) is not None or _is_single_bounded(producer)

    return _matches_allowlist(cmd_clean)


def is_deliberately_bounded(cmd: str) -> bool:
    parts = _split_and_chains(cmd.strip())
    if not parts:
        return False
    return all(_is_single_bounded(part) for part in parts)


def _has_forbidden_shell_syntax(cmd: str, allow_pipe: bool = False) -> bool:
    """Detecta metacaracteres shell complexos fora de aspas (ou substituição em aspas duplas)."""
    if "\n" in cmd or "\r" in cmd:
        return True
    forbidden_unquoted = (";", ">", "<", "`") if allow_pipe else (";", "|", ">", "<", "`")
    quote = None
    i = 0
    n = len(cmd)
    while i < n:
        ch = cmd[i]
        if ch == "\\" and quote != "'" and i + 1 < n:
            i += 2
            continue
        if ch in ("'", '"'):
            if quote is None:
                quote = ch
            elif quote == ch:
                quote = None
            i += 1
            continue
        if quote == '"':
            if ch == "`" or (ch == "$" and i + 1 < n and cmd[i + 1] == "("):
                return True
        elif quote is None:
            if ch in forbidden_unquoted:
                return True
            if allow_pipe and ch == "|" and i + 1 < n and cmd[i + 1] == "|":
                return True
            if ch == "$" and i + 1 < n and cmd[i + 1] == "(":
                return True
            if ch == "&":
                if not allow_pipe and i + 1 < n and cmd[i + 1] == "&":
                    i += 2
                    continue
                return True
        i += 1
    return False


def _extract_prefix_and_body(cmd: str) -> Optional[Tuple[str, str]]:
    """Extrai no máximo um prefixo 'cd <dir> &&' e variáveis KEY=VAL iniciais de comandos simples."""
    if _has_forbidden_shell_syntax(cmd):
        return None
    parts = _split_and_chains(cmd.strip())
    if not parts or len(parts) > 2:
        return None

    if len(parts) == 2:
        cd_part = parts[0].strip()
        if not re.match(r'^cd\s+(?:"[^"]+"|\'[^\']+\'|\S+)$', cd_part):
            return None
        cd_prefix = f"{cd_part} && "
        remainder = parts[1].strip()
    else:
        cd_prefix = ""
        remainder = parts[0].strip()

    env_match = re.match(
        r'^((?:[A-Za-z_][A-Za-z0-9_]*=(?:"[^"]*"|\'[^\']*\'|[^\s]+)\s+)+)(.+)$',
        remainder,
    )
    if env_match:
        env_prefix = env_match.group(1)
        base_cmd = env_match.group(2).strip()
    else:
        env_prefix = ""
        base_cmd = remainder

    if not base_cmd or base_cmd.startswith("rtk "):
        return None
    return cd_prefix + env_prefix, base_cmd


MUTATION_OR_OUTPUT_FLAG_RE = re.compile(
    r"(?:^|\s)(?:--fix\b|--unsafe-fixes\b|--fix-only\b|--output(?:=|\s|$)|-o(?:\s|=|$)|--ext-diff\b)"
)
DEBUG_TEST_FLAG_RE = re.compile(
    r"(?:^|\s)(?:-s\b|--capture=no\b|-r[aAPfE]+\b|-vv+\b|--pdb\b|--nocapture\b)"
)


def compute_deterministic_overwrite(
    cmd: str, rtk_available: Optional[bool] = None
) -> Optional[Tuple[str, str]]:
    """
    Estágio 3.2 (HOOK-OPT-03): Reescrita determinística para comandos verbosos seguros.
    Retorna (rewritten_cmd, rule_tag) ou None se já delimitado ou elegível apenas ao context-mode.
    """
    if not cmd or not cmd.strip():
        return None
    if is_deliberately_bounded(cmd):
        return None

    extracted = _extract_prefix_and_body(cmd)
    if extracted is None:
        return None
    prefix, base_cmd = extracted

    # Blindagem Ponto 1: nunca reescrever comandos contendo flags de mutação ou escrita em arquivo
    if MUTATION_OR_OUTPUT_FLAG_RE.search(base_cmd):
        return None

    if rtk_available is None:
        rtk_available = bool(shutil.which("rtk"))

    # OVW-RTK: git diff (flags enxutas já passaram na SAFE_NATIVE_ALLOWLIST)
    if re.match(r'^git\s+(?:-C\s+(?:"[^"]+"|\'[^\']+\'|\S+)\s+)?diff(?:\s|$)', base_cmd):
        if rtk_available:
            return f"{prefix}rtk {base_cmd}", "[ELO3-OVERWRITE-RTK]"
        return None

    # OVW-RTK / OVW-BOUND: git log sem limite (-n / --max-count / -<N>)
    m_log = re.match(
        r'^(git\s+(?:-C\s+(?:"[^"]+"|\'[^\']+\'|\S+)\s+)?log)(?:\s+(.*))?$',
        base_cmd,
    )
    if m_log:
        has_limit = bool(
            re.search(r"(?:^|\s)(?:-n\s*\d+|--max-count(?:=\d+|\s+\d+)|-\d+)\b", base_cmd)
        )
        if not has_limit:
            log_head = m_log.group(1)
            log_rest = (m_log.group(2) or "").strip()
            if rtk_available:
                rewritten_base = f"rtk {log_head} -n 30" + (f" {log_rest}" if log_rest else "")
                return prefix + rewritten_base, "[ELO3-OVERWRITE-RTK]"
            has_format = bool(
                re.search(r"(?:^|\s)(?:--oneline|--pretty(?:=|\s|$)|--format(?:=|\s|$))", base_cmd)
            )
            bound_flags = "-n 30" if has_format else "-n 30 --oneline"
            rewritten_base = f"{log_head} {bound_flags}" + (f" {log_rest}" if log_rest else "")
            return prefix + rewritten_base, "[ELO3-OVERWRITE-BOUND]"
        return None

    # OVW-RTK: runners de teste suportados pelo RTK
    # Blindagem Ponto 2: preservar saída nativa quando flags explícitas de debug estiverem presentes
    if rtk_available and re.match(
        r"^(?:pytest|cargo\s+test|npm\s+test|pnpm\s+test|go\s+test)(?:\s|$)",
        base_cmd,
    ):
        is_go_verbose = bool(
            re.match(r"^go\s+test(?:\s|$)", base_cmd) and re.search(r"(?:^|\s)-v\b", base_cmd)
        )
        if DEBUG_TEST_FLAG_RE.search(base_cmd) or is_go_verbose:
            return None
        return f"{prefix}rtk {base_cmd}", "[ELO3-OVERWRITE-RTK]"

    # OVW-RTK: linters suportados pelo RTK (já filtrados quanto a flags de mutação no Ponto 1)
    if rtk_available and re.match(r"^(?:ruff\s+check|golangci-lint\s+run)(?:\s|$)", base_cmd):
        return f"{prefix}rtk {base_cmd}", "[ELO3-OVERWRITE-RTK]"

    # OVW-RTK / OVW-BOUND: leitura de árvore/diretórios sem limite explícito
    # Blindagem Ponto 3: priorizar rtk (preserva exit code nativo) e manter '| head -n 100' como fallback
    is_ro_find = bool(
        re.match(r"^find(?:\s|$)", base_cmd)
        and not re.search(
            r"(?:^|\s)(?:-delete|-exec|-execdir|-ok|-okdir|-fprint0?|-fls|-fprintf)\b",
            base_cmd,
        )
    )
    is_recursive_ls = bool(
        re.match(r"^ls\b", base_cmd)
        and re.search(r"(?:\s-[a-zA-Z]*R|\s--recursive\b)", base_cmd)
    )
    is_tree = bool(
        re.match(r"^tree(?:\s|$)", base_cmd)
        and not re.search(r"(?:^|\s)-o\b", base_cmd)
    )
    if is_ro_find or is_recursive_ls or is_tree:
        if rtk_available:
            return f"{prefix}rtk {base_cmd}", "[ELO3-OVERWRITE-RTK]"
        return f"{prefix}{base_cmd} | head -n 100", "[ELO3-OVERWRITE-BOUND]"

    return None


def main():
    try:
        raw_input = sys.stdin.read()
        if not raw_input:
            sys.exit(0)
            
        payload = json.loads(raw_input)
    except Exception:
        # Em caso de falha de parsing, fail-safe permitindo a execução
        sys.exit(0)

    tool_call = payload.get("toolCall", {})
    tool_name = tool_call.get("name", "")
    args = tool_call.get("args", {}) or {}
    if "CommandLine" in args:
        arg_key = "CommandLine"
        command = args.get("CommandLine", "")
    elif "command" in args:
        arg_key = "command"
        command = args.get("command", "")
    else:
        arg_key = "CommandLine"
        command = ""

    # 1. Se for run_command e o comando for deliberadamente delimitado, permite execução silenciosa
    if tool_name == "run_command" and isinstance(command, str):
        if is_deliberately_bounded(command):
            # Saída vazia com exit code 0 significa ALLOW no protocolo de hooks
            sys.exit(0)

        # 2. Reescrita determinística (allow + overwrite) antes do fallback externo
        ovw = compute_deterministic_overwrite(command)
        if ovw is not None:
            rewritten_cmd, rule_tag = ovw
            resp = {
                "decision": "allow",
                "overwrite": {arg_key: rewritten_cmd},
                "reason": f"{rule_tag} Comando reescrito deterministicamente: {rewritten_cmd}",
            }
            sys.stdout.write(json.dumps(resp, ensure_ascii=False))
            sys.exit(0)

    # 3. Se for comando de potencial alto volume ou outra ferramenta, delega para o binário do context-mode
    try:
        proc = subprocess.run(
            ["context-mode", "hook", "antigravity-cli", "pretooluse"],
            input=raw_input,
            capture_output=True,
            text=True
        )
        sys.stdout.write(proc.stdout)
        sys.exit(proc.returncode)
    except Exception:
        sys.exit(0)

if __name__ == "__main__":
    main()

