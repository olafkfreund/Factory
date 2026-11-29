---
status: approved
approved_digest: 99e25448ea0e0c52
issue: 3950
author: olafkfreund
---

# Intent: a PR stays inside its approved plan

## Problem

An approved plan names the files each step changes. Nothing compares
the PR's diff with that list, so two things go unnoticed unless a
reviewer happens to catch them: files changed that no plan step names,
and dependency changes (lockfiles, manifests, pinned actions) that the
plan never mentions. The second is a supply-chain change nobody
approved. AIFactory carries per-subtask file lists but uses them only
for scheduling (`AIFactory/apps/backend/trusted_plan.py:19,421`).

## Proposed outcome

The PR gate from #3949 also reports, for an implementation PR, every
changed file outside the plan's steps and every dependency change the
plan does not declare, each with how to fix it. It reports only for two
weeks, then blocks. AIFactory gets the same rule later, in its own issue,
once the false-positive rate is known.

## Affected users and systems

- `scripts/artifact_gate.py` and its workflow (#3949).
- The `artifact-workflow` plan template (nixos_config PR bundled with
  #3948 and #3952): step lines must name every file; optional
  `## Dependencies` section.
- AIFactory, later (Phase B issue).

## Constraints

- Runs inside the base-branch gate (#3949), so a PR cannot widen its
  own scope rules.
- Deviations recorded in `## Deviation…` sections stay legal (#3948).
- Stdlib only; pure function so AIFactory can port it.

## Open questions

None (owner approved the issue's recommendations, 2026-11-28).
