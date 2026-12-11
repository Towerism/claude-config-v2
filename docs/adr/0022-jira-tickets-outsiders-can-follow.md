# ADR-0022: Jira tickets that readers outside the team can follow

**Status:** Accepted 2026-12-11, issue #127. Amends ADR-0014 (decision 2: a Jira event may make more than one tracker update).

## Context

The owner's team reports its work to people outside the team through standups, and some standup posts list only ticket keys, so those readers see nothing but the Jira titles. A month-long audit of the team's tickets found that about two thirds of the titles used internal names or described an implementation step, and few said what changes and for whom. Labels tracked release dates, repo families and versions but never what the work delivered, and some large efforts had no epic. Nothing in a description had to say why the work matters.

ADR-0014 made each event in `issue-lifecycle` one tracker update. Grouping tickets under an epic needs more than one: the epic is created, and a child is linked to it.

## Decision

On the Jira path only (GitHub and Gitea are unchanged), `references/jira.md` gains "Filing rules":

1. Every description this skill writes opens with one sentence, `**Why it matters:** …`, as its own paragraph.
2. Before filing, a reviewer subagent with no other context checks each new or changed title and Why line against the session's CLAUDE.md rules for text stakeholders read. The session rewrites each one the reviewer fails until the reviewer passes it.
3. When the optional `labelsCommand` setting is set, each ticket and epic gets exactly one outcome label from its output and one label per repo the work changes, named exactly as the repo.
4. An effort that already has 2 or more tickets goes under an epic, with an outcome title and its own Why line. When an effort grows from 1 ticket to 2, the first ticket moves under the epic too; the steps are in `references/jira.md`.

Decision 3 of ADR-0014 is unchanged: the skill asks the user no new question.

## Why the opener is bold

jira-cli 1.7.0 converts the markdown it is given into Jira wiki markup. A local capture of its requests showed that a plain first paragraph followed by a heading, list or rule is sent glued to it (`Why it matters: X.h2. Problem`), on create and on edit. The bold form went out clean in every shape tried, and Jira already holds tickets edited through jira-cli whose first paragraph is a bold run followed by plain text.

## Why the parent-only command reads /dev/null

`jira issue edit KEY -P EPIC` waits on stdin when it is left open, and replaces the description when text arrives there. Reading `/dev/null` sends only the parent. A description edit needs no `-P`: it keeps an existing parent, because jira-cli reads the issue first and sends the parent back. So `-P` is passed only when a parent is being set.

## Alternatives rejected

- **A plain-text opener.** jira-cli glues it to the next block.
- **The label list in `local.json`.** A second machine would retype the list, and the copies would drift. A command that prints the list keeps one copy.
- **A prefixed repo label (`repo-x`).** The repo labels the owner's team already uses are bare repo names, and Jira's label search has no wildcard, so a prefix wouldn't let anyone search all repo labels at once.
- **One ticket per repo, under an epic, for every plan that touches two or more repos.** That would split work the owner now files as one ticket; the rule waits until an effort already has two tickets.

## Consequences

- Each filing that adds or changes a title runs a reviewer subagent, and again after each rewrite.
- A machine that files outcome labels needs one `labelsCommand` line in `local.json`. Without it, no labels are added.
- Older tickets gain a Why line only when this skill rewrites their description.
