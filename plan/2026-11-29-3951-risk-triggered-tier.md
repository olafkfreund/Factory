---
status: draft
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
- Precedence: not a Factory task → no change; no recognisable Difficulty
  → no change; `factory:risk-reviewed` label → declared tier; `Change
  mode` migration → hard; any trigger in Title / Context / Acceptance
  criteria → hard; else declared tier. Risk only raises.
- Triggers in `.github/factory-risk-triggers.toml` (stdlib `tomllib`),
  one table per category: auth/identity, secrets/crypto, money, personal
  data, schema/data, infra/prod. Case-insensitive, word-boundary match;
  a space in a term matches any whitespace.
- One marker comment `<!-- factory-risk-trigger -->`, created when a
  trigger raised the tier, edited in place after that, never deleted.
- New label `factory:risk-reviewed`; doc paragraph under the tier rules.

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
   Traps: plain `token` and `session` alone are deliberately in auth
   (owner accepted false positives over misses).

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
   unreadable event → exit 2.
   → verify: `pytest -q tests/test_factory_risk_tier.py`.

4. `.github/workflows/factory-task-label.yml`: header comment updated
   (risk triggers, #3951). `on.issues.types: [opened, edited, labeled]`;
   job `if:` from Facts; `timeout-minutes: 5`; steps: checkout (pinned,
   `persist-credentials: false`, default ref); `id: decide` running
   `python3 -I scripts/factory_risk_tier.py`; then the github-script step
   rewritten to: exit if `process.env.TIER` is empty; remove stale tier
   labels and add `factory:<tier>` (keep today's code); if
   `process.env.RAISED === 'true'`, find a comment containing the marker
   (`github.paginate(issues.listComments)`) and update it, else create
   it, body: marker + "Raised to `factory:hard` because <MATCHES>. If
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

After merge (manager): file a throwaway Factory task (Difficulty low,
"rotate the OIDC client secret") → `factory:hard` + one comment; edit →
still one comment; add `factory:risk-reviewed` → `factory:low`; close it
as not planned. Remove any `factory:*` label first if AIFactory intake is
watching this repo (check `AIFACTORY_INTAKE_REPOS`) so the test issue is
never built.

## Rollback

Revert the squash commit; the workflow returns to Difficulty-only. The
label and TOML file are inert without it.
