---
status: approved
approved_digest: e125a1f2b73c7b97
spec_digest: 707fb8396500129b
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
  from the frontmatter and (b) in plans, every `## Deviation…` section
  removed: a level-2 heading starting `## Deviation` (any suffix, e.g.
  `## Deviations (recorded with the code)`; 25 forms exist on `main`),
  outside fenced code, up to the next level-2 heading or EOF; trailing
  whitespace at EOF ignored. All other frontmatter (`coders:`,
  `reviewers:`) counts. Anything inside a deviation section is invisible
  to the digest by design.
- Frontmatter must open on line 1 and close; duplicate approval keys or
  an unterminated header → exit 2, nothing written.
- Not a proof of human approval: say so in the docstring and doc row.
- Backfill every existing slug on `main` in this PR. Skill edits go to the
  nixos-config repo later, bundled with #3950 and #3952.

## Plan review (Codex, gpt-6.2-astra via herdr-team review member)

Five findings, all taken: deviation heading forms (confirmed: 25
variants, `grep -h '^## Deviation' plan/*.md`); backfill must be pinned
to `main` bytes (confirmed); the diff filter could not prove a
frontmatter-only rewrite (confirmed); rewrite tests too narrow
(taken, except CRLF / missing final newline: none of the 393 files has
either); missing test cases for several spec rules (confirmed).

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
   `_self_test() == 0`. From the plan review: edits inside both real
   heading forms `## Deviations (recorded with the code that made them)`
   and `## Deviations` pass, an edit in the following `## Tests` fails, a
   literal `## Deviations` inside a fenced code block hides nothing;
   whole-file expected-byte comparison after `--approve` on a fixture with
   `coders:` and `reviewers:` blocks, inline comments, a `1-6:` key and a
   body line `status: approved`; duplicate `approved_digest` or an
   unterminated header → exit 2 and file unchanged; `bad-status`; missing
   artifact folders → exit 2; `--approve` against a predecessor whose body
   changed while its stored digest stayed → refused, target
   byte-identical; plain `--approve` of an approved file → refused;
   `--backfill` rerun is idempotent; `spec:` pointing at the right slug
   but the wrong stage folder → `bad-link`; `stale-base` by editing and
   re-approving the spec so its digest changes.
   → verify: `pytest -q tests/test_check_artifact_approvals.py`.
   Traps: `ruff format --check scripts/ tests/` is blocking.

3. Backfill (manager runs it, no hand edits). Pin `BASE=$(git rev-parse origin/main)`.
   a. For every eligible artifact in `git ls-tree --name-only $BASE intent/ spec/ plan/`,
      assert the working-tree bytes equal `git show $BASE:<path>` before
      writing (any difference → stop and report; nothing branch-only gets
      stamped).
   b. Stamp in order intent → spec → plan with
      `python3 -I scripts/check_artifact_approvals.py --approve <file> --backfill`;
      print a per-stage count and require it to equal the eligible count.
   c. Verify each stamped file with a small inline Python check: the file
      equals the `$BASE` bytes with only the expected digest lines
      inserted directly after the existing `status:` line of the opening
      frontmatter, and that `status:` line byte-identical.
   d. The #3948 chain itself is stamped last, after this plan's approval
      commit, with plain `--approve` order already satisfied.
   e. `python3 -I scripts/check_artifact_approvals.py` exits 0 and its
      summary counts every eligible file; a second `--backfill` run is a
      no-op (`git diff` empty).
   Any refusal is listed in the PR body; fix only a broken link with one
   obvious target, otherwise stop and report.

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
python scripts/ratchet_lint.py --tool mypy --base origin/main --package scripts,tests
```

## Rollback

Revert the squash commit. The added frontmatter lines are inert without
the script; nothing else reads them.

## Deviations

- Gate honesty listing: `tests/test_gate_honesty.py` requires every
  `scripts/check_*.py` to be covered or exempt, which the plan missed. A
  passing check now also prints `<path> <approved_digest|draft>` per artifact
  before the summary, and that test file gets a `_COVERED` entry and a case.
- `--approve` refuses when anything upstream of the target (spec and intent for
  a plan) has a finding, not only the immediate predecessor; test added.
  Downstream artifacts are not consulted: they have `no-digest` during the
  backfill and `stale-base` after an upstream re-approval, so refusing on them
  would block both.
- Diff review (Codex) fixes: heading recognition (indented, tab, Setext),
  status line kept verbatim on backfill, atomic write, stronger fenced test,
  G17 wording.
- Round-2 diff review (Codex) fixes, by the manager: only an ATX
  `## Deviation…` heading opens a section (a Setext title no longer
  does; every level-1/2 heading form still closes one); a multi-line
  `<!-- … -->` comment is treated like code, so a marker inside it
  hides nothing; G17 wording trimmed. Review rounds capped at 2: these
  fixes are covered by new tests, not a third review.
