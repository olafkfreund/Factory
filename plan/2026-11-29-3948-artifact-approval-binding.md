---
status: draft
issue: 3948
spec: spec/2026-11-29-3948-artifact-approval-binding.md
coders:
  1: coder  # stdlib script with clear rules; the manager's worker
  2: coder  # tests for the same script, same context
  4: coder  # one doc row
reviewers:
  - codex  # plan review (agent-team default)
  - codex  # diff review: a provider other than the implementer (coder = Claude)
---

# Plan: content-bound artifact approvals

## Approved decisions (from the spec)

- New gate `scripts/check_artifact_approvals.py`, stdlib only, exit codes
  0 pass / 1 findings / 2 cannot read, `--self-test` offline.
- `--approve <path>` flips `status: draft` → `approved` and writes into
  the frontmatter: intent `approved_digest`; spec `approved_digest` +
  `intent_digest`; plan `approved_digest` + `spec_digest`. It refuses
  (exit 1) if the predecessor is missing, not approved, or fails its own
  check. Running it on an already-approved file re-stamps it (used once
  for the backfill) only with `--backfill`; without it, an approved file
  is refused.
- Check mode (default) scans `intent/ spec/ plan/` under `--root`, or one
  `--slug`. Rules, one line per finding `<path>: <rule>: <detail>`:
  1. `bad-status`: status missing or not `draft | approved`;
  2. `bad-link`: `intent:` (spec) / `spec:` (plan) missing, file missing,
     or a different slug;
  3. `no-digest`: approved without `approved_digest`;
  4. `changed`: recomputed digest ≠ `approved_digest`;
  5. `predecessor-draft`: approved while predecessor is not approved;
  6. `stale-base`: `intent_digest` / `spec_digest` ≠ predecessor's
     current `approved_digest`.
- Digest: first 16 hex of SHA-256 of the file with (a) the lines
  `status:`, `approved_digest:`, `intent_digest:`, `spec_digest:` removed
  from the frontmatter and (b) in plans, the `## Deviations` section
  (heading to the next `## ` heading or EOF) removed; trailing whitespace
  at EOF ignored. All other frontmatter (`coders:`, `reviewers:`) counts.
- Not a proof of human approval: say so in the docstring and doc row.
- Backfill every existing slug on `main` in this PR. Skill edits go to the
  nixos-config repo later, bundled with #3950 and #3952.

## Facts found while planning (not in the spec)

- `main` has 131 slugs in each folder, all `approved`. 41 plans already
  have a `## Deviations` section, so the carve-out matches practice (the
  spec's "none on main" risk was wrong; it is harmless).
- `plan/2026-11-17-closeout.md` is a closeout note with no issue number
  and no `spec:`. Rule: only files named `YYYY-MM-DD-<issue>-<slug>.md`
  are artifacts; others are skipped and counted in the summary line.
- Script conventions to copy: `scripts/check_merge_attribution.py`
  (docstring with Usage + Exit codes, `--self-test`), tests import the
  module directly because `tests/conftest.py` puts `scripts/` on
  `sys.path` (see `tests/test_branch_divergence.py`).

## Steps

1. `scripts/check_artifact_approvals.py` (new): implement the decisions
   above. Structure: `parse(path) -> Artifact(stage, slug, meta, text)`
   (frontmatter = lines between the first two `---`; only top-level
   `key: value` lines go into `meta`, indented and commented lines are
   kept verbatim in the text); `digest(artifact) -> str`;
   `check(root, slug=None) -> list[Finding]`; `approve(path, backfill)`
   which rewrites only the four approval lines, inserting the digest
   lines directly after `status:`; `main(argv)` with `--root`, `--slug`,
   `--approve PATH`, `--backfill`, `--self-test`. Summary line on stdout:
   `checked N artifact(s), skipped M, F finding(s)`.
   → verify: `python3 -I scripts/check_artifact_approvals.py --self-test`
   exits 0.
   Traps: `ruff` via `standards/ruff.toml` (line length, import sort with
   plain names, no `as` aliases in parenthesised imports); mypy ratchet is
   diff-scoped, so type every function; no third-party imports (no YAML).

2. `tests/test_check_artifact_approvals.py` (new): build fixtures in
   `tmp_path`. Cases: approved+unchanged passes; one-word edit outside
   `## Deviations` → `changed`; edit only inside `## Deviations` passes;
   plan approved while spec draft → `predecessor-draft`; spec re-approved
   after plan approval → `stale-base` on the plan; draft never needs a
   digest; `approved` without digest → `no-digest`; wrong `spec:` slug →
   `bad-link`; `--approve` refuses an unapproved predecessor and leaves
   the file byte-identical; `--approve` keeps an indented `coders:` block
   byte-identical; editing `coders:` after approval → `changed`;
   non-artifact name is skipped; file with no frontmatter → exit 2;
   `_self_test() == 0`.
   → verify: `pytest -q tests/test_check_artifact_approvals.py`.
   Traps: `ruff format --check scripts/ tests/` is blocking.

3. Backfill (manager runs it, no hand edits): for every slug on the
   branch, in order intent → spec → plan,
   `python3 -I scripts/check_artifact_approvals.py --approve <file> --backfill`.
   Then `python3 -I scripts/check_artifact_approvals.py` must exit 0.
   Any refusal is listed in the PR body; fix only a broken link that has
   one obvious target, otherwise stop and report.
   → verify: check mode exits 0; `git diff --stat` touches only
   frontmatter lines (`git diff -U0 | grep '^[+-]' | grep -v -E '^(\+\+\+|---|[+-](status|approved_digest|intent_digest|spec_digest):)'`
   prints nothing).

4. `docs/pipeline-and-guards.md`: add row **G17 Content-bound artifact
   approvals** after G16: why ("an approved spec/plan edited later still
   read as approved"), how (`check_artifact_approvals.py`, digest in
   frontmatter, order enforced at `--approve`), and the limit ("proves
   unchanged, not who approved; human anchor is #3864 W2").
   → verify: renders as a table row (same column count).

## Tests

```bash
python3 -I scripts/check_artifact_approvals.py --self-test
pytest -q tests/test_check_artifact_approvals.py
pytest -q tests/
python3 -I scripts/check_artifact_approvals.py   # exit 0 after backfill
ruff check scripts/ tests/ && ruff format --check scripts/ tests/
```

## Rollback

Revert the squash commit. The added frontmatter lines are inert without
the script; nothing else reads them.
