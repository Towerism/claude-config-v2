---
name: session-handoff
description: Hand an OMC workflow off to a fresh session at a checkpoint (spec written, plan approved, execute done, a confirmed root cause, a finished issue, queued autopilot) or when a hook reports context past the handoff limit. Saves the session's durable lessons, writes a handoff note and ends the turn; the handoff_stop hook then types /clear and a prompt naming the note into the session's tmux pane, or starts a new background job with that prompt when the session is a `claude --bg` job, so the fresh session continues with no keystroke. Use at those checkpoints only. Not for other sessions outside tmux, nested claude -p runs, or while ralph or autopilot runs.
---

# Session handoff

A handoff replaces autocompaction with a clean break: this session writes a note, ends its turn, and the `handoff_stop` hook clears the session and types a prompt that tells the fresh session to read the note and run its next skill. In a background job it starts a new background job with that prompt instead. Work through the steps in order; stop at the first one that says not to hand off, and carry on with the work.

## Steps

1. **Check that a handoff can complete.** In a subagent, don't hand off: report the checkpoint to the caller and stop. Why: a subagent's handoff note and `/clear` could land on the session that launched it. Run `echo "pane=${TMUX_PANE-} job=${CLAUDE_JOB_DIR:+yes} entrypoint=${CLAUDE_CODE_ENTRYPOINT-}"`. Hand off only when it prints `entrypoint=cli` and either a pane id (like `pane=%3`) or `job=yes`. Why: the hook types `/clear` into that pane, or, in a `claude --bg` job, starts a new background job; anywhere else nothing would start the fresh session and this one would just stop. Done when the values are printed, or you have decided not to hand off and continued the work.

2. **Check that no OMC run in this session would be lost.** Load the deferred tool with `ToolSearch("select:mcp__plugin_oh-my-claudecode_t__state_list_active")`, then call it with `session_id: "${CLAUDE_SESSION_ID}"`. Why the argument: without it the tool lists active modes across every session in the project, so another or a stale session's ralph would silently stop this handoff. If the tool is unavailable, an OMC continuation reminder in this turn is the signal instead.
   - ralph, autopilot, team or ultrapilot active: do not hand off. At a context-limit block, say in one line that the limit was reached inside that run, and continue. Why: OMC binds these runs to the session id, and ralph keeps its stories and feedback baseline per session, so a fresh session would start it over and lose the stories already passed.
   - Exception: autopilot that a keyword hook armed from the user's latest message, when the autopilot skill has not been invoked or loaded anywhere in this session (its state, read with `state_read`, has `awaiting_confirmation` set and `awaiting_confirmation_set_at` from that message), does not block. Clear it with `state_clear` (mode `autopilot`, this session) and name autopilot as the note's next skill. If the autopilot skill's text has run in this session, or you can't tell, treat autopilot as active. Why: autopilot starts only in a fresh session, and the keyword hook marks it active before any of its work has run; a run started with the slash command keeps that flag for its whole run, so the flag alone doesn't show that nothing has started.
   - ultragoal: hand off only between goals, with no `/goal` active, and name `ultragoal` resume as the next skill. Why: its ledger survives a new session, but an active `/goal` blocks the stop, so `/clear` would land during a forced continuation.
   - ralplan and deep-interview do not block a handoff: their checkpoints are step 3.
   Done when the tool (or the reminder) has shown which modes are active, and you have decided.

3. **Hand off only at a checkpoint.** A checkpoint is the point between two skills, before the next stage skill is invoked:
   - spec written: at deep-interview's execution bridge, instead of invoking the plan or execute skill;
   - plan approved: at ralplan's approval step, before it invokes ralph, team or execute, or where ralplan stops with the plan pending approval;
   - execute done: after a plain `execute` run, or a ralph or autopilot run, has finished, or an ultragoal goal has completed;
   - cause confirmed: a debugging root cause confirmed by a spike or the live system (not a theory), before planning or building the fix; the note carries the cause and its evidence;
   - issue done: an issue merged and verified with another next; the next issue goes in the note's next steps with what is known about it, even when it is small or was asked for mid-issue;
   - autopilot queued: before autopilot starts, with autopilot as the next skill (one run per session);
   - a hook block that names this skill;
   - you are asked to hand off, with the next step named or clear from the work.
   At a checkpoint, do not invoke the next skill: name it, with its arguments, as the note's next skill. Why: those skills chain into the next stage themselves, and a handoff after the chain would come too late to give the next stage a fresh context. Ralplan's review rounds run in this context, so there is no checkpoint during them. Done when you can name the checkpoint and the next skill.

4. **Save the session's durable lessons.** Load `/oh-my-claudecode:remember` with the Skill tool and run its workflow on this session: the corrections and instructions the user gave, and facts that will still hold in later sessions. Why: a lesson that lives only in this session's context is gone after the clear, and the user has to teach it again. Done when its output lists what was stored and where, or says nothing durable came up.

5. **Write the note** to `${CLAUDE_PROJECT_DIR}/.omc/handoffs/${CLAUDE_SESSION_ID}.md`, under 10,000 characters, with:
   - the spec or plan path, the branch and the last commit;
   - the work done so far and the current step;
   - the next skill with its arguments;
   - decisions already settled, which the fresh session must not ask about again;
   - decisions still open;
   - every subagent and background task still running: its ID, what it does or waits for, and where its output goes. Never call a running one lost. Tell the fresh session to run `ListAgents` as its first tool call, and to wait for a matching agent's notification instead of launching that work again; it launches only work whose agent is gone. Why: a `/clear` keeps the same session, so agents and shells started before it keep running and report to it, and relaunching pays for the same work twice and can return two reports that disagree. In a `claude --bg` job the hook starts a new job instead, so these keep reporting to the old one: say so in the note, point the fresh session at each one's output file, and tell it to relaunch that work only if the file shows it stopped without a result.
   Why that path: the hook looks for a note under this session's id and project, and sends once per note. If the session is isolated in a worktree it entered with EnterWorktree, the shared checkout refuses the write: call `ExitWorktree` with `action: "keep"` first, without asking, then write the note at that path. Tell the fresh session in the note to re-enter the worktree with `EnterWorktree(path: ...)`. Why: the user's instruction to hand off covers leaving the worktree, and stopping to ask breaks the handoff's flow (user, 2026-11-27). Done when the file exists.

6. **End the turn right after writing the note**, with one line saying a handoff is under way. Why: the hook acts when the turn ends; more work in this turn delays the clear. Done when the turn has ended.
