---
status: draft
issue: 3949
spec: spec/2026-11-29-3949-artifact-pr-gate.md
coders:
  1: coder  # stdlib script on top of the #3948 checker
  2: coder  # its tests
  3: coder  # workflow, reviewed line by line by the manager
  4: coder  # label + doc row
reviewers:
  - codex  # plan review (agent-team default)
  - codex  # diff review: a provider other than the implementer (coder = Claude)
---

# Plan: base-branch artifact gate on PRs

## Approved decisions (from the spec)

- Workflow `.github/workflows/artifact-gate.yml`, job name exactly
  `artifact gate (base-branch rules)`; `pull_request` to `main`, types
  opened, synchronize, reopened, edited, labeled, unlabeled;
  `permissions: contents: read, pull-requests: read`; `timeout-minutes: 10`.
- Two checkouts, both `persist-credentials: false`, pinned
  `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1`:
  base SHA into `base/`, head SHA into `head/` with `fetch-depth: 0`.
- Missing `base/scripts/artifact_gate.py` → summary "gate not on the
  base branch yet — skipped", exit 0. Never use the head copy.
- `python3 -I base/scripts/artifact_gate.py`; PR number, labels (JSON),
  body, head ref, base SHA, head SHA passed only through `env:`.
- Classes: artifact-only (all changed files under `intent/ spec/ plan/`)
  → approval check on touched slugs only, drafts fine; exempt (label
  `artifact:exempt`) → pass; implementation → needs a slug, and its plan
  must be `approved` with no findings from `check(root=head, slug=…)`
  run from the **base** copy of `check_artifact_approvals`.
- Slug: first `plan/(\d{4}-\d{2}-\d{2}-\d+-[a-z0-9-]+)\.md` in the body;
  else issue number from head ref `^[a-z]+/(\d+)-[a-z0-9-]+$` matched to
  exactly one `plan/*-<n>-*.md` in head (0 or >1 → fail with the fix).
- Summary to `$GITHUB_STEP_SUMMARY`; exit 0 / 1 / 2.
- Not required on day one; after a week of correct verdicts, a follow-up
  PR adds it to the Factory CHECKS row in
  `scripts/apply_branch_protection.sh` and the owner-approved script run
  applies it.
- No CODEOWNERS (Factory requires no reviews); guard row G18.

## Facts found while planning

- `check_artifact_approvals.check(root: Path, slug: str | None)
  -> list[Finding]` and `Finding` come from #3948
  (`plan/2026-11-29-3948-artifact-approval-binding.md` step 1). This
  branch is rebased on `main` after #3948 merges; implementation starts
  only then.
- `scripts/` modules import each other directly (`tests/conftest.py`
  puts `scripts/` on `sys.path`); in CI, `python3 -I base/scripts/x.py`
  puts `base/scripts` first on `sys.path` (script dir), and `-I` keeps
  `head/` and the CWD out, so `import check_artifact_approvals` resolves
  to the base copy.
- No PR template exists in this repo; the spec's "PR template gets a
  Plan line" is dropped (nothing to edit). The gate's failure message
  says what to write instead.

## Steps

1. `scripts/artifact_gate.py` (new). Docstring with Usage + Exit codes.
   `changed_files(head: Path, base_sha, head_sha) -> list[str]` via
   `git -C head diff --name-only -z base_sha...head_sha` (split on NUL);
   `classify(files, labels) -> str`; `resolve_slug(body, head_ref, head)
   -> str` raising `GateError` with the fix text;
   `run(env) -> tuple[int, list[str]]` returns exit code and summary
   lines; `main()` reads env (`PR_BODY`, `PR_LABELS`, `HEAD_REF`,
   `BASE_SHA`, `HEAD_SHA`, `HEAD_DIR`, `GITHUB_STEP_SUMMARY`), appends
   the summary, prints it too. SHAs validated `^[0-9a-f]{40}$`, labels
   parsed with `json.loads` and must be a list of strings; anything else
   → exit 2. The body is only regex-searched, never executed or echoed
   raw into the summary (quote the matched slug only).
   → verify: `python3 -I scripts/artifact_gate.py` with a fake env in a
   temp git repo (step 2 covers it).
   Traps: ruff/mypy ratchet; `subprocess.run([...], check=True)` with a
   list, never `shell=True` (security-lint whole-repo sinks).

2. `tests/test_artifact_gate.py` (new), temp git repos in `tmp_path`:
   body slug → implementation passes with an approved stamped plan;
   branch slug; two plans for one issue → fail; no slug on an
   implementation PR → fail naming the fix; artifact-only PR with a draft
   plan → pass; artifact-only PR with an edited approved file → fail;
   exempt label → pass and summary names it; body with `$(touch x)`,
   backticks, `\n` + fake `plan/` link on line 2 → slug taken only from a
   full regex match, `x` never created; malformed SHA or labels → exit 2;
   implementation PR whose plan is draft → fail; plan approved but
   changed → fail with the checker's finding.
   → verify: `pytest -q tests/test_artifact_gate.py`.

3. `.github/workflows/artifact-gate.yml` (new) per the decisions. The
   skip check is a shell `test -f base/scripts/artifact_gate.py` with no
   interpolated values. Header comment: what it checks, why base-branch,
   the known limit (the YAML itself runs from the head until the check is
   required), #3949.
   → verify: `actionlint .github/workflows/artifact-gate.yml`.
   Traps: `${{ }}` only in `env:` values, `with:` inputs and `if:`; the
   repo's `security-lint` and CodeQL (actions) run on it.

4. `.github/labels.yml`: `artifact:exempt`, colour `c2e0c6`, description
   "Exempt from the artifact gate: typo, flake lock bump or one-line
   config (managed rules)". `docs/pipeline-and-guards.md`: row G18 after
   G17 — why, how, the head-YAML limit, not yet required.
   → verify: table column count unchanged.

## Tests

```bash
pytest -q tests/test_artifact_gate.py tests/
ruff check scripts/ tests/ && ruff format --check scripts/ tests/
python scripts/ratchet_lint.py --tool mypy --base origin/main --package scripts,tests
actionlint .github/workflows/artifact-gate.yml
```

Live: this PR's own run shows "skipped" (gate not on base). The next
implementation PR after merge shows a real verdict; record it on #3949.

## Rollback

Revert the squash commit. Nothing is required yet, so removing the
workflow blocks nothing.
