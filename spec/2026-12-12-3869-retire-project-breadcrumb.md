---
status: approved
approved_digest: 549172ac93acbcdc
intent_digest: 43e6cf397bf77d4f
issue: 3869
intent: intent/2026-12-12-3869-retire-project-breadcrumb.md
---

# Spec: retire the shared ProjectBreadcrumb

## Design

1. **Hub file.** Delete `shared/factory-ui/ProjectBreadcrumb.tsx`. Drop its row in `shared/factory-ui/README.md`, and its name from the portal row of the vendoring table.
2. **Drift gate** (`scripts/check_factory_ui_drift.py`):
   - Remove `ProjectBreadcrumb.tsx` from `_LEGACY_COMPONENTS`, from `NOT_YET_PINNED` and from the CFactory exclusion in `_REQUIRED_MODULES`.
   - Add `RETIRED_MODULES = ("ProjectBreadcrumb.tsx",)`. `_missing_from_contract` ignores those names.
   - Why the tuple is needed: the gate floats at hub main, but it reads the canonical at each portal's pinned commit, and that canonical still has the file. Without the tuple, every portal would fail with "not listed in CANONICAL_MODULES" until it bumps its pin.
   - A comment says to remove an entry once every portal's pin postdates the deletion.
3. **Tests** (`tests/test_check_factory_ui_drift.py`):
   - Drop `ProjectBreadcrumb.tsx` from the CFactory extras, the layout loop exception and the `NOT_YET_PINNED` parametrization.
   - Add a test: a canonical that still contains `ProjectBreadcrumb.tsx` passes for a portal that does not vendor it.
   - Add a test: an unknown extra `.tsx` still fails.
4. **Portals** (post-merge, one PR each in AIFactory, PFactory and TFactory):
   - Delete `apps/frontend-web/src/components/ProjectBreadcrumb.tsx` and its test.
   - Remove its entries from `eslint.config.js` and `SHELL_INVENTORY.md`.
   - Bump `HUB_PIN_SHA` in `.github/workflows/factory-ui-drift.yml` to the hub merge commit.

## Alternatives rejected

- **Fix the focus as the issue asks.** No user can reach the component, so the fix would be untestable in a real portal.
- **Delete the hub file without `RETIRED_MODULES`.** Every portal's drift gate would go red until its pin bump lands.
- **Also delete CFactory's copy.** It is CFactory's own file, not vendored. Its type is used by `useDashboard.ts`, so deleting it needs a move inside CFactory. Left for a CFactory cleanup.

## Risks

- A portal that does import the component would break at build time. The grep of `origin/dev` in all four portals finds no importer outside the file and its test, apart from CFactory's type import.

## Verification

- O1: `pytest tests/test_check_factory_ui_drift.py` passes, including the two new tests, and `python3 scripts/check_factory_ui_drift.py` passes for every portal at its current pin.
- O2: each portal PR's `factory-ui-drift` job and frontend build pass. After the last one, `git grep ProjectBreadcrumb origin/dev -- apps/frontend-web/src` returns nothing in AIFactory, PFactory or TFactory.
