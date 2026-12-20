from __future__ import annotations

import unittest
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
HOOKS_DIR = REPO_ROOT / "hooks"
if str(HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(HOOKS_DIR))

from scoped_execution_guard import check_unbounded_scan


class TestScopedExecutionGuard(unittest.TestCase):
    def test_blocks_unbounded_find_and_grep_variants(self) -> None:
        blocked = (
            "find /",
            "find ~",
            "find $HOME",
            "find -L /",
            "find /home/user-1 -name '*.py'",
            "find /Users/dev -type f",
            "find /etc/",
            "find ~/",
            "find -- /",
            "find / -name '-maxdepth'",
            "echo ok\nfind /",
            "echo $(find / -type f)",
            "bash -c 'find / -type f'",
            "env -S \"find / -type f\"",
            "echo ok & find / -type f",
            "env -u FOO find / -type f",
            "(find / -type f)",
            "{ find / -type f; }",
            "if true; then find / -type f; fi",
            "for x in 1; do find / -type f; done",
            "exec find / -type f",
            "exec -a myfind find / -type f",
            "2>/dev/null find / -type f",
            ">/tmp/results find / -type f",
            "2> /dev/null find / -type f",
            "cat <(find / -type f)",
            "tee >(find / -type f)",
            "timeout 60 find / -type f",
            "timeout -s KILL 5s find / -type f",
            "command -p find / -type f",
            "( ( ( ( find / -type f ) ) ) )",
            'echo "$(printf \')\'; find / -type f)"',
            "grep -r -efoo /",
            "grep -rn foo /",
            "grep --recursive foo /",
            "grep -r foo / | head",
            "grep -R foo ~ 2>/dev/null",
            "echo ok && find /",
            "echo ok # (\nfind / -type f",
            "echo ok # '\nfind / -type f",
            'echo ok # "\nfind / -type f',
            'echo "$(echo ok # (\nfind / -type f)"',
            "( echo ok # (\nfind / -type f )",
            "echo foo}#bar; find / -type f",
            "echo foo{#bar; find / -type f",
            "( # )\nfind / -type f )",
            "echo foo\\ #bar; find / -type f",
            "echo foo\\;#bar; find / -type f",
            "echo foo\\\\ #bar\nfind / -type f",
            "echo foo\\\n#bar; find / -type f",
            "echo foo \\\n# (\nfind / -type f",
            "echo $(true)#bar; find / -type f",
            "(echo ok)# (\nfind / -type f",
            "find /./ -name x",
            "find /tmp/.. -name x",
            "find /home/user/.. -name x",
            "(echo a; find /) 2>/dev/null",
            "grep -rCe pat /",
            "grep -d recurse pat /",
            "grep --dereference-recursive pat /",
        )
        for cmd in blocked:
            with self.subTest(blocked=cmd):
                self.assertTrue(check_unbounded_scan(cmd), f"Deveria bloquear: {cmd}")

    def test_allows_bounded_or_scoped_scans(self) -> None:
        allowed = (
            "find / -maxdepth 2 -name '*.log'",
            "find src/ -name '*.py'",
            "grep -rn foo src/",
            'grep -rn "/" src/',
            "grep -r --after-context 1 / src",
            "grep -r -nA 1 / src",
            "grep -R pattern ./tests",
            "echo 'find /' && ls src/",
            'grep -rn "#" src/',
            "echo foo#bar && ls src/",
            "echo ${#HOME} # find /\nls src/",
            "echo foo\\ #bar && ls src/",
            "echo foo\\\\ # find /\nls src/",
            "grep -e -r pat src/",
            "grep -- -r /",
        )
        for cmd in allowed:
            with self.subTest(allowed=cmd):
                self.assertFalse(check_unbounded_scan(cmd), f"Não deveria bloquear: {cmd}")


if __name__ == "__main__":
    unittest.main()
