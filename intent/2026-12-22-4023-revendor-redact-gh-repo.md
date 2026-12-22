---
status: approved
approved_digest: 4a048336dcd1e2be
issue: 4023
author: olafkfreund
---

# Intent: re-vendor the redaction and repository-targeting fixes into the portals

Covers #4023, #4024, #4027, #4029, and the re-vendor item of #4033.

## Problem

The fixes are merged in the hub, but portals still run older vendored copies of `factory_common` and factory-github. Secret redaction in the old copies is weaker than the hub's, and some GitHub calls take their repository from the working directory.

Checked on 2026-12-22. Hub `origin/main`: `test_secrets.py` 65 passed; uppercase and mixed-case URL schemes are redacted; a 17 KB unbroken token takes 0.0012 s; the `gh_client` and provider tests, 213 passed. The `factory-cli` vendored `secrets.py` is byte-identical to the canonical file.

Portal copies, read from each `origin/dev` (the default branch of all four):

| Repository | factory_common | factory-github |
|---|---|---|
| AIFactory | both copies old (`secrets.py`), pin `46b35a7f` | 7 files differ, `HUB_SHA` `479f2a5b` |
| PFactory | old (`secrets.py`), pin `b9936d51` | 7 files differ, `HUB_SHA` `479f2a5b` |
| TFactory | old (`secrets.py`), pin `b9936d51` | 7 files differ, `HUB_SHA` `479f2a5b` |
| CFactory | current, pin `a1a7707a` (CFactory#656) | `gh_client.py`, `providers/github_provider.py` differ, `HUB_SHA` `d29ed565` |

The old AIFactory, PFactory and TFactory copies were reproduced leaving an uppercase-scheme URL credential unredacted. CFactory `origin/main` lags its `dev` and is not the target. No open portal pull request touches these files.

## Proposed outcome

- **O1.** Every portal copy of `factory_common` and factory-github matches the hub at `a1a7707a3ea397d5602a682bb7bbe7822e5ff583` or later.
- **O2.** Both drift gates and the repository tests pass on each portal's `dev`.
- **O3.** #4023, #4024, #4027 and #4029 can be closed with that evidence, and a comment on #4033 records that its re-vendor is done.

## Affected users and systems

AIFactory, PFactory, TFactory, CFactory and everyone whose logs, prompts and issue calls pass through them.

## Constraints

- One pull request per repository, base `dev`; byte copies only, never a hand edit of a vendored file.
- AIFactory's two `factory_common` copies move together.
- The work is heavy (secret redaction and the target of authenticated calls), so spec and plan follow, each approved.
- No deploy. Running portals get the fixes with their next release.

For the spec and plan, found while drafting and in a Codex review:

- No portal has a vendoring script. The copy is: extract `shared/` from the pinned hub commit, copy the `*.py` files, move `.hub-sha` or `HUB_SHA` in the same commit.
- Drift checks: AIFactory `cq-factory-common-drift.yml`, the others `factory-common-drift.yml`; all four `factory-github-drift.yml`. Run the hub checker with plain `python3`: with `-I` it cannot import `gate_evidence`.
- A local byte check in a loop must stop on the first mismatch (`cmp ... || exit 1`).
- The factory-github copy for AIFactory, PFactory and TFactory also brings `reopen_issue` (#4008). Caller and test-fake compatibility is unproven until each portal suite runs.
- Portal pull requests must write `olafkfreund/Factory#<n>` for every hub issue; a bare number points at the portal.
- #4033 is closed (2026-12-19) and has no checklist. The `ENCRYPTED PRIVATE KEY` header it left open is tracked in #4039.

## Open questions

None.
