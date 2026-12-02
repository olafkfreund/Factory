---
status: draft
issue: 3890
author: olafkfreund
---

# Intent: PFactory and TFactory can onboard private repositories

## Problem

Onboarding a private GitHub repository works in AIFactory and fails in
PFactory and TFactory with `Clone failed: git clone failed (exit 128)` (found
by the E2E campaign, #3882, on 2026-11-24).

AIFactory wraps its clone in `github_app.org_github_token(org_id)`
(`apps/web-server/server/routes/projects.py:794–808`): it mints a short-lived
GitHub App installation token from `AIFACTORY_GITHUB_APP_{ID,INSTALLATION_ID,PRIVATE_KEY}`
(`factory-secrets`, mounted only into AIFactory). PFactory
(`routes/projects.py:667–680`) and TFactory clone only with an explicit
`gitCredentialId`, a stored PAT that the `factory project add` CLI and its
MCP twin cannot pass. So the same user, in the same org, can onboard a
private repo in one portal and not in the next two stages of the pipeline.

## Proposed outcome

`factory project add pfactory|tfactory <private repo>`, the MCP twin and the
portals' Add Project form all onboard a private repo that the org's GitHub
App installation can read, with no stored PAT. Public repos and the existing
`gitCredentialId` path keep working unchanged.

## Affected users and systems

- PFactory and TFactory `apps/web-server/server/routes/projects.py` and their
  clone service.
- AIFactory, if it brokers tokens (see the open question).
- factory-gitops, if more pods get the GitHub App secret.
- The owner's GitHub App installation(s).

## Constraints

- The GitHub App private key is the most powerful credential in the suite. It
  can mint write tokens for every repository the installation covers. Any
  design that widens where it lives needs the owner's decision.
- Clone tokens must be short-lived, must never be logged, persisted or
  written into `.git/config`, and must be scoped to the caller's org. This is
  the same rule AIFactory follows (`_pinned` org binding).
- No change to how AIFactory itself clones.

## Open questions

1. **Where may the GitHub App key live?** This is the owner's security
   decision. Options:
   - **(A) Copy the key to PFactory and TFactory.** Mount the same
     `factory-secrets` keys into both pods and vendor a slim token helper
     from the hub. This is the simplest code path, but three pods hold the
     key instead of one.
   - **(B) AIFactory brokers clone tokens (recommended).** It adds a
     service-authenticated internal endpoint that returns an installation
     token restricted to the one repository with `contents: read`. GitHub's
     installation-token API supports both restrictions, and the token expires
     within an hour. PFactory and TFactory call it before cloning. The key
     stays in one pod, and a leaked PF/TF token can read one repo for an
     hour, not write the whole installation. The cost is a runtime dependency
     on AIFactory for private clones.
   - **(C) Stopgap only.** Add `--git-credential-id` to `factory project add`
     and its MCP twin, so users pass a stored PAT. This is cheap, but the gap
     to AIFactory remains.
2. Should (C) ship anyway as a fallback for orgs without the GitHub App?
