# ADR-0020: Stop loading minimal-code-discipline

**Status:** Accepted 2026-11-30, issue #111. Amends ADR-0011 (decision 4, the bullet that loads `tdd` and `minimal-code-discipline`). Amended 2026-12-10 by ADR-0021: readable, well-engineered code is no longer left to the session's judgement; a design review against a reference file runs before each commit that changes code.

## Context

Since ADR-0011, the global rules have told a session to load OMC's `minimal-code-discipline` and `tdd` before it writes code. `minimal-code-discipline` asks for the shortest correct diff.

The owner found that the code written under it is hard to read. To compare, the code of [cloud-pi/spc-ui-tools#354](https://github.com/cloud-pi/spc-ui-tools/pull/354) was rewritten without the skill in commit [3eace7c](https://github.com/cloud-pi/spc-ui-tools/pull/354/commits/3eace7c). All tests still passed, and `pickLines`, the function that picks the cause from a CI log, returned the same lines on the six stored logs. The rewrite splits `run()` and `pickLines()` into small named functions and names the constants. It is about 230 lines longer, and the owner judged it much more readable.

## Decision

1. The rules no longer load or name `minimal-code-discipline`. `tdd` still loads before code is written.
2. `tests/test_repo.py` drops the skill from the OMC skills the rules may name, so a rule that names it again fails the tests.
3. The "Least own code wins" and edge-case rules under `### Dependencies and tests` stay. "Least own code wins" keeps own code small by reaching for dependencies, and asks nothing about how the code that remains is written.

## Consequences

- No rule asks for the shortest diff, and no rule asks for readable code either. That is left to the session's judgement.
- ADR-0011's status notes the amendment; its transcript counts are left as recorded.
