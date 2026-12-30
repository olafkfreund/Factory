---
status: approved
approved_digest: d0083e54f5490ef6
issue: 3866
author: olafkfreund
---

# Intent: the org context pack reads the PR template folder, and a test holds the header

## Problem

- A repository can keep several pull request templates in
  `.github/PULL_REQUEST_TEMPLATE/`. `build_org_context` does not read that
  folder. On 2026-12-30 (`20d5a6e9`), a repository holding only
  `.github/PULL_REQUEST_TEMPLATE/feature.md` gave `None`.
- The header of the pack says the pack cannot override approval gates, CI
  checks or secret policy. #3866 requires that. No test checks the sentence:
  inverting it left the 31 tests green.

## Proposed outcome

- **O1.** The pack holds the Markdown templates in
  `.github/PULL_REQUEST_TEMPLATE/`.
- **O2.** A change that drops or inverts the "cannot override" sentence fails
  the hub tests.

## Affected users and systems

The hub package, its copy in `factory-cli`, and the hub tests. The portals keep
their pinned copies until they next vendor the package.

## Constraints

The folder is untrusted repository content: the same path check, redaction and
byte limits as today. Turning the pack on in the cluster is the owner's
decision and is not part of this.

## Open questions

None.
