# Jira commands

## Settings

Read the `jira` object in `$XDG_CONFIG_HOME/claude-config/local.json` (`~/.config/claude-config/local.json` when `XDG_CONFIG_HOME` is unset). The file lives only on the machine; nothing in claude-config writes or commits it. Other keys in it are ignored.

```json
{
  "jira": {
    "project": "PAY",
    "states": { "inProgress": "In Progress", "review": "In Review", "done": "Done" },
    "defaultIssueType": "Task",
    "addToActiveSprint": true,
    "labelsCommand": "python3 -I ~/tools/outcome_labels.py"
  }
}
```

`project` and the three `states` are required: when one is missing, skip the Jira update and show the user this example. `defaultIssueType` defaults to `Task`; `addToActiveSprint` to `false`. `labelsCommand` is optional: a command that prints the allowed outcome labels, one `name<TAB>meaning` per line. Unset, tickets get no labels from this skill. The values are invented; each project sets its own.

## Commands

`ankitpokhrel/jira-cli`, checked against 1.7.0. It needs `jira init` done and `JIRA_API_TOKEN` exported.

| Event | Command |
|---|---|
| Who am I | `jira me` |
| Read | `jira issue view KEY --raw` (`fields.status.name`, `fields.assignee`) |
| Search | `jira issue list -p <project> -q "statusCategory != Done" --plain --no-headers --columns key,summary,status,assignee --paginate 0:10 -- "<words>"`, then without `-q`; exit 1 with "No result found" means no match |
| Create | `jira issue create -p <project> -t <defaultIssueType> -s "<title>" --template "$tmp/body.md" -a "$(jira me)" --no-input`; add `-P <EPIC>` for a ticket under an epic and `-l <label>` once per label; the new key is in the output |
| Create an epic | `jira issue create -p <project> -t Epic -s "<title>" --template "$tmp/body.md" -a "$(jira me)" --no-input`; add `-l <label>` once per label |
| Set parent only | `jira issue edit KEY -P <EPIC> --no-input < /dev/null`. Why: with stdin left open the command hangs, and text on stdin replaces the description |
| Assign | `jira issue assign KEY "$(jira me)"` |
| Move | `jira issue move KEY "<state>"`; skip it when the ticket is already there |
| Sprint | `jira sprint list --state active --plain --no-headers --columns ID,NAME`; with exactly one row, `jira sprint add <ID> KEY`; with none or several, tell the user and skip |
| Description | `jira issue edit KEY --no-input < "$tmp/body.md"`; an existing parent is kept |
| Comment | `jira issue comment add KEY --template "$tmp/comment.md" --no-input` |

Pass `-P` only where a parent is being set. Read a ticket back after a write with `jira issue view KEY --raw`. Why: `jira issue list` goes through the search endpoint, which can lag behind a write.

"Invalid transition" on a move means the project's workflow has no direct move from the current state: tell the user which state the ticket is in.

## Filing rules

These apply whenever this skill creates a ticket or epic, or rewrites a title or description (events 1, 2 and 3).

1. **Description opener.** The description's first paragraph is one sentence, `**Why it matters:** <who benefits and how>`, followed by a blank line. Event 3 rewrites keep it first. Why: jira-cli turns markdown into wiki markup and glues a plain first paragraph onto a heading or list that follows it; the bold form goes through clean.
2. **Title and Why-line review.** Before filing, give a reviewer subagent with no other context the session's CLAUDE.md rules for text stakeholders read, the ticket's sources, and each new or changed title and Why line. Rewrite any that fail until the reviewer passes them. Why: the writer cannot see which of their own words an outsider won't follow. Done when the reviewer passes every title and Why line.
3. **Labels.** When `labelsCommand` is set, run it and give each ticket and epic exactly one label from its output, plus one label per repo the work changes, named exactly as the repo. If the command fails, follow "When a call fails" in SKILL.md and file without the outcome label.
4. **Epics.** When an effort already has 2 or more tickets, put them under an epic whose title names the outcome and whose description opens as in rule 1. Never split work into more tickets to reach 2. Search for an open epic first and reuse a clear match. When an effort grows from 1 ticket to 2, in order:
   1. Create the epic (or reuse the match). Done when you have its key.
   2. File the new ticket with `-P <EPIC>`. Done when the create output shows its key.
   3. Set the first ticket's parent with the "Set parent only" command. Done when `jira issue view <FIRST> --raw` shows `fields.parent.key` equal to the epic.
