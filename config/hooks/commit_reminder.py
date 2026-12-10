"""PreToolUse hook for Bash: when the session runs a `git commit`, add one line naming the design review (ADR-0021).

The rule and its procedure live in the private reference file `refs/code-design.md`. Claude Code shows a PreToolUse hook's context next to the tool's result, so the line arrives after the commit has run: it catches a skipped review and points it at the commit just made; it cannot stop the commit. It never blocks and never asks.

It does not look at what the commit holds: before git runs, the index doesn't show what
`git commit -a` or `git commit <path>` will stage, and reading the index would mean running git
on the repo's config. The line says which commits it applies to, so a commit that changes no
code costs one line of context. A commit that fails still gets the line; it costs one line. A command that only mentions `git commit` in text gets the same
line. Prints the fixed line or nothing, always exits 0.
"""

from __future__ import annotations

import contextlib
import json
import re
import sys

# `git`, then global options (`-C dir`, `-c key=value`, `--flag`, `--flag=value`), then `commit`.
GIT_COMMIT = re.compile(r"(?:^|[\s;&|(])git(?:\s+-[Cc]\s+\S+|\s+--?[\w-]+(?:=\S+)?)*\s+commit(?![\w-])")
REMINDER = (
    "This git commit has run. Design review rule (refs/code-design.md, section design-review-before-commit): "
    "a commit that changes code (not only markdown, lockfiles, generated files or data) needs a design review "
    "of its diff; if none covered this one, it is due now on this commit's diff, with real findings fixed in a "
    "follow-up commit rather than by rewriting this one."
)


def main() -> None:
    remind = False
    with contextlib.suppress(Exception):  # hook contract: exit 0, fixed code
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        tool_input = payload.get("tool_input")
        command = tool_input.get("command") if isinstance(tool_input, dict) else None
        remind = payload.get("tool_name") == "Bash" and isinstance(command, str) and bool(GIT_COMMIT.search(command))
    if remind:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": REMINDER}}))


if __name__ == "__main__":
    try:
        main()
    finally:
        sys.exit(0)
