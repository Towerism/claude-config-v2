"""commit_reminder: one fixed line of context when a `git commit` runs (ADR-0021). Each case runs the real hook.

Accepted false negatives: a quoted `-C "my dir"` or `-c opt="a b"`, and git aliases such as `git ci`.
"""

import json
import subprocess
import sys

import pytest

from tests.conftest import ROOT

HOOK = ROOT / "config" / "hooks" / "commit_reminder.py"


def context(command):
    payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}
    done = subprocess.run([sys.executable, "-I", str(HOOK)], input=json.dumps(payload).encode(),
                          capture_output=True, timeout=10, check=False)
    assert done.returncode == 0 and done.stderr == b""
    if not done.stdout:
        return None
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse" and "permissionDecision" not in out
    return out["additionalContext"]


@pytest.mark.parametrize("command", [
    'git commit -m "x"', "git add a && git commit -am x", "git -C /tmp/r commit --amend",
    "git -c user.name=x commit -F m.txt", "git --no-pager commit -q",
    "git commit -m \"$(cat <<'EOF'\nfeat: x\nEOF\n)\"",
])
def test_a_commit_gets_the_reminder(command):
    assert "design-review-before-commit" in context(command)


@pytest.mark.parametrize("command", [
    "git log --grep commit", "git commit-tree abc", "legit commit -m x",
])
def test_other_commands_get_nothing(command):
    assert context(command) is None
