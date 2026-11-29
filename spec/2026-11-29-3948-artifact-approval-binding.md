---
status: approved
approved_digest: 707fb8396500129b
intent_digest: 05be5da3c1b90400
issue: 3948
intent: intent/2026-11-29-3948-artifact-approval-binding.md
---

# Spec: content-bound artifact approvals

## Design

New gate `scripts/check_artifact_approvals.py`, stdlib only, two modes.

**Approve** — `--approve <path>` flips `status: draft` to `approved` and
writes the digest of what was approved into the file's frontmatter:

| Stage  | Fields written |
| ------ | -------------- |
| intent | `approved_digest` |
| spec   | `approved_digest`, `intent_digest` (the intent's `approved_digest`) |
| plan   | `approved_digest`, `spec_digest` (the spec's `approved_digest`) |

It refuses (exit 1) when the predecessor is missing, not approved, or
fails its own check, so approval order is enforced at the moment of
approval. The approval commit stays a convention
(`docs(<stage>): approve <slug> (#n)`); the digest is what reaches `main`.

**Check** — default mode, scans `intent/ spec/ plan/` under `--root`
(default: repo root) or only `--slug S`. Findings, one line each,
`<path>: <rule>: <detail>`:

1. `status` missing or not `draft | approved`.
2. Predecessor link (`intent:` in a spec, `spec:` in a plan) missing,
   pointing to a missing file, or to a different slug.
3. `approved` without `approved_digest`.
4. Content changed: the recomputed digest differs from `approved_digest`.
5. Approved, but its predecessor is not approved.
6. Built on an older predecessor: `intent_digest` / `spec_digest`
   differs from the predecessor's current `approved_digest`.

**Digest** — first 16 hex of SHA-256 over the file with (a) the lines of
the approval fields themselves (`status`, `approved_digest`,
`intent_digest`, `spec_digest`) removed and (b) in a plan, the
`## Deviations` section removed (from its heading to the next `## `
heading or end of file). Everything else counts, including the rest of
the frontmatter, so a change to `coders:` / `reviewers:` after approval
voids it, as the skill already says. Trailing whitespace at end of file
is ignored.

**Exit codes** 0 pass, 1 findings, 2 cannot read (no artifact folders,
a file without frontmatter). `--self-test` runs the core cases offline
in a temp dir, like the other gates.

**Backfill** — the 14 existing slugs on `main` get digests in this PR
by running `--approve` on each already-approved file in order
(intent → spec → plan). Their status already says approved; the
backfill records the text as it is on `main` today. Any that `--approve`
refuses (order already broken) are reported in the PR and fixed or left
as findings for the owner.

**Docs** — a guard row in `docs/pipeline-and-guards.md`. The
`artifact-workflow` skill lives in the NixOS config repo; its update
("approve with `--approve`", "`## Deviations` in plans") goes in one
nixos-config PR together with #3950's and #3952's skill edits.

## Alternatives rejected

- **Git history as the baseline** (the issue's first design: compare the
  file with its blob in the approval commit). `main` squash-merges, so
  approval commits never reach it: one `approve` commit exists in the
  whole of `main`'s history. The check would only work on PR branches.
- **An allowlist for legacy artifacts** (issue's design). Backfilling
  digests is one command per file and leaves no ratchet code to keep.
- **Signed approval commits.** Lost on squash, and each approval would
  need a hardware prompt; the human anchor is #3864 W2.
- **Hash in a table row in the body** (agentic-sdlc). Same forgeability
  as frontmatter, harder to parse.

## Risks

- **Forgeable by an agent**: anyone who can edit the file can run
  `--approve`. The check proves "unchanged since recorded", not "a human
  approved". Stated in the script docstring and the guard row.
- **Frontmatter rewriting**: `--approve` edits YAML-ish frontmatter by
  line. Nested blocks (`coders:` with indented children) must survive
  untouched; covered by a test.
- **Plans that use `## Deviations` for other text** today: none on
  `main` (checked with grep when implementing).

## Verification

- `pytest tests/test_check_artifact_approvals.py` covers every rule,
  the deviation carve-out, frontmatter preservation, refusal on an
  unapproved predecessor, and exit 2 on unreadable input.
- `python3 scripts/check_artifact_approvals.py` on the PR branch exits 0
  after the backfill.
- Editing one word in an approved plan outside `## Deviations` makes it
  exit 1 naming that file.
- ruff, ruff format, mypy ratchet and the hub pytest suite stay green.
