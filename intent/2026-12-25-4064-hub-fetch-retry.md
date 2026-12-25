---
status: approved
approved_digest: b21cacebe6f697cb
issue: 4064
author: olafkfreund
---

# Intent: a gate survives one 503 while fetching a file from the hub

## Problem

The service gates fetch the hub's checkers and canonical files with a bare
`curl -fsSL`. One 503 from the file host fails the whole check. The issue says
this stopped three TFactory pull requests within an hour on 2026-12-25.

Checked on 2026-12-25 against each service's `origin/dev`: none of the hub
fetches in AIFactory, TFactory, PFactory or CFactory passes `--retry`. The
documented re-vendor command in `standards/README.md` has none either. The
README says a gate that cannot reach the hub must fail, and says nothing about
retrying, so each new gate copies the bare call.

`scripts/check_schema_drift.py` in TFactory and PFactory fetches hub files with
one `urlopen`, and also fails on one 503.

The hub has no workflow that fetches its own files this way. The workflow text
lives in the service repositories.

## Proposed outcome

- **O1.** The hub's documented fetch commands survive a 429 or 5xx that passes
  within a few tries.
- **O2.** A 404 still fails at once, on the first request.
- **O3.** Every hub-file fetch in the gates of the four service repositories and
  of factory-gitops, by `curl` or by `check_schema_drift.py`, retries the same
  way.

## Affected users and systems

The hub's `standards/README.md`. CI workflows of AIFactory, TFactory, PFactory,
CFactory and factory-gitops. factory-gitops is not a service, but two of its
gates fetch hub files the same bare way.

## Constraints

- A gate still fails closed: no skip, no `continue-on-error`.
- A 404 and a changed file must not be retried or accepted.
- curl's own options for `curl`. No new script, action or dependency.

## Open questions

None. Decided by the manager on the owner's pre-approval of 2026-12-23.

- The hub change is the documented rule and command plus a test. The service
  workflows and scripts change in their own repositories, one pull request each.
- O3 is closed after the merge, so the hub pull request says `Refs #4064`.
