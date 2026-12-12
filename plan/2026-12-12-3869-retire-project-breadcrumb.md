---
status: approved
approved_digest: 866395cbf2d8755e
spec_digest: 549172ac93acbcdc
issue: 3869
spec: spec/2026-12-12-3869-retire-project-breadcrumb.md
tiers:
  1: "standard — small change to the drift gate's completeness rule, with new regression tests"
reviewers:
  - codex (plan) # default plan reviewer; the step is standard
  - agy (diff) # the manager (Claude) implements, so another provider reviews the diff
files:
  - plan/2026-12-12-3869-retire-project-breadcrumb.md
  - shared/factory-ui/ProjectBreadcrumb.tsx # deleted
  - shared/factory-ui/README.md
  - scripts/check_factory_ui_drift.py
  - tests/test_check_factory_ui_drift.py
dependencies: []
---

# Plan: retire the shared ProjectBreadcrumb

Factory, branch `chore/3869-retire-project-breadcrumb`, base `main`. The manager does step 1. Items 2 and 3 of #3869 stay open on the issue. The PR says `Refs #3869`.

## Decisions carried from the spec

- Delete `shared/factory-ui/ProjectBreadcrumb.tsx`. Drop its README row (line 26), and its name from the portal vendoring row (line 67).
- In `scripts/check_factory_ui_drift.py`:
  - Remove `"ProjectBreadcrumb.tsx"` from `_LEGACY_COMPONENTS` (line 55), from `NOT_YET_PINNED` (line 71) and from the CFactory exclusion in `_REQUIRED_MODULES` (line 90). CFactory still excludes `tailwind-theme.css`.
  - Add `RETIRED_MODULES: tuple[str, ...] = ("ProjectBreadcrumb.tsx",)`, with a comment: the gate reads the canonical at each portal's pinned commit, which may still hold a retired file. Remove an entry once every portal's `HUB_PIN_SHA` postdates the deletion.
  - `_missing_from_contract` skips names in `RETIRED_MODULES`.
- CFactory keeps its own `ProjectBreadcrumb.tsx`, which is not vendored.
- Portals delete their copies after the merge (Post-merge 1).

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 The hub no longer ships the file; the gate does not require it and passes for portals pinned to an older hub commit | step 1 tests (old-pin canonical with the file passes; unknown extra still fails) and the gate run against each portal clone | pre-merge |
| O2 AIFactory, PFactory and TFactory no longer vendor the file or its test; their drift gates pass | each portal PR's factory-ui-drift job and build; `git grep ProjectBreadcrumb origin/dev -- apps/frontend-web/src` empty | post-merge |

## Steps

1. Hub change: the file deletion, README, gate and tests from the decisions above.
   - In `tests/test_check_factory_ui_drift.py`, drop `"ProjectBreadcrumb.tsx"` from the CFactory extras (line 96), from the layout loop exception (line 110) and from the parametrize list (line 173).
   - Add `test_retired_module_in_pinned_canonical_is_tolerated`: a canonical that still holds `ProjectBreadcrumb.tsx` gives `check_service("aifactory", ...) == []` for a portal without a copy.
   - Add `test_hub_tree_no_longer_ships_retired_modules`: no name in `RETIRED_MODULES` exists in the real `shared/factory-ui/` (review F3). The old-pin fixture, where presence must pass, stays separate. Unknown extras are already covered at lines 152-169.
   → verify by:
   ```bash
   python3 -m pytest -q tests/test_check_factory_ui_drift.py
   python3 scripts/check_factory_ui_drift.py --self-test
   ```
   All green. Then the real-portal check (review F2):
   - For each of AIFactory, PFactory and TFactory at `origin/dev`, CFactory at `origin/dev` and RFactory at `origin/main`, take a clean snapshot (`git archive <rev> | tar -x -C <tmp>`).
   - Read `HUB_PIN_SHA` from that snapshot's `.github/workflows/factory-ui-drift.yml`.
   - Extract the hub's `shared/factory-ui` at that pin (`git archive <pin> shared/factory-ui`).
   - Run `python3 scripts/check_factory_ui_drift.py --service <s> --root <snapshot> --canonical <extracted dir>` with this branch's script.
   All five exit 0.
   Deps: none
   Traps:
   - Red first: write the retired-module test before the `RETIRED_MODULES` change and record its failure.
   - Do not touch `CommandPalette.tsx` or `PortalSwitcher.tsx`.

## Post-merge

1. One PR each in AIFactory, PFactory and TFactory, on `dev`:
   - delete `apps/frontend-web/src/components/ProjectBreadcrumb.tsx` and `apps/frontend-web/src/components/__tests__/ProjectBreadcrumb.test.tsx`;
   - remove their entries in `apps/frontend-web/eslint.config.js` and `apps/frontend-web/SHELL_INVENTORY.md`;
   - in `.github/workflows/factory-ui-drift.yml`, set `HUB_PIN_SHA` to the hub merge commit and remove the `ProjectBreadcrumb.tsx` references from the header comment and `pull_request.paths` (review F4; on `origin/dev`, lines 9 and 26 in AIFactory, 9 and 25 in PFactory and TFactory).
   Tick O2 on #3869 when all three are merged.
2. A follow-up removes `RETIRED_MODULES` only when the `HUB_PIN_SHA` on every workflow branch of all five portals postdates the deletion. The workflow branches are `dev` and `main` for AIFactory, PFactory, TFactory and CFactory, and `main` for RFactory. CFactory and RFactory run the same checker from hub `main` and pin `1e08814` today (review F1). CFactory does not need to delete its own component; it only needs a pin bump.

## Tests

```bash
python3 -m pytest -q tests/test_check_factory_ui_drift.py
python3 scripts/check_factory_ui_drift.py --self-test
```

## Rollback

Revert the merge commit. Portals pinned before it are unaffected.

## Deviations

None yet.

### Evidence

- 1: 00dc2c3
- 1: `python3 -m pytest -q tests/test_check_factory_ui_drift.py` → 31 passed
- 1: `python3 scripts/check_factory_ui_drift.py --self-test` → self-test OK
- 1 red: `python3 -m pytest -q tests/test_check_factory_ui_drift.py` → 6 failed, 25 passed (the four adoption cases, test_retired_module_in_pinned_canonical_is_tolerated, test_hub_tree_no_longer_ships_retired_modules)
- O1: `python3 scripts/check_factory_ui_drift.py --service <s> --root <clean snapshot> --canonical <hub shared/factory-ui at the snapshot's HUB_PIN_SHA>` → exit 0 for aifactory, pfactory, tfactory, cfactory (origin/dev) and rfactory (origin/main), all pinned to 1e08814

### Review triage

- codex-plan r1: 4 findings
- codex-plan r1 F1 [blocker] removing RETIRED_MODULES after three portal PRs breaks CFactory and RFactory, which also pin a commit with the file => fixed (Post-merge 2 waits for every pin on every workflow branch)
- codex-plan r1 F2 verify portal revisions from clean snapshots, not clone working trees => fixed (step 1 real-portal check)
- codex-plan r1 F3 no check that the hub tree no longer ships the file => fixed (step 1 test_hub_tree_no_longer_ships_retired_modules)
- codex-plan r1 F4 portal workflows keep stale ProjectBreadcrumb references => fixed (Post-merge 1)
- agy-diff r1: 1 findings
- agy-diff r1 F1 the README intro still names the project breadcrumb => fixed (adc5afd)
