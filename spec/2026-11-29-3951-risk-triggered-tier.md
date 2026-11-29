---
status: approved
approved_digest: 9f7d203d2b3a1aa5
intent_digest: b8c8a76950babd85
issue: 3951
intent: intent/2026-11-29-3951-risk-triggered-tier.md
---

# Spec: risk-triggered factory:hard

## Design

**Decision in Python, API calls in github-script.** The workflow gets
three steps:

1. `actions/checkout` (pinned SHA already used in this repo) of the
   default branch. `issues` events always run the default-branch
   workflow, so the checked-out scripts and trigger file are the
   default-branch copies.
2. `python3 -I scripts/factory_risk_tier.py` reads the issue from
   `$GITHUB_EVENT_PATH` (JSON, never interpolated into the command),
   decides the tier and writes `tier`, `matches` and `reason` to
   `$GITHUB_OUTPUT`.
3. The existing `actions/github-script` step applies the label (same
   stale-label removal as today) and creates or edits one comment marked
   `<!-- factory-risk-trigger -->`. It reads the step outputs through
   `process.env`, not `${{ }}` inside the script.

**Decision** — `decide_tier(sections, labels, triggers) -> Decision`:

1. Not a Factory task (no `### Difficulty` and no `pfactory` label) →
   no change (today's behaviour).
2. Declared tier from Difficulty (`low | medium | hard`); none → no change.
3. Label `factory:risk-reviewed` present → declared tier, no risk check.
4. `Change mode` starts with `migration` → `hard`.
5. Any trigger matches the Title, Context or Acceptance criteria sections
   → `hard`, with the category and matched words.
6. Otherwise the declared tier.

**Triggers** — `.github/factory-risk-triggers.toml`, read with stdlib
`tomllib`: one table per category (auth/identity, secrets/crypto, money,
personal data, schema/data, infra/prod) holding a list of terms. Terms
are matched case-insensitively on word boundaries (`\b<term>\b`, spaces
in a term match any whitespace), so `auth` does not match `author`.

**Comment** — only when a trigger raised the tier: "Raised to
factory:hard because <category>: <words>. If that is wrong, a
maintainer adds `factory:risk-reviewed`." Edited in place on later
edits; left alone (not deleted) if a later edit no longer triggers.

**Label** — `factory:risk-reviewed` in `.github/labels.yml`. Only users
with triage rights can add labels.

**Docs** — one paragraph in `docs/creating-issues-and-workitems.md`
under the tier rules.

## Alternatives rejected

- **All logic in github-script JS** (the issue's default): CI has no JS
  test runner (`node --test` appears in no workflow), so the decision
  would go untested. The issue named this fallback.
- **YAML trigger file**: needs a YAML parser; stdlib has `tomllib` and
  the repo already uses TOML for its allowlists.
- **Matching the whole body**: other form sections (target repo URL)
  would cause false positives.
- **Lowering the tier when no trigger matches**: out of scope; risk only
  raises.

## Risks

- **False positives** push cheap tasks to `hard` (slower, costlier). The
  comment shows why and the override label clears it.
- **Poll race**: AIFactory could poll between `opened` and the label
  being applied. Today the form sets no tier label, so an issue without
  a tier label is skipped (`skipped-no-tier`) until the workflow labels
  it. A filer who adds `factory:low` by hand at creation could race; the
  stale-label removal fixes it on the next run, and the poller's
  highest-wins only helps.
- **Edit storms**: each edit reruns the job; the comment is edited, not
  duplicated.

## Verification

- `pytest tests/test_factory_risk_tier.py`: low + no trigger → low;
  low + "OIDC" → hard; medium + migration → hard; hard stays hard;
  trigger + `factory:risk-reviewed` → declared tier; "author" does not
  match `auth`; trigger only in Target repository → no raise; not a
  Factory task → no change; outputs file format; the TOML file loads and
  every category is non-empty.
- `actionlint` clean on the workflow.
- Live check after merge: file a throwaway Factory task (Difficulty low,
  "rotate the OIDC client secret"), see `factory:hard` and one comment;
  edit it, still one comment; add `factory:risk-reviewed`, edit, see
  `factory:low`; close it.
