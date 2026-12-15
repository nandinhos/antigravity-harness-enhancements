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
import re
import shlex

_UNBOUNDED_TARGETS = ("/", "~", "$HOME", "${HOME}", "/etc", "/var", "/usr", "/opt")
_FIND_NAME_FLAGS = frozenset({"-name", "-iname", "-path", "-ipath", "-wholename", "-regex", "-iregex"})
_GREP_VAL_FLAGS = frozenset({
    "-e", "--regexp", "-f", "--file", "-m", "--max-count",
    "-A", "-B", "-C", "--after-context", "--before-context", "--context",
    "--include", "--exclude", "--exclude-dir", "--label",
})


def _is_unbounded_target(raw: str) -> bool:
    t_raw = raw.strip().strip("\"'")
    t = t_raw.rstrip("/") or "/"
    if t in _UNBOUNDED_TARGETS:
        return True
    if re.fullmatch(r"/(?:home|Users)/[^/\s]+", t):
        return True
    return False


_COMMENT_PREV_CHARS = frozenset({" ", "\t", "\n", "\r", ";", "&", "|", "(", ")", "{", "}"})


def _skip_shell_comment(text: str, idx: int) -> int | None:
    """Se text[idx] iniciar comentário unquoted, retorna índice da quebra de linha ou len(text)."""
    if text[idx] != "#":
        return None
    if idx > 0:
        prev = text[idx - 1]
        if prev not in _COMMENT_PREV_CHARS:
            return None
        if prev == "{" and idx >= 2 and text[idx - 2] == "$":
            return None
    n = len(text)
    k = idx + 1
    while k < n and text[k] not in ("\n", "\r"):
        k += 1
    return k


def _extract_unquoted_subshells(command: str) -> list[str]:
    """Extrai corpos de $(...) e backticks fora de aspas simples."""
    subs: list[str] = []
    in_single = False
    in_double = False
    escaped = False
    i, n = 0, len(command)
    while i < n:
        ch = command[i]
        if escaped:
            escaped = False
            i += 1
            continue
        if ch == "\\" and not in_single:
            escaped = True
            i += 1
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            i += 1
            continue
        if not in_single:
            if not in_double:
                comment_end = _skip_shell_comment(command, i)
                if comment_end is not None:
                    i = comment_end
                    continue
            if (ch == "$" or (not in_double and ch in ("<", ">"))) and i + 1 < n and command[i + 1] == "(":
                depth = 1
                j = i + 2
                sub_single = False
                sub_double = False
                sub_escaped = False
                while j < n and depth > 0:
                    sch = command[j]
                    if sub_escaped:
                        sub_escaped = False
                        j += 1
                        continue
                    if sch == "\\" and not sub_single:
                        sub_escaped = True
                        j += 1
                        continue
                    if sch == "'" and not sub_double:
                        sub_single = not sub_single
                        j += 1
                        continue
                    if sch == '"' and not sub_single:
                        sub_double = not sub_double
                        j += 1
                        continue
                    if not sub_single and not sub_double:
                        comment_end = _skip_shell_comment(command, j)
                        if comment_end is not None:
                            j = comment_end
                            continue
                        if sch == "(":
                            depth += 1
                        elif sch == ")":
                            depth -= 1
                    j += 1
                if depth == 0:
                    subs.append(command[i + 2:j - 1])
                    i = j
                    continue
            if ch == "`":
                j = i + 1
                while j < n and command[j] != "`":
                    if command[j] == "\\":
                        j += 2
                        continue
                    j += 1
                if j < n:
                    subs.append(command[i + 1:j])
                    i = j + 1
                    continue
        i += 1
    return subs


def _split_shell_segments(command: str) -> list[str]:
    """Divide segmentos por &&, ||, ;, | e quebra de linha fora de aspas/subshells."""
    segs: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    escaped = False
    paren_depth = 0
    i, n = 0, len(command)
    while i < n:
        ch = command[i]
        if escaped:
            buf.append(ch)
            escaped = False
            i += 1
            continue
        if ch == "\\" and not in_single:
            buf.append(ch)
            escaped = True
            i += 1
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
            i += 1
            continue
        if not in_single and not in_double:
            comment_end = _skip_shell_comment(command, i)
            if comment_end is not None:
                i = comment_end
                continue
            if ch == "(":
                paren_depth += 1
            elif ch == ")" and paren_depth > 0:
                paren_depth -= 1
            elif paren_depth == 0:
                if command.startswith("&&", i) or command.startswith("||", i):
                    segs.append("".join(buf))
                    buf = []
                    i += 2
                    continue
                if ch in (";", "|", "\n", "\r") or (
                    ch == "&"
                    and not (i > 0 and command[i - 1] in (">", "<"))
                    and not (i + 1 < n and command[i + 1] == ">")
                ):
                    segs.append("".join(buf))
                    buf = []
                    i += 1
                    continue
        buf.append(ch)
        i += 1
    if buf:
        segs.append("".join(buf))
    return segs


_WRAPPER_VAL_FLAGS_BY_CMD = {
    "sudo": frozenset({"-u", "-g", "-C", "-h", "-p", "-r", "-t", "-U", "--user", "--group", "--chdir"}),
    "env": frozenset({"-u", "-C", "--unset", "--chdir"}),
    "exec": frozenset({"-a"}),
    "timeout": frozenset({"-s", "-k", "--signal", "--kill-after"}),
    "nice": frozenset({"-n", "--adjustment"}),
}


def _segment_has_unbounded_scan(seg: str, depth: int = 0) -> bool:
    if depth > 3:
        return True
    seg_clean = seg.strip()
    if seg_clean and seg_clean[0] in ("(", "{"):
        inner = seg_clean[1:].strip()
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
        if base_tok in ("sudo", "env", "exec", "nohup", "time", "timeout", "nice", "command"):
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
        is_recursive = any(
            a == "--recursive"
            or (a.startswith("-") and not a.startswith("--") and any(c in ("r", "R") for c in a[1:]))
            for a in args
        )
        if is_recursive:
            args_before_dd = args[:args.index("--")] if "--" in args else args
            has_explicit_pat = any(
                a in ("-e", "--regexp", "-f", "--file")
                or a.startswith(("--regexp=", "--file="))
                or (a.startswith("-") and not a.startswith("--") and any(c in "ef" for c in a[1:]))
                for a in args_before_dd
            )
            pos_args: list[str] = []
            k = 0
            after_dd = False
            while k < len(args):
                a = args[k]
                if not after_dd and a == "--":
                    after_dd = True
                    k += 1
                    continue
                if not after_dd and a in _GREP_VAL_FLAGS and k + 1 < len(args):
                    k += 2
                    continue
                if not after_dd and a.startswith("-") and not a.startswith("--"):
                    val_idx = next((idx_c for idx_c, ch_c in enumerate(a[1:], start=1) if ch_c in "efmABC"), None)
                    if val_idx is not None:
                        if val_idx == len(a) - 1 and k + 1 < len(args):
                            k += 2
                        else:
                            k += 1
                        continue
                if after_dd or not a.startswith("-"):
                    pos_args.append(a)
                k += 1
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

