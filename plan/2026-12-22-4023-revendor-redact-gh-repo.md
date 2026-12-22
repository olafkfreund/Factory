---
status: draft
issue: 4023
tiers:
  1: "standard - byte copy of reviewed hub code into AIFactory, held by the two byte-exact drift gates and the repo tests"
  2: "standard - same copy into PFactory, same gates"
  3: "standard - same copy into TFactory, same gates"
  4: "standard - two factory-github files and one pin in CFactory, same gate"
reviewers:
  - codex  # plan review: the copy carries redaction and repository-targeting fixes
  - claude (diff)  # one fresh reviewer per portal pull request
files:
  - plan/2026-12-22-4023-revendor-redact-gh-repo.md
  - "AIFactory: apps/{backend,web-server}/factory_common/{secrets.py,.hub-sha}"
  - "AIFactory, PFactory, TFactory: apps/backend/runners/github/{gh_client.py,providers/*.py}"
  - "AIFactory, PFactory, TFactory, CFactory: .github/workflows/factory-github-drift.yml"
  - "PFactory, TFactory: apps/web-server/factory_common/{secrets.py,.hub-sha}"
  - "CFactory: apps/backend/runners/github/{gh_client.py,providers/github_provider.py}"
dependencies:
  - "AIFactory, PFactory, TFactory, CFactory: .github/workflows/factory-github-drift.yml"  # HUB_SHA pin
---

# Plan: re-vendor the redaction and repository-targeting fixes into the portals (#4023, #4024, #4027, #4029)

## Why

The four fixes are merged in the hub, but the portals run vendored copies that predate some of them. #4033 (a later redaction fix in the same file) travels with the same copy.

Checked on `origin/main` (hub) on 2026-12-22:

- `shared/factory-common/tests/test_secrets.py`: 65 passed. `redact()` masks `HTTPS://`, `Https://` and `GIT+SSH://` userinfo; a 17 KB unbroken token takes 0.0012 s.
- The `gh_client` and provider tests (`tests/test_gh_client_repo.py`, `test_github_provider_repo_flag.py`, the `test_provider_*`, Bitbucket, HTTP, Jira and assign files): 213 passed.
- `shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py` is byte-identical to the canonical file.

State of the copies, read from each repository's `origin/dev` (the default branch of all four):

| Repository | factory_common | factory-github |
|---|---|---|
| AIFactory | both copies old (`secrets.py`), pin `46b35a7f` | 7 files differ, `HUB_SHA` `479f2a5b` |
| PFactory | old (`secrets.py`), pin `b9936d51` | 7 files differ, `HUB_SHA` `479f2a5b` |
| TFactory | old (`secrets.py`), pin `b9936d51` | 7 files differ, `HUB_SHA` `479f2a5b` |
| CFactory | current, pin `a1a7707a` (CFactory#656) | `gh_client.py` and `providers/github_provider.py` differ, `HUB_SHA` `d29ed565` |

The old AIFactory, PFactory and TFactory copies leave uppercase-scheme userinfo unredacted (reproduced). CFactory's `origin/main` lags its `dev` and is not the target.

## Proposed outcome

- **O1.** Every portal copy of `factory_common` and factory-github matches the hub at `a1a7707a3ea397d5602a682bb7bbe7822e5ff583` or later, and both drift gates are green.
- **O2.** #4023, #4024, #4027, #4029 and #4033 can be closed with that as evidence.

## Design

Copy bytes from one hub commit, `a1a7707a3ea397d5602a682bb7bbe7822e5ff583` (CFactory's `factory_common` pin already; it contains all five fixes). One pull request per repository, base `dev`.

- No portal has a vendoring script (searched each `origin/dev` tree). The procedure is: extract `shared/<dir>` from the pinned hub commit, copy the `*.py` files, edit the pin in the same commit.
- Drift checks: `factory_common` is checked by a byte diff of every `*.py` against the `.hub-sha` commit (AIFactory `cq-factory-common-drift.yml`; the others `factory-common-drift.yml`). factory-github is checked by `factory-github-drift.yml`, which runs the hub's `check_factory_github_drift.py` against `HUB_SHA`.
- The factory-github copy for AIFactory, PFactory and TFactory also brings `reopen_issue` (#4008, #4025). No protocol implementer outside `providers/` was found in those three; CFactory already has its own.

Rejected: copying only the changed functions (both gates compare bytes). Rejected: pinning hub `HEAD` (no shared-code change is needed beyond `a1a7707a`).

Risk: a portal test that asserts the old `gh` argument list, or that fakes the provider protocol, fails after the copy. Fix the test, never the vendored file.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 copies match the hub and gates are green | the two drift checks and CI in each portal pull request | post-merge |
| O2 issues closable | `python3 scripts/check_pin_freshness.py` in Factory reports the factory-common rows current, and the factory-github drift check passes on each `origin/dev` | post-merge |

## Steps

Common to steps 1 to 4. In a fresh worktree off `origin/dev` under the session scratchpad:

```bash
SHA=a1a7707a3ea397d5602a682bb7bbe7822e5ff583
T=$(mktemp -d)   # empty directory for the hub tree
git -C <Factory clone> archive "$SHA" shared scripts | tar -x -C "$T"
# factory_common (not CFactory), for each vendored directory D:
cp "$T"/shared/factory-common/factory_common/*.py D/ && printf '%s\n' "$SHA" > D/.hub-sha
# factory-github:
(cd "$T"/shared/factory-github && find . -name '*.py' -exec cp --parents {} <repo>/apps/backend/runners/github/ \;)
# then set HUB_SHA in .github/workflows/factory-github-drift.yml to $SHA
```

Check, the same in every repository:

```bash
python3 -I "$T"/scripts/check_factory_github_drift.py --canonical "$T"/shared/factory-github --service apps/backend/runners/github
for f in "$T"/shared/factory-common/factory_common/*.py; do cmp "$f" D/"$(basename "$f")"; done
```

Traps for every step: never hand-edit or reformat a vendored file; `.hub-sha` and `HUB_SHA` must be a commit on hub `main`; run tests with a scratch `HOME`; if the pre-commit hook fails only on `test_mcp_remote_session_key` (stale venv), confirm that, commit with `--no-verify` and record it. Each PR says `Refs olafkfreund/Factory#4023, #4024, #4027, #4029, #4033`, not `Closes`.

1. AIFactory: `apps/backend/factory_common` and `apps/web-server/factory_common` (same SHA, same commit), plus `apps/backend/runners/github` and its `HUB_SHA` → verify by the check above and `pytest apps/backend/runners/github/test_gh_client.py apps/backend/runners/github/test_permissions.py tests/test_git_provider_base_url_guard.py tests/test_git_providers_assign.py tests/test_github_tenant_token_provider.py tests/test_provider_enable_auto_merge.py apps/web-server/tests/test_logsafe_vendored.py`.
   Deps: none
   Traps: the two `factory_common` copies must move together.
   Skills: none
2. PFactory: `apps/web-server/factory_common`, `apps/backend/runners/github` and its `HUB_SHA` → verify by the check above and `pytest tests/test_git_provider_base_url_guard.py tests/test_invariant_vendored_seams.py tests/test_service_emit_contract.py apps/web-server/tests/test_github_token_kwarg_365.py apps/web-server/tests/test_logsafe_vendored.py`.
   Deps: none
   Traps: none further.
   Skills: none
3. TFactory: `apps/web-server/factory_common`, `apps/backend/runners/github` and its `HUB_SHA` → verify by the check above and `pytest tests/test_git_provider_base_url_guard.py tests/test_ratchet_vendored_skip.py apps/web-server/tests/test_github_provider_token.py apps/web-server/tests/test_logsafe_vendored.py`.
   Deps: none
   Traps: none further.
   Skills: none
4. CFactory: `apps/backend/runners/github` and its `HUB_SHA` only; leave `factory_common` alone → verify by the factory-github check above and `pytest tests/test_git_providers.py tests/test_git_credentials.py tests/test_github_sync.py tests/test_status_writeback.py tests/test_capabilities.py`.
   Deps: none
   Traps: branch from `origin/dev`, not `main`.
   Skills: none

## Post-merge

1. After the four pull requests merge, run `python3 scripts/check_pin_freshness.py` in Factory and the factory-github check against each `origin/dev`.
2. Close #4023, #4024, #4027, #4029 (owner or manager); tick the #4033 post-merge item.
3. No deploy is part of this plan; the fixes reach running portals with their next release.

## Tests

The per-step commands above and each pull request's CI. Nothing in this plan was copied or run in a portal yet.

## Rollback

Revert the portal's pull request; the files and both pins return together.

## Deviations

None yet.

## Evidence

None yet.

## Review triage

