# ADR-0019: Fresh-session handoff at OMC stage boundaries

**Status:** Accepted 2026-11-25, issue #99. Amended 2026-11-25, issue #103: background jobs (decision 5). Amended 2026-12-19, issue #135: starting a new claude process at a tmux handoff was tried and withdrawn (see [Starting a new claude process was withdrawn](#starting-a-new-claude-process-was-withdrawn)). Amended 2026-12-26, issue #141: the limit is also checked during a turn (decision 6), and autopilot, ralph and team runs hand off at the limit (decision 7).

## Context

V1's `fresh-session-handoff` skill was dropped, and nothing writes a cold-start note for an arbitrary session ([gap analysis](../gap-analysis.md)). Long OMC sessions fill the context until autocompaction summarises it, at whatever point in a task that happens. The owner wants the session to start fresh at a natural break instead, with no keystroke.

Claude Code has no hook output or tool that runs `/clear` or starts a new session. A trial on Claude Code 2.1.332, with Haiku in a tmux session, showed that a Stop hook which starts a detached `tmux send-keys '/clear' Enter` does clear the session, and that the fresh session then waits until a prompt is typed.

## Decision

1. **A `session-handoff` skill decides when and what.** It tells the model to hand off between skills, before the next stage skill is invoked: once a spec is written, once a plan is approved, once an execute run is done, when a hook reports context past the limit, and when the owner asks for a handoff and the next step is known. It also says when not to: outside an interactive tmux session or a background job, at a stage boundary inside an autopilot, ralph or team run, and while an ultragoal `/goal` is active. The model writes the note to `.omc/handoffs/<session id>.md` and ends its turn; the model picks the moment and the next skill.
2. **One Stop hook, `handoff_stop.py`, does the typing.** In an interactive session (`CLAUDE_CODE_ENTRYPOINT=cli`) inside a tmux pane, once a note for the session exists, it types `/clear` and then a prompt naming the note into `$TMUX_PANE`, once per note. Past min(60% of the context window, 300,000 tokens), read from OMC's HUD statusline cache, it blocks one stop per session so the model gets a chance to write a note. It never blocks a stop that is already re-entrant (`stop_hook_active`), as OMC's own Stop hook avoids it too.
3. **The prompt names the note; there is no SessionStart hook.** The fresh session needs a typed prompt anyway, so that prompt tells it to read the note and run its next skill.
4. **tmux becomes an optional runtime dependency,** and this is the repo's first Stop hook. Without tmux the hook does nothing.
5. **A background job gets a new background job.** A session started with `claude --bg` has no pane to type into. When the hook sees `CLAUDE_JOB_DIR` and no usable pane, it runs `claude --bg "<prompt>"` from the project directory instead of typing `/clear`, once per note, and the context-limit block applies there too. A pane wins when both are present. On Claude Code 2.1.332, a job's Stop hook saw `CLAUDE_JOB_DIR` and no `TMUX_PANE`, and a chain of three jobs, each started from the previous job's Stop hook with its environment inherited, ran with a job directory and session id of its own each. The old job is left idle in `claude agents`. The new job is started without the old job's command-line flags, such as its model.
6. **The limit is also checked during a turn.** The same hook runs on `PostToolBatch`, which Claude Code fires after each batch of tool calls and before the next model call. Past the limit, it tells the model once per session to load the skill. A Stop hook alone speaks only when the turn ends, and one turn can use more than the whole limit. Subagents fire the event too, under their parent's session id, so a call that carries an `agent_id` is ignored. The hook still sends `/clear` only from Stop.
7. **At the limit, or when the owner asks, a running autopilot, ralph or team run is cancelled, handed off and restarted.** The note carries the phase, the spec and plan paths and, for ralph, the paths of its story files, and it names the same workflow as the next skill. The cancel comes first because OMC blocks the end of a turn while a run is active. The owner chose this on 2026-12-23, to keep the workflow's continuity across sessions. In a live check on Claude Code 2.1.358 with the limit lowered, a session running autopilot got the message in the middle of a turn, cancelled the run and wrote its note. The fresh session reloaded autopilot and completed the remaining tasks, starting at the one the note named. Ralph and team restarts have not been run live.

## Alternatives considered

- A new `claude -p` process per stage, or a subagent per stage: both leave the user's terminal; the owner chose a clear in the same pane.
- OMC's `spawn-next` chain: it halts when a session is cleared.
- Detecting OMC stages in the hook: the routing belongs to the model, which already knows which skill comes next.
- OMC's context guard as the trigger: it takes only a percentage, so it cannot express the 300,000-token cap, and it advises `/compact`.
- A SessionStart hook injecting the note: a second hook, plus guards against injecting an old note later, when the typed prompt can name the file.
- Cancelling ralph, handing off and restarting it: first rejected because ralph keeps its stories per session. Decision 7 adopts it, with the note carrying the story files' paths.
- Checking on `PostToolUse`: it runs the hook once for every call in a parallel batch, for the same result.
- Repeating the message during the turn: the first one stays in context, so a repeat adds nothing.

## Consequences

- The handoff depends on Claude Code accepting a typed `/clear` after the delays in the hook. A Claude Code release may change that; the scripted tmux check is rerun on upgrade.
- The limit depends on OMC's HUD cache schema. A change there makes the limit go silent, and OMC's own 75% guard speaks instead.
- Sessions outside tmux that are not background jobs, nested `claude -p` runs and sessions without the HUD statusline get no handoff and no forced limit.
- The background route depends on `claude --bg` and `CLAUDE_JOB_DIR` behaving as they did on 2.1.332. If a release sets `TMUX_PANE` in jobs, the pane route would take over and type into that pane.
- A ralph run restarted after a handoff takes the checks that already fail as its new baseline, so the note lists the ones the old run broke and had not fixed.
- Keys the user types at the same moment can interleave with the typed ones. Old notes and markers stay in `.omc/handoffs/`.

## Starting a new claude process was withdrawn

`/clear` keeps the claude process, and Claude Code reads the `env` block of `settings.json` only when the process starts. On 2026-12-18, after a model id was changed there, three sessions that had handed off with `/clear` kept the old one. That day, issue #133 changed decision 2: the hook typed `/exit` and then `claude '<prompt>'` into the pane, so that the fresh session would start with the current settings. On 2026-12-19 that change was withdrawn, and decision 2 is back as written above, because the owner saw the handoff hang in two ways:

- On the owner's machine `claude` is a zsh function that asks which Claude config directory to use, and the typed line stopped at that question.
- Claude Code wouldn't exit on `/exit` while background agents or shells were running.

A change to the `settings.json` env now reaches a running session only when the owner restarts that session by hand.

## Follow-ups

- A route for sessions outside tmux that are not background jobs, and a transcript fallback for context use without the HUD cache.
