---
status: draft
issue: 4011
author: olafkfreund
---

# Intent: stage pull requests for offline review, and merge only what was reviewed

## Problem

A manager session reviews and merges pull requests across the five Factory
repositories. It does this with a private shell script, `merge-on-green.sh`,
kept in a session scratchpad, and by staging pull requests for reviewers by
hand. On 2026-12-07/08 Codex, agy and Fable independently reviewed how that
went (about 25 pull requests). They found:

- **What merges is not what was reviewed.** The script runs
  `gh pr update-branch` after the review, every time. It reads the merge state
  and never uses it. Then it merges whatever head it finds, so a base merge
  nobody reviewed can ride along.
- **No check for a READY review.** The script merges on green checks alone.
  The rule "merge only on green and a READY diff review" lives only in the
  manager's memory.
- **Merges into one repository race.** All five repositories require branches
  to be up to date before merging. CFactory #600 merged one second before #620
  tried; #620 failed with "Base branch was modified" and lost a CI cycle.
- **Stale branches reach review.** 2 of the 8 findings in the 12-08 diff
  reviews came only from a base that had moved (CFactory #620 evidence hash,
  #600 duplicate project client). Late base merges also caused a bookkeeping
  review round (AIFactory #2308) and a red CI run (PFactory #1167).
- **Reviewers cannot reach GitHub.** agent-mcp runs Codex review and ask runs
  read-only, with no network (`agent-mcp/src/policy.ts:276`). Each review
  needed the manager to fetch the pull request, base and description by hand,
  with different steps each time.
- **The script disappears.** The scratchpad is cleared on reboot, so nothing
  of this survives a session, and other managers (Codex, agy) never had it.

Most review findings in that period were real logic gaps (36 of 41). This
work does not try to reduce those; it removes the avoidable rest and the
merge risk.

## Proposed outcome

A tool committed in Factory that any manager session can run:

- **Stage:** bring a pull request up to date with its base only when it is
  behind (stop on a conflict). Then fetch its head and base, and write its
  description, checks and comments to one local folder. Finally record the
  head SHA under review. An offline reviewer works from that folder alone.
- **Merge:**
  - merge only when checks are green and a READY verdict is recorded for the
    exact head SHA about to be merged;
  - refuse if the head moved since the review;
  - take one merge per repository at a time;
  - refuse with a clear reason, never merge on a guess.

The second-opinion skill points to it, so reviews and merges follow the same
steps whoever runs them.

## Affected users and systems

- The owner and manager sessions (Claude Code, Codex, agy) that review and
  merge pull requests in Factory, AIFactory, PFactory, TFactory and CFactory.
- Reviewer runs through agent-mcp (they read the staged folder).
- `~/.claude/skills/second-opinion/SKILL.md` (points to the tool).
- No product code, no CI workflow and no branch protection change.

## Constraints

- **No network for reviewers.** agent-mcp sandbox settings stay unchanged:
  the local `gh` token can write and administer repositories.
- **The gates stay:** artifact gates, green checks plus a READY review, the
  two-round review cap, and owner decisions. The tool enforces them; it does
  not relax any.
- **Where it runs:** on the owner's machine with the owner's `gh` login. It
  never stores or prints tokens.
- **Merge method:** same as today (squash, `--match-head-commit`), unless the
  spec finds a repository that needs another.
- **Safe to stop:** a stopped or crashed run leaves nothing merged by
  accident, and a lock does not block a repository forever.

## Open questions

1. **Where the READY verdict is recorded so the tool can check it.** Options:
   - a PR comment in a fixed format;
   - a local file in the staged folder;
   - a GitHub review or status.

   A PR comment is visible to the owner and survives sessions; the spec will
   propose one.
2. **When an update is allowed after review.** Should a branch that falls
   behind after a READY review be updated and merged without a new review when
   the update is a clean base merge, or should it always go back to review?
   Today's script updates without asking.
