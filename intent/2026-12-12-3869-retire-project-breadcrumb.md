---
status: approved
approved_digest: 43e6cf397bf77d4f
issue: 3869
author: olafkfreund
---

# Intent: retire the shared ProjectBreadcrumb instead of fixing its focus

## Problem

Item 1 of #3869 asks for two keyboard fixes in `shared/factory-ui/ProjectBreadcrumb.tsx`: return focus to the trigger after Enter, and handle Escape on "All projects…". No portal renders that component any more. The shared shell (#3876) replaced it with `ProjectSwitcher.tsx`, and the spec says so (`spec/2026-11-23-3876-shared-shell.md:258`). AIFactory, PFactory and TFactory still vendor the file and its test, and the drift gate still requires those copies, but nothing imports it. CFactory imports only its `BreadcrumbProject` type from its own copy. Fixing focus in dead code would spend review effort on something no user can reach.

Items 2 (slug ownership in PFactory and TFactory is browser-local) and 3 (AIFactory parity check) are separate work. They stay open on #3869.

## Proposed outcome

- **O1.** The hub no longer ships `ProjectBreadcrumb.tsx`. The drift gate does not require it, and it still passes for portals pinned to an older hub commit that has the file.
- **O2.** AIFactory, PFactory and TFactory no longer vendor `ProjectBreadcrumb.tsx` or its test, and their drift gates pass.

## Affected users and systems

- Hub: `shared/factory-ui/`, `scripts/check_factory_ui_drift.py` and its tests.
- AIFactory, PFactory and TFactory frontends (vendored copies only).
- No runtime change: no portal renders the component.

## Constraints

- A portal pinned to an older hub commit must not fail its drift gate when the hub drops the file.
- CFactory keeps its own file for now. It is not vendored or drift-checked, and it exports a type that `useDashboard.ts` uses.

## Open questions

None.
