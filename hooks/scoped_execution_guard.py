#!/usr/bin/env python3
"""
OPT-002: Scoped Execution Guard & Process Confinement
Antigravity Engineering Lab

Aplica limites operacionais determinísticos contra comandos não delimitados:
1. Bloqueia buscas recursivas irrestritas na raiz (/) ou na home do usuário (~).
2. Permite buscas que possuam delimitadores de profundidade (-maxdepth) ou escopo em subdiretórios.
3. Opera com latência inferior a 2 milissegundos.
"""
import sys
import json
import os
import posixpath
import re
import shlex

_HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
if _HOOKS_DIR not in sys.path:
    sys.path.insert(0, _HOOKS_DIR)

from shell_parse_utils import (
    TRANSPARENT_WRAPPERS as _TRANSPARENT_WRAPPERS,
    WRAPPER_VAL_FLAGS_BY_CMD as _WRAPPER_VAL_FLAGS_BY_CMD,
    extract_unquoted_subshells as _extract_unquoted_subshells,
    split_shell_segments as _split_shell_segments,
)

_UNBOUNDED_TARGETS = ("/", "~", "$HOME", "${HOME}", "/etc", "/var", "/usr", "/opt", "/home", "/Users")
_FIND_NAME_FLAGS = frozenset({"-name", "-iname", "-path", "-ipath", "-wholename", "-regex", "-iregex"})
_GREP_VAL_FLAGS = frozenset({
    "-e", "--regexp", "-f", "--file", "-m", "--max-count", "-d", "--directories",
    "-A", "-B", "-C", "--after-context", "--before-context", "--context",
    "--include", "--exclude", "--exclude-dir", "--label",
})
_TRAILING_REDIR_RE = re.compile(r"(?:\s+(?:\d*>>?|\d*<<?|&>>?)\s*\S+|\s*\d*>&\d+)+\s*$")


def _is_unbounded_target(raw: str) -> bool:
    t_raw = raw.strip().strip("\"'")
    t = t_raw.rstrip("/") or "/"
    if t not in ("~", "$HOME", "${HOME}"):
        t = posixpath.normpath(t)
    if t in _UNBOUNDED_TARGETS:
        return True
    if re.fullmatch(r"/(?:home|Users)/[^/\s]+", t):
        return True
    return False


def _segment_has_unbounded_scan(seg: str, depth: int = 0) -> bool:
    if depth > 3:
        return True
    seg_clean = seg.strip()
    if seg_clean and seg_clean[0] in ("(", "{"):
        trimmed = _TRAILING_REDIR_RE.sub("", seg_clean).strip()
        inner = trimmed[1:].strip()
        if (seg_clean[0] == "(" and inner.endswith(")")) or (seg_clean[0] == "{" and inner.endswith("}")):
            inner = inner[:-1].strip()
        return check_unbounded_scan(inner, depth + 1)

    try:
        tokens = shlex.split(seg_clean)
    except ValueError:
        tokens = seg_clean.split()
    if not tokens:
        return False

    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        base_tok = os.path.basename(tok)
        if base_tok in ("if", "then", "else", "elif", "do", "while", "until", "!"):
            idx += 1
            continue
        if base_tok in _TRANSPARENT_WRAPPERS:
            val_flags = _WRAPPER_VAL_FLAGS_BY_CMD.get(base_tok, frozenset())
            idx += 1
            while idx < len(tokens) and tokens[idx].startswith("-"):
                if base_tok == "env" and tokens[idx] == "-S" and idx + 1 < len(tokens):
                    if check_unbounded_scan(tokens[idx + 1], depth + 1):
                        return True
                    idx += 2
                    continue
                if tokens[idx] in val_flags and idx + 1 < len(tokens):
                    idx += 2
                    continue
                idx += 1
            if base_tok == "timeout" and idx < len(tokens):
                idx += 1
            continue
        if not tok.startswith("-") and "=" in tok:
            idx += 1
            continue
        if re.fullmatch(r"(?:\d*>>?|\d*<<?|&>>?)", tok):
            idx += 2 if idx + 1 < len(tokens) else 1
            continue
        if re.fullmatch(r"(?:\d*>>?|\d*<<?|&>>?)\S+", tok):
            idx += 1
            continue
        break
    if idx >= len(tokens):
        return False

    exe = os.path.basename(tokens[idx]).lower()
    args = tokens[idx + 1:]

    if exe in ("sh", "bash", "zsh", "dash", "ksh", "ash"):
        for k, a in enumerate(args):
            if (a == "-c" or (a.startswith("-") and not a.startswith("--") and "c" in a[1:])) and k + 1 < len(args):
                if check_unbounded_scan(args[k + 1], depth + 1):
                    return True
    elif exe == "eval" and args:
        if check_unbounded_scan(" ".join(args), depth + 1):
            return True

    if exe == "find":
        has_maxdepth = False
        k = 0
        while k < len(args):
            ak = args[k]
            if ak in _FIND_NAME_FLAGS and k + 1 < len(args):
                k += 2
                continue
            if (ak == "-maxdepth" and k + 1 < len(args) and args[k + 1].isdigit()) or (
                ak.startswith("-maxdepth=") and ak.split("=", 1)[1].isdigit()
            ):
                has_maxdepth = True
                break
            k += 1
        if has_maxdepth:
            return False

        j = 0
        while j < len(args):
            a = args[j]
            if a == "--":
                j += 1
                break
            if a in ("-H", "-L", "-P"):
                j += 1
                continue
            if a in ("-D", "-O") and j + 1 < len(args):
                j += 2
                continue
            if a.startswith("-O"):
                j += 1
                continue
            break
        while j < len(args) and not (args[j].startswith("-") or args[j] in ("(", ")", "!")):
            if _is_unbounded_target(args[j]):
                return True
            j += 1
        return False

    if exe == "grep":
        is_recursive = False
        has_explicit_pat = False
        pos_args: list[str] = []
        k = 0
        after_dd = False
        while k < len(args):
            a = args[k]
            if not after_dd and a == "--":
                after_dd = True
                k += 1
                continue
            if not after_dd:
                if a in ("--recursive", "--dereference-recursive", "--directories=recurse"):
                    is_recursive = True
                    k += 1
                    continue
                if a in ("-d", "--directories") and k + 1 < len(args):
                    if args[k + 1] == "recurse":
                        is_recursive = True
                    k += 2
                    continue
                if a in ("-e", "--regexp", "-f", "--file"):
                    has_explicit_pat = True
                    k += 2 if k + 1 < len(args) else 1
                    continue
                if a.startswith(("--regexp=", "--file=")):
                    has_explicit_pat = True
                    k += 1
                    continue
                if a in _GREP_VAL_FLAGS and k + 1 < len(args):
                    k += 2
                    continue
                if a.startswith("-") and not a.startswith("--") and len(a) > 1:
                    val_consumed = False
                    for idx_c, ch_c in enumerate(a[1:], start=1):
                        if ch_c in ("r", "R"):
                            is_recursive = True
                            continue
                        if ch_c in ("e", "f"):
                            has_explicit_pat = True
                            k += 2 if (idx_c == len(a) - 1 and k + 1 < len(args)) else 1
                            val_consumed = True
                            break
                        if ch_c == "d":
                            d_val = a[idx_c + 1:] if idx_c < len(a) - 1 else (args[k + 1] if k + 1 < len(args) else "")
                            if d_val == "recurse":
                                is_recursive = True
                            k += 2 if (idx_c == len(a) - 1 and k + 1 < len(args)) else 1
                            val_consumed = True
                            break
                        if ch_c in ("m", "A", "B", "C"):
                            k += 2 if (idx_c == len(a) - 1 and k + 1 < len(args)) else 1
                            val_consumed = True
                            break
                    if not val_consumed:
                        k += 1
                    continue
            if after_dd or not a.startswith("-"):
                pos_args.append(a)
            k += 1
        if is_recursive:
            path_args = pos_args if has_explicit_pat else pos_args[1:]
            for p in path_args:
                if _is_unbounded_target(p):
                    return True
    return False


def check_unbounded_scan(command: str, depth: int = 0) -> bool:
    if depth > 3:
        return True
    cmd_clean = command.strip()
    if not cmd_clean:
        return False
    for sub_cmd in _extract_unquoted_subshells(cmd_clean):
        if check_unbounded_scan(sub_cmd, depth + 1):
            return True
    for seg in _split_shell_segments(cmd_clean):
        if _segment_has_unbounded_scan(seg.strip(), depth=depth):
            return True
    return False

def main():
    try:
        raw_input = sys.stdin.read()
        if not raw_input:
            sys.exit(0)
        payload = json.loads(raw_input)
    except Exception:
        sys.exit(0)

    tool_call = payload.get("toolCall", {})
    tool_name = tool_call.get("name", "")
    args = tool_call.get("args", {})
    command = args.get("CommandLine", "")

    # 1. Interceptação de comandos não delimitados em run_command
    if tool_name == "run_command" and check_unbounded_scan(command):
        output = {
            "decision": "deny",
            "reason": "[OPT-002 SCOPED EXECUTION] Varredura recursiva não delimitada bloqueada. Especifique um subdiretório do projeto ou utilize '-maxdepth 3' para evitar sobrecarga de I/O."
        }
        sys.stdout.write(json.dumps(output))
        sys.exit(0)

    # 2. Comando seguro e dentro do escopo
    sys.exit(0)

if __name__ == "__main__":
    main()

