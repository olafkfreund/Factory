---
status: approved
approved_digest: 55a0451269a47cb9
intent_digest: 35593cce7c1199bb
issue: 3949
intent: intent/2026-11-29-3949-artifact-pr-gate.md
---

# Spec: base-branch artifact gate on PRs

Revised after the Codex plan review (2026-11-29): the first version used
`pull_request`, which runs the PR's own copy of the workflow, so a PR
could replace the job with one that prints "ok" under the same required
check name.

## Design

**Workflow** `.github/workflows/artifact-gate.yml`, job name
`artifact gate (base-branch rules)`, trigger **`pull_request_target`**
to `main` (opened, synchronize, reopened, edited, labeled, unlabeled).
GitHub runs `pull_request_target` from the base branch's copy of the
workflow, so a PR cannot change the job that reports this check.
`permissions: contents: read, pull-requests: read`; no secrets are
referenced; `timeout-minutes: 10`.

The safe-`pull_request_target` rules, all mandatory:

- The PR head is checked out into `head/` only as **data**
  (`persist-credentials: false`, `fetch-depth: 0`). Nothing from `head/`
  is executed, imported, sourced or installed. Only `git` reads it
  (`git diff`, `git show`), and only base code calls git.
- The scripts run from a checkout of the base commit in `base/`.
- PR-controlled strings (body, head ref, labels) reach the script only
  through `env:`.

**Bootstrap**: on the PR that adds the workflow, `pull_request_target`
uses the base copy, which does not exist yet, so the check does not run
at all on that PR. That is expected and stated in the PR.

**Script** `scripts/artifact_gate.py` (stdlib). It loads
`check_artifact_approvals` from its **own resolved directory** by an
explicit `sys.path` insert of `Path(__file__).resolve().parent` (with
`-I`, Python adds no script directory to `sys.path`).

- **Changes**: `git -C head diff --name-status -M -z base...head`; both
  sides of a rename are classified.
- **Artifact paths**: a path is an artifact only if it matches
  `^(intent|spec|plan)/\d{4}-\d{2}-\d{2}-\d+-[a-z0-9-]+\.md$` and is a
  regular file in head (or a deletion). Anything else under those
  folders counts as an implementation file.
- **Deleting an approved artifact** is a finding in every class.
- **Classes**, in order:
  1. *dependency bot*: PR author is `dependabot[bot]` **and** every
     changed path is a dependency file (manifests, lockfiles,
     `.github/workflows/`, `.github/actions/`, `.github/dependabot.yml`)
     → pass. A later push that touches anything else loses it.
  2. *mechanical exemption*: the only change is `flake.lock` modified as
     a regular file, or exactly one modified file with one added and one
     removed line, outside `scripts/`, `shared/`, `apis/`,
     `.github/workflows/` and not an artifact → pass, summary names the
     rule. Covers the managed exemptions "flake lock bump" and "one-line
     config"; a typo fix is usually one line too.
  3. *artifact-only*: every changed path is an artifact → the approval
     check runs on every touched slug; drafts are fine, a broken
     approved file fails.
  4. *implementation*: anything else.
- **No label exemption** (removed after the Codex diff review): a
  committer timestamp cannot prove a label came after the last push.
- **Implementation slug**: if the head ref matches
  `^[a-z]+/(\d+)-[a-z0-9-]+$`, its issue number `n` selects the plan:
  the body's plan links (if any) must all name a `plan/*-<n>-*.md` slug,
  and exactly one plan for `n` must exist in head. If the ref does not
  match, the body must link exactly one plan. Two different plan links,
  a link for another issue, or no plan → fail with the fix text.
- **Implementation check**: the slug's plan is `status: approved` and
  the base copy of the checker reports no findings for it; every other
  touched slug is checked too (drafts allowed).
- **Summary** to `$GITHUB_STEP_SUMMARY`; exit 0 / 1 / 2.

**What green certifies**: an approved, intact plan exists for this
branch's issue, or the PR is artifact-only, a dependency-bot bump or a
one-line non-code change. Whether the diff fits the plan is #3950.
**Fork PRs** get a red check (the pinned checkout refuses their code
under `pull_request_target`) until a deliberate decision.

**Required check**: not required on day one. After a week of correct
verdicts, a follow-up PR adds it to the Factory CHECKS row in
`scripts/apply_branch_protection.sh` and the owner-approved script run
applies it.

**Docs**: guard row G18 in `docs/pipeline-and-guards.md`, including what
it cannot prove (approval authorship, #3948/#611).

## Alternatives rejected

- `pull_request` (first version): the PR controls the YAML that reports
  the required check.
- Repository-ruleset "required workflows": needs an organisation;
  Factory is a user repo.
- CODEOWNERS on the workflow: Factory requires no reviews (`REVIEWS=0`
  in the Factory row of `apply_branch_protection.sh`).
- Label presence alone as exemption: survives later pushes.
- Requiring it immediately: false reds teach people to ignore it
  (Factory#538).

## Risks

- `pull_request_target` is the dangerous trigger when misused. The
  three rules above are what make it safe; the plan's tests and the diff
  review check each.
- Mechanical exemptions let a one-line code change in an unlisted folder
  through without a plan; acceptable, matches the managed rule.
- The bootstrap PR gets no check; the next PR is the first real run.

## Verification

- `pytest tests/test_artifact_gate.py`, including an end-to-end test of
  the exact entry point (`python3 -I base/scripts/artifact_gate.py` in a
  subprocess) with different base and head copies of the checker,
  proving the base copy is used.
- Cases: body slug; branch slug; body link for another issue → fail;
  two plan links → fail; mixed code + artifact PR with a broken second
  slug → fail; code plus a deviation-only plan edit → pass; edit outside
  the deviation section → fail; non-artifact file under `plan/` →
  implementation; cross-folder rename; deleting an approved chain →
  fail; dependabot author → pass; `flake.lock`-only → pass; one-line
  change in `docs/` → pass, in `scripts/` → needs plan; dependabot PR that
  also changes `scripts/` → needs plan; `flake.lock` deleted or retyped →
  needs plan; malicious body never executed.
- `actionlint` clean; `grep` proves no step runs anything from `head/`.
