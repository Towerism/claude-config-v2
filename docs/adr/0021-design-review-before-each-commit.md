# ADR-0021: A design review before each commit, against a code-design reference file

**Status:** Accepted 2026-12-10, issue #125. Amends ADR-0020 (its consequence that readable code is left to the session's judgement) and ADR-0011 (decision 5, the abstraction bullet).

## Context

ADR-0020 stopped loading `minimal-code-discipline` because the code written under it was hard to read, and left readable code to the session's judgement. The owner then asked for "clean, well-engineered code. not just code that is simple, although this often follows", code that stays easy to update and understand two to four years on, having seen "very questionable decisions … that can only be caught with an eye for design patterns, code smells".

The research behind this decision found:

- In one preprint (GPT models only), quality prompts cut the initial erosion of agent code but had little effect on how much it eroded with each later change. In another preprint, single-call quality instructions raised the maintainability issues an analyzer counted. Context files did not raise task success and added about 20% cost. In a third preprint, on one model and a simple task, compliance with written rules sat near 55-68% and tended to fall as a session went on.
- In one preprint, a review turn lowered how often agents kept a silently swallowed exception in their code, for every agent tested. It measured only that one design failure.
- Evidence on function size, comments, patterns and reuse is absent or mixed, and experts disagree: Martin and Ousterhout on function size and comments, Beck and Metz on removing duplication. The owner's own rulings point both ways: a rewrite into small named functions was "way more readable", and gold plating, building more than anyone needs, is "an anti-pattern".
- In a small sample of six recent agent-written PRs in the owner's repos, most of them small fixes, the recurring design findings were values copied across files and parallel concerns threaded through one function. Errors were swallowed without a trace, and prose retold the code. Only one finding was over-structuring.

## Decision

1. **A reference file names the design failures to avoid.** `refs/code-design.md` in the private store (ADR-0018) holds a catalogue of failure shapes, each with a symptom a reviewer can spot in a diff, a default severity, a fix and the strength of its evidence; a principles section; Fowler's code smells and a selection of Ousterhout's red flags, each mapped to a catalogue entry; and pointers to the linter rules that catch mechanical hazards. Writers, planners and reviewers use the same file.
2. **Its row fires at four moments:** writing or changing code, planning a change's structure, reviewing code, and before each commit that changes code.
3. **A design review runs before each commit that changes code.** A fresh reviewer subagent reviews the diff against the file and rates each finding real, minor or taste. Real findings are fixed before the commit; one the author still disputes after a second round goes to the owner in the PR body as disputed and does not block. Minor and taste findings are listed in the session report and the PR body. The procedure lives in the file, so the row is the only line the guardrails gain.

   When a session runs `git commit`, a hook (`commit_reminder.py`) adds one line of context naming the review. Claude Code delivers that line with the command's result, so a session that skipped the review sees it right after the commit. The hook never blocks: the guards ADR-0010 removed interfered with OMC's workflows, and this one only adds context.
4. **Structure is added only for today's readers and changes.** A function is extracted, a fact given one home or a layer added only when it serves a reader today, or a change of a kind the repo already makes. A hypothetical future need does not count, and a finding that cannot name such a reader or change is taste at most.
5. **The abstraction rule moves into the file** (amends ADR-0011 decision 5). "Ask for an abstraction only when it makes the code easier to read or maintain" now sits in the file beside decision 4's rule, which gives a reviewer a test to check the abstraction rule against; the guardrails keep their line cap.
6. **The change merges only after a blind check passes.** On three held-out past tasks, the file with its review is compared with no file and with a placebo file of the same length. A fresh agent without the file makes a follow-up change to each result, and the owner judges the results without knowing which version made them. The pass bar and what each outcome leads to were fixed before any arm ran.

## Alternatives rejected

- **The file alone.** Guidance shifts first drafts and does little about the drift each later change adds.
- **The review alone.** A reviewer with no shared list rates by its own taste, and writers and planners get nothing before a diff exists.
- **Lean toward structure** (always extract, always one home). Nothing in the evidence on function size or patterns supports it as a default, and it invites speculative layers.
- **Lean toward less code** (the shortest diff). It is the approach ADR-0020 removed, because it produced code that was hard to read.
- **A rule line in the guardrails for the review.** An always-loaded line would restate the moment the row already names.
- **A hook that blocks a commit until a review is recorded.** It would need the review's result in a form a hook can check, and a blocked commit stalls the workflows a blocking guard interfered with before (ADR-0010).
- **A reminder that inspects the staged files.** Before git runs, the index doesn't show what `git commit -a` or `git commit <path>` will stage, and reading it means running git on the repo's own config from a hook, which would need the hardened git plumbing of `host_default.py` copied into a second hook. The hook's line says which commits it applies to instead.
- **A quality gate at OMC's review stage, or a new shipped reviewer agent.** OMC's review is not guaranteed to run (ADR-0017), so a gate there misses commits made outside it; a shipped agent must preload a shipped skill, which the private file cannot be.
- **Raising the line cap.** Moving the abstraction rule into the file it belongs with keeps the cap.

## Consequences

- Every commit that changes code costs one reviewer subagent, and a second round when it has real findings. The file loads whenever code is written, planned or reviewed.
- The main cost of a review that holds a commit on real findings is over-flagging. Decision 4's test is meant to limit it, and the pre-merge check measures it on a diff the owner had already judged sound.
- The hook reminds but never blocks: a session that ignores the reminder is not stopped. Every commit, including one that changes no code, costs one line of context.
- The file loads in full at every moment its row names. Splitting Fowler's and Ousterhout's tables into a file of their own would cost a second always-loaded row.
- A machine without the private store has neither the file nor the review, as for every reference file (ADR-0018).
- Drift over many changes, and kinds of diff the check's tasks did not cover (Python, Ansible), were not measured.
