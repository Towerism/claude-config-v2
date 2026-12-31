# ADR-0023: Review levels and a small cold reader for text people read

**Status:** Accepted 2026-12-31, issue #147. Amends ADR-0018 (decision 5).

## Context

`human-prose-writer` sent every text to a general reviewer agent that loaded the whole session setup, and repeated the read until one found nothing new. A reader asked for possible problems nearly always returns some, so that end was rarely reached. A commit message got the same review as a status report.

## Decision

1. The kind of text sets its review level: light has no cold read, standard has one plus a second read of the changed passages if a fix changed a claim, and full has two. The skill's step 4 holds the table. The user can name another level, and a later request that adds or changes a claim starts the count again.
2. No level has a third read. After the last one, the writer checks each changed claim against its source.
3. The `human-prose-reader` agent does the reads on Sonnet, with the whole skill preloaded, no CLAUDE.md, and only Read and Bash, so that it can check claims against files, git and `gh`. If it is missing or has no skill, a general reviewer agent does the read with the rules in its brief.
4. The tracker line that other agents get at start skips every agent this repo ships.

This amends ADR-0018, decision 5, which ran the skill's whole loop on every text. ADR-0016 stands: its decision against a second checker is about the edit pass.

## Drivers

What a mistake in each kind of text costs its readers; the cost of the loop; catching misleading statements about as well as before; one copy of the writing rules.

## Alternatives considered

- The same reviewer with fewer reads. Most of a read's starting context would still be session setup.
- The small reader on Opus. It caught the same share of known misleading statements as it did on Sonnet, for 1.8 times the cost.
- Rules in a second skill, a copy in the agent file, or the steps in a reference file. Each makes the reader start about 3,000 tokens smaller, and each adds a second place to load or keep in step.
- Repeating until a read finds nothing. Third and later reads mostly return points that don't mislead a reader.

## Why chosen

In 108 blind-scored reads of 12 past texts, the small reader on Sonnet caught 89% of known misleading statements per read against 83% for the reviewer it replaces, at $0.28 against $0.72 a read. Second reads still find errors that fixes introduced, so the levels where mistakes cost more keep one.

## Consequences

- A commit message or chat message is checked only by its writer and the edit pass.
- An error added while fixing the last read's findings can ship.
- The reader starts with the skill's steps in its context, which it doesn't use, and grows with every rule added to the skill.
- The small reader on Sonnet reports about 30% fewer wording and style points than the reviewer it replaces.
- The comparison covered tickets, PR texts, replies and doc sections, and first reads only.
- Backing out: revert the change and deploy; the deploy removes the agent file.

**Follow-ups.** None.
