---
status: approved
issue: 3949
intent: intent/2026-11-29-3949-artifact-pr-gate.md
---

# Spec: base-branch artifact gate on PRs

## Design

**Workflow** `.github/workflows/artifact-gate.yml`, job name
`artifact gate (base-branch rules)`, trigger `pull_request` to `main`
(opened, synchronize, reopened, edited, labeled, unlabeled — body and
label changes re-run it), `permissions: contents: read,
pull-requests: read`, `timeout-minutes: 10`.

Steps:

1. Checkout the **base** commit (`github.event.pull_request.base.sha`)
   into `base/`, `persist-credentials: false`.
2. Checkout the **head** commit into `head/` with `fetch-depth: 0`,
   `persist-credentials: false`.
3. If `base/scripts/artifact_gate.py` does not exist → summary "gate not
   on the base branch yet — skipped", exit 0. Never fall back to the
   head copy.
4. `python3 -I base/scripts/artifact_gate.py --head head --base-sha …
   --head-sha …` with PR number, labels, body and branch passed through
   `env:` (labels as the JSON array from the event).

**Script** `scripts/artifact_gate.py` (stdlib), imports
`check_artifact_approvals` from its own directory (the base copy):

- **Changed files**: `git -C head diff --name-only <base-sha>...<head-sha>`.
- **Classify**:
  - *artifact-only*: every changed file is under `intent/`, `spec/`,
    `plan/` → run the approval checker on the touched slugs only (a
    draft is fine; a broken approved file is not). Pass/fail on that.
  - *exempt*: label `artifact:exempt` present → pass, summary names the
    label. Labels can only be set by users with triage rights.
  - *implementation*: anything else → needs a slug.
- **Slug**: first match of `plan/(\d{4}-\d{2}-\d{2}-\d+-[a-z0-9-]+)\.md`
  in the PR body; else the issue number from the branch
  (`^[a-z]+/(\d+)-[a-z0-9-]+$`) matched to exactly one
  `plan/*-<n>-*.md` in the head tree (more than one → fail, ask for the
  body link). No slug → fail: "link the approved plan in the PR body".
- **Implementation check**: the head tree's `plan/<slug>.md` exists, is
  `status: approved`, and `check(root=head, slug=slug)` (base copy of
  the checker) returns no findings.
- **Summary**: written to `$GITHUB_STEP_SUMMARY`: class, slug, plan
  status, findings. Exit codes 0 / 1 / 2 as the other gates.

**Label** `artifact:exempt` in `.github/labels.yml`.

**Required check**: not required on day one. After the gate has run on
real PRs for a week without a wrong verdict, add its name to the Factory
row of `scripts/apply_branch_protection.sh` (CHECKS) in a follow-up PR
and run the script (owner-approved live settings change, as the plan
names it). `branch-protection-drift.yml` then watches it.

**Docs**: guard row G18 in `docs/pipeline-and-guards.md`.

## Alternatives rejected

- `pull_request_target`: would give a write token and secrets to a job
  that reads untrusted PR content; nothing here needs either.
- Falling back to the head checker on first install (agentic-sdlc does
  this): lets the very PR that adds the gate define it.
- CODEOWNERS on the workflow (issue's mitigation): Factory requires no
  reviews (`REVIEWS=0`, `CODE_OWNER=0` in `apply_branch_protection.sh`),
  so CODEOWNERS would enforce nothing. The workflow file still runs
  from the PR head — a known GitHub limit, stated in the guard row.
- Requiring it immediately: a false red on every PR teaches people to
  ignore it (Factory#538).

## Risks

- The workflow YAML itself runs from the head, so a PR can edit it to
  skip the script. Mitigated only once the check is required (a removed
  job leaves the required context missing → PR blocked).
- Old PRs without a plan link fail once required; exempt label covers
  real exemptions.
- `fetch-depth: 0` on a large history: Factory clones in seconds today.

## Verification

- `pytest tests/test_artifact_gate.py`: body slug; branch slug; two
  plans for one issue → fail; no slug on an implementation PR → fail;
  artifact-only PR with a draft plan → pass; artifact-only PR with an
  edited approved file → fail; exempt label → pass; malicious body
  (`$(…)`, backticks, newline + fake link) → ignored or rejected, never
  executed; missing base checker → skip; checker found only in head →
  still skip (base copy is the only one used).
- `actionlint` clean; all actions SHA-pinned.
- Live: this PR itself shows "skipped" (gate not on base); the next PR
  after merge shows a real verdict.
