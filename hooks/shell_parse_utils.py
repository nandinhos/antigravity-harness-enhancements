#!/usr/bin/env python3
"""
Utilitários compartilhados de tokenização e segmentação shell para
hooks_dispatcher.py e scoped_execution_guard.py.
"""
from __future__ import annotations

COMMENT_PREV_CHARS = frozenset({" ", "\t", "\n", "\r", ";", "&", "|", "(", ")", "<", ">"})

TRANSPARENT_WRAPPERS = frozenset({
    "sudo", "env", "exec", "nohup", "time", "timeout", "nice", "command",
})

WRAPPER_VAL_FLAGS_BY_CMD: dict[str, frozenset[str]] = {
    "sudo": frozenset({"-u", "-g", "-C", "-h", "-p", "-r", "-t", "-U", "--user", "--group", "--chdir"}),
    "env": frozenset({"-u", "-C", "--unset", "--chdir"}),
    "exec": frozenset({"-a"}),
    "timeout": frozenset({"-s", "-k", "--signal", "--kill-after"}),
    "nice": frozenset({"-n", "--adjustment"}),
    "command": frozenset(),
    "nohup": frozenset(),
    "time": frozenset(),
}


def skip_shell_comment(text: str, idx: int, at_token_start: bool) -> int | None:
    """Se text[idx] iniciar comentário unquoted no início de token, retorna índice da quebra de linha ou len(text)."""
    if text[idx] != "#" or not at_token_start:
        return None
    n = len(text)
    k = idx + 1
    while k < n and text[k] not in ("\n", "\r"):
        k += 1
    return k


def extract_unquoted_subshells(command: str) -> list[str]:
    """Extrai corpos de $(...), <(...), >(...) e backticks fora de aspas simples."""
    subs: list[str] = []
    in_single = False
    in_double = False
    escaped = False
    at_token_start = True
    i, n = 0, len(command)
    while i < n:
        ch = command[i]
        if escaped:
            escaped = False
            if ch != "\n":
                at_token_start = False
            i += 1
            continue
        if ch == "\\" and not in_single:
            escaped = True
            i += 1
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            at_token_start = False
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            at_token_start = False
            i += 1
            continue
        if not in_single:
            if not in_double:
                comment_end = skip_shell_comment(command, i, at_token_start)
                if comment_end is not None:
                    i = comment_end
                    at_token_start = True
                    continue
            if (ch == "$" or (not in_double and ch in ("<", ">"))) and i + 1 < n and command[i + 1] == "(":
                depth = 1
                j = i + 2
                sub_single = False
                sub_double = False
                sub_escaped = False
                sub_at_token_start = True
                while j < n and depth > 0:
                    sch = command[j]
                    if sub_escaped:
                        sub_escaped = False
                        if sch != "\n":
                            sub_at_token_start = False
                        j += 1
                        continue
                    if sch == "\\" and not sub_single:
                        sub_escaped = True
                        j += 1
                        continue
                    if sch == "'" and not sub_double:
                        sub_single = not sub_single
                        sub_at_token_start = False
                        j += 1
                        continue
                    if sch == '"' and not sub_single:
                        sub_double = not sub_double
                        sub_at_token_start = False
                        j += 1
                        continue
                    if not sub_single and not sub_double:
                        comment_end = skip_shell_comment(command, j, sub_at_token_start)
                        if comment_end is not None:
                            j = comment_end
                            sub_at_token_start = True
                            continue
                        if sch == "(":
                            depth += 1
                        elif sch == ")":
                            depth -= 1
                        sub_at_token_start = sch in COMMENT_PREV_CHARS
                    else:
                        sub_at_token_start = False
                    j += 1
                if depth == 0:
                    subs.append(command[i + 2:j - 1])
                    i = j
                    at_token_start = False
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
                    at_token_start = False
                    continue
        if not in_single and not in_double:
            at_token_start = ch in COMMENT_PREV_CHARS
        else:
            at_token_start = False
        i += 1
    return subs


def split_shell_segments(command: str) -> list[str]:
    """Divide segmentos por &&, ||, ;, |, & (exceto redirecionamento) e quebra de linha fora de aspas/subshells."""
    segs: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    escaped = False
    at_token_start = True
    prev_unquoted_sub_prefix = False
    paren_stack: list[bool] = []
    i, n = 0, len(command)
    while i < n:
        ch = command[i]
        if escaped:
            buf.append(ch)
            escaped = False
            if ch != "\n":
                at_token_start = False
            prev_unquoted_sub_prefix = False
            i += 1
            continue
        if ch == "\\" and not in_single:
            buf.append(ch)
            escaped = True
            prev_unquoted_sub_prefix = False
            i += 1
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
            at_token_start = False
            prev_unquoted_sub_prefix = False
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
            at_token_start = False
            prev_unquoted_sub_prefix = False
            i += 1
            continue
        if not in_single and not in_double:
            comment_end = skip_shell_comment(command, i, at_token_start)
            if comment_end is not None:
                i = comment_end
                at_token_start = True
                prev_unquoted_sub_prefix = False
                continue
            if ch == "(":
                paren_stack.append(prev_unquoted_sub_prefix)
                at_token_start = True
                prev_unquoted_sub_prefix = False
            elif ch == ")" and paren_stack:
                is_word_sub = paren_stack.pop()
                at_token_start = not is_word_sub
                prev_unquoted_sub_prefix = False
            elif not paren_stack:
                if command.startswith("&&", i) or command.startswith("||", i):
                    segs.append("".join(buf))
                    buf = []
                    at_token_start = True
                    prev_unquoted_sub_prefix = False
                    i += 2
                    continue
                if ch in (";", "|", "\n", "\r") or (
                    ch == "&"
                    and not (i > 0 and command[i - 1] in (">", "<"))
                    and not (i + 1 < n and command[i + 1] == ">")
                ):
                    segs.append("".join(buf))
                    buf = []
                    at_token_start = True
                    prev_unquoted_sub_prefix = False
                    i += 1
                    continue
        buf.append(ch)
        if not in_single and not in_double:
            if ch not in ("(", ")"):
                at_token_start = ch in COMMENT_PREV_CHARS
                prev_unquoted_sub_prefix = ch in ("$", "<", ">")
        else:
            at_token_start = False
            prev_unquoted_sub_prefix = False
        i += 1
    if buf:
        segs.append("".join(buf))
    return segs
