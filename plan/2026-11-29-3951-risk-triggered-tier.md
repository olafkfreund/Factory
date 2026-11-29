---
status: approved
approved_digest: b7d236fa1cb95022
spec_digest: 9f7d203d2b3a1aa5
issue: 3951
spec: spec/2026-11-29-3951-risk-triggered-tier.md
coders:
  1: coder  # data file
  2: coder  # small stdlib decision script
  3: coder  # its tests
  4: coder  # workflow wiring, reviewed by the manager line by line
  5: coder  # one label entry
  6: coder  # one doc paragraph
reviewers:
  - codex  # plan review (agent-team default)
  - codex  # diff review: a provider other than the implementer (coder = Claude)
---

# Plan: risk-triggered factory:hard

## Approved decisions (from the spec)

- Decision in `scripts/factory_risk_tier.py` (stdlib, run with
  `python3 -I`), API calls stay in `actions/github-script`. The issue is
  read from `$GITHUB_EVENT_PATH`; outputs `tier`, `matches`, `reason` go
  to `$GITHUB_OUTPUT`; github-script reads them through `process.env`.
  No `${{ github.event.* }}` inside any `run:` or `script:`.
- Precedence: **as revised in "Plan review" below** (migration before
  the override; a trigger raises even without a valid Difficulty).
  Risk only raises.
- Triggers in `.github/factory-risk-triggers.toml` (stdlib `tomllib`),
  one table per category: auth/identity, secrets/crypto, money, personal
  data, schema/data, infra/prod. Case-insensitive, word-boundary match;
  a space in a term matches any whitespace.
- One marker comment `<!-- factory-risk-trigger -->`, created when a
  trigger raised the tier, edited in place after that, never deleted.
- New label `factory:risk-reviewed`; doc paragraph under the tier rules.

## Plan review (Codex, herdr-team review member) and what changed

Eight findings, all taken; they refine the spec's design without
changing its outcome:

- **Current state, not the event snapshot.** The first github-script
  step fetches the issue (`issues.get`: title, body, labels) and writes
  it to `$RUNNER_TEMP/issue.json`; Python reads that file. The job gets
  `concurrency: { group: factory-task-label-${{ github.event.issue.number }}, cancel-in-progress: false }`
  so runs for one issue are serialised and each sees the latest state
  (fixes stale-label races and duplicate comments).
- **Precedence revised** (spec order kept for the rest): not a Factory
  task → no change; `Change mode` migration → hard (the form promises
  it, so the override does not beat it); `factory:risk-reviewed` →
  declared tier; any trigger → hard **even when Difficulty is missing or
  unrecognisable**; else declared tier; no Difficulty and no trigger →
  no change.
- **Override lifetime.** The override covers later edits too; that is
  stated in the comment and the doc. Removing it re-runs the check:
  trigger types add `unlabeled`, and the job `if:` accepts `labeled` /
  `unlabeled` only for `factory:risk-reviewed`.
- **Parser.** Sections are cut only at the form's own headings, in form
  order (`Title`, `Context`, `Acceptance criteria`, `Target repository`,
  `Difficulty`, `Change mode`, plus any later ones read from
  `.github/ISSUE_TEMPLATE/factory-task.yml` labels). A `### ` heading a
  user typed inside Context stays part of Context. A form label that
  appears twice → scan the whole body for triggers (fail towards hard).
- **The GitHub issue title is scanned** as well as the body's Title.
- **Comment identity.** Update only a comment whose author is
  `github-actions[bot]` and whose first line is exactly the marker;
  otherwise create one.
- **Terms.** Matching allows a plural suffix (`s`/`es`) and treats space
  and hyphen as the same (`api-key` = `api key`). Dropped as too noisy:
  `session`, `charge`, `token rotation`; `retention` becomes
  `data retention`. Plain `token` is **not** a trigger (LLM "tokens"
  would fire constantly); the step-1 trap note below is corrected.
- **Live check** only after confirming Factory is not an intake repo
  (`AIFACTORY_INTAKE_REPOS` in the AIFactory deployment values in
  factory-gitops); if it is, or it cannot be confirmed, skip the live
  check and rely on the tests.

## Facts found while planning

- Issue-form sections render as `### <Label>\n\n<value>`, and an empty
  optional field renders `_No response_`. Today's JS reads only the first
  line of a section (`[^\n#]+`); Context and Acceptance criteria are
  multi-line, so the new parser takes everything up to the next `### `.
- AIFactory takes the highest tier label present
  (`AIFactory/apps/backend/pfactory/tiers.py:112`) and skips issues with
  no tier label (`apps/backend/intake/poller.py:136`): no AIFactory change.
- No JS test runner in CI; pytest runs `tests/` (`contracts.yml:169`).
- Pinned SHAs in use: `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1`,
  `actions/github-script@3a2844b7e9c422d3c10d287c895573f7108da1b3`
  (v7.0.1, already in this workflow). The runner's system `python3`
  (3.12 on ubuntu-latest) has `tomllib`; no setup-python needed.
- The workflow must also run when a maintainer adds
  `factory:risk-reviewed`, or the override needs a dummy edit: add
  `labeled` to the trigger types, and skip the job for any other label
  (`if: github.event.action != 'labeled' || github.event.label.name == 'factory:risk-reviewed'`).
  Its own `factory:<tier>` labels therefore do not retrigger it.

## Steps

1. `.github/factory-risk-triggers.toml` (new): header comment (what it
   is, raise-only, edit by PR); tables `[auth]`, `[secrets]`, `[money]`,
   `[personal_data]`, `[schema]`, `[infra]`, each `terms = [...]` with
   the issue's lists: auth: auth, authentication, authorization, login,
   oauth, oidc, saml, scim, jwt, session, password, mfa, 2fa, rbac,
   permission, permissions, sso; secrets: secret, secrets, credential,
   credentials, api key, private key, encrypt, encryption, kms, vault,
   cosign, signing key, token rotation; money: payment, payments,
   billing, invoice, refund, stripe, pricing, charge; personal_data: pii,
   gdpr, personal data, email address, phone number, retention, delete
   user; schema: migration, schema, alter table, drop table, backfill,
   data loss; infra: production, prod, terraform destroy, branch
   protection, ruleset, workflow permissions.
   → verify: `python3 -c "import tomllib;print(tomllib.load(open('.github/factory-risk-triggers.toml','rb')).keys())"`.
   Apply the term changes from the plan review section (drop `session`,
   `charge`, `token rotation`; `retention` → `data retention`; no plain
   `token`).
   Traps: none.

2. `scripts/factory_risk_tier.py` (new): docstring with Usage + Exit
   codes like `scripts/check_merge_attribution.py`. Functions:
   `sections(body) -> dict[str, str]` (lower-cased label → text up to
   next `### `, `_No response_` → empty); `load_triggers(path)`;
   `decide_tier(sections, labels, triggers) -> Decision(tier: str | None,
   raised: bool, reason: str, matches: dict[str, list[str]])`;
   `main(argv)` with `--event PATH` (default `$GITHUB_EVENT_PATH`),
   `--triggers PATH` (default the TOML above, relative to repo root via
   `Path(__file__)`), `--output PATH` (default `$GITHUB_OUTPUT`; stdout
   when unset). Output keys: `tier` (`low|medium|hard` or empty = no
   change), `raised` (`true|false`), `reason` (one line), `matches`
   (one line, `category: word, word; category: word`). Newlines in
   values are impossible by construction; assert it. Exit 0 always on a
   decision, 2 when the event or trigger file cannot be read.
   → verify: `python3 -I scripts/factory_risk_tier.py --event tests/fixtures/<one fixture> --triggers .github/factory-risk-triggers.toml`.
   Traps: ruff via `standards/ruff.toml`; mypy ratchet types every def.

3. `tests/test_factory_risk_tier.py` (new) with small event fixtures
   built in-test (dicts dumped to `tmp_path`): the spec's list — low + no
   trigger → low; low + "rotate the OIDC client secret" → hard and
   matches name auth and secrets; medium + migration → hard; hard stays
   hard, raised false; trigger + `factory:risk-reviewed` → declared tier;
   "author" does not match `auth`; "production" in Target repository
   only → no raise; not a Factory task → tier empty; no Difficulty →
   tier empty; multi-line Context with the trigger on line 3 → raised;
   `_No response_` handled; the real TOML loads and every table has
   ≥1 term; output file has exactly the four keys, one line each;
   unreadable event → exit 2. From the plan review: existing `factory:low`
   label + malformed Difficulty + risky Context → hard; override + migration
   → hard; override present → declared tier; trigger only in the GitHub
   issue title → hard; a user-typed `### Notes` heading inside Context
   with a trigger below it → hard; duplicated form label → whole body
   scanned; `refunds`, `migrations`, `API-Key`, mixed case and a phrase
   split across a newline (`private\nkey`) match; `authority`, `author`,
   `sessions`, `tokens` do not.
   → verify: `pytest -q tests/test_factory_risk_tier.py`.

4. `.github/workflows/factory-task-label.yml`: header comment updated
   (risk triggers, #3951). `on.issues.types: [opened, edited, labeled, unlabeled]`;
   job `if:` accepts `opened`/`edited`, and `labeled`/`unlabeled` only
   for `factory:risk-reviewed`; job `concurrency` per issue number,
   `cancel-in-progress: false`; `timeout-minutes: 5`; steps: checkout
   (pinned, `persist-credentials: false`, default ref); github-script
   `issues.get` → `$RUNNER_TEMP/issue.json` (`{title, body, labels}`);
   `id: decide` running
   `python3 -I scripts/factory_risk_tier.py --issue "$RUNNER_TEMP/issue.json"`
   (replace `--event` in step 2 with `--issue`, same JSON shape);
   then the github-script step rewritten to: exit if `process.env.TIER`
   is empty; remove stale tier labels (from the fetched labels, not the
   event) and add `factory:<tier>`; if `process.env.RAISED === 'true'`,
   find a comment by `github-actions[bot]` whose first line is exactly the
   marker (`github.paginate(issues.listComments)`) and update it, else
   create it, body: marker + "Raised to `factory:hard` because <MATCHES>. If
   that is wrong, a maintainer adds `factory:risk-reviewed`." Env for the
   step: `TIER`, `RAISED`, `MATCHES`, `REASON` from
   `steps.decide.outputs.*`.
   → verify: `actionlint .github/workflows/factory-task-label.yml`.
   Traps: permissions unchanged (`issues: write`, `contents: read`);
   `standards`/security-lint scan workflows: no expression interpolation
   of event fields in `run:`/`script:`.

5. `.github/labels.yml`: add after `plan-type:migration`:
   `factory:risk-reviewed`, colour `fbca04`, description "Maintainer
   checked the risk triggers: use the declared Difficulty (#3951)."
   → verify: `python3 -I scripts/sync_labels.py --help` still parses, or
   the existing labels test if one exists (`grep -l labels.yml tests/`).

6. `docs/creating-issues-and-workitems.md`: under "Rules" add a bullet:
   risky words (auth, secrets, money, personal data, schema, production;
   list in `.github/factory-risk-triggers.toml`) in the title, context or
   acceptance criteria raise the tier to `hard` and leave a comment; a
   maintainer clears a false positive with `factory:risk-reviewed`.

## Tests

```bash
pytest -q tests/test_factory_risk_tier.py tests/
ruff check scripts/ tests/ && ruff format --check scripts/ tests/
python scripts/ratchet_lint.py --tool mypy --base origin/main --package scripts,tests
actionlint .github/workflows/factory-task-label.yml
```

After merge (manager), only once Factory is confirmed absent from
`AIFACTORY_INTAKE_REPOS`: file a throwaway Factory task (Difficulty low,
"rotate the OIDC client secret") → `factory:hard` + one comment; edit →
still one comment; add `factory:risk-reviewed` → `factory:low`; close it
as not planned. Remove any `factory:*` label first if AIFactory intake is
watching this repo (check `AIFACTORY_INTAKE_REPOS`) so the test issue is
never built.

## Rollback

Revert the squash commit; the workflow returns to Difficulty-only. The
label and TOML file are inert without it.

## Deviations

- Step 2 (worker report): signatures are `sections(body, headings)` and
  `decide_tier(issue, triggers, headings)` because the decision needs
  the GitHub title and raw body; form headings are read from
  `.github/ISSUE_TEMPLATE/factory-task.yml` (none hard-coded; an
  unreadable template exits 2); `--issue` is required (no
  `$GITHUB_EVENT_PATH` default, different shape). On a duplicated form
  label the last occurrence wins for Difficulty/Change mode and the
  whole body is scanned for triggers.
- Step 4: the comment adds "(it also covers later edits)".
- Known limit kept: a hand-written `pfactory` issue without form
  headings has only its title scanned (spec's scanned-sections rule).
- Diff review (Codex) fixes: form headings out of form order are now
  ambiguous like duplicates (whole body scanned, last occurrence wins),
  with a reordered-form regression test; a failed tier-label removal
  other than 404 now fails the job instead of leaving two tier labels.
