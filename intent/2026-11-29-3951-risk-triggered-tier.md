---
status: approved
approved_digest: b8c8a76950babd85
issue: 3951
author: olafkfreund
---

# Intent: risky Factory tasks cannot be filed as low

## Problem

The fleet tier (`factory:low|medium|hard`) comes from the "Difficulty"
the filer picks on the Factory task form
(`.github/workflows/factory-task-label.yml`). Only a `migration` change
mode overrides it. A task that touches authentication, secrets,
payments, personal data, a database schema or production can be filed
as `low`, and then runs on a cheap model with no planning, no human gate
and auto-merge when green (`docs/creating-issues-and-workitems.md`).

## Proposed outcome

A Factory task whose title, context or acceptance criteria name a risky
area is labelled `factory:hard`, whatever Difficulty was picked, and the
issue gets one comment saying which words triggered it. A maintainer can
clear a false positive with a label the filer cannot set. Risk can only
raise the tier, never lower it.

## Affected users and systems

- `.github/workflows/factory-task-label.yml` and the Factory task form.
- AIFactory intake, which reads only the labels and takes the highest
  tier (`AIFactory/apps/backend/pfactory/tiers.py:112`): no change there.
- People filing Factory tasks: some get `hard` where they picked `low`.

## Constraints

- No issue text may reach a shell (issue bodies are untrusted,
  `docs/security/untrusted-content-threat-model.md`).
- The trigger list must come from the default branch, never from an
  issue or PR.
- Actions stay SHA-pinned; workflow permissions stay `issues: write`,
  `contents: read`.

## Open questions

None (owner approved the issue's recommendations, 2026-11-28).
