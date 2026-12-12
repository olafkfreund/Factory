---
status: draft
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
   - Add `test_unknown_extra_canonical_file_still_fails`: an extra `Other.tsx` is reported.
   → verify by:
   ```bash
   python3 -m pytest -q tests/test_check_factory_ui_drift.py
   python3 scripts/check_factory_ui_drift.py --self-test
   for s in aifactory pfactory tfactory cfactory; do python3 scripts/check_factory_ui_drift.py --service $s --root /mnt/code/Source-home/GitHub/<repo> --canonical <hub tree at that portal's HUB_PIN_SHA>; done
   ```
   All green.
   Deps: none
   Traps:
   - Red first: write the retired-module test before the `RETIRED_MODULES` change and record its failure.
   - Do not touch `CommandPalette.tsx` or `PortalSwitcher.tsx`.

## Post-merge

1. One PR each in AIFactory, PFactory and TFactory, on `dev`:
   - delete `apps/frontend-web/src/components/ProjectBreadcrumb.tsx` and `apps/frontend-web/src/components/__tests__/ProjectBreadcrumb.test.tsx`;
   - remove their entries in `apps/frontend-web/eslint.config.js` and `apps/frontend-web/SHELL_INVENTORY.md`;
   - set `HUB_PIN_SHA` in `.github/workflows/factory-ui-drift.yml` to the hub merge commit.
   Tick O2 on #3869 when all three are merged.
2. A follow-up removes `RETIRED_MODULES` once all three pins postdate the deletion.

## Tests

```bash
python3 -m pytest -q tests/test_check_factory_ui_drift.py
python3 scripts/check_factory_ui_drift.py --self-test
```

## Rollback

Revert the merge commit. Portals pinned before it are unaffected.

## Deviations

None yet.

## Evidence

## Review triage
