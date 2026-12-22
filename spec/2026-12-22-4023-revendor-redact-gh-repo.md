---
status: draft
issue: 4023
intent: intent/2026-12-22-4023-revendor-redact-gh-repo.md
---

# Spec: re-vendor the redaction and repository-targeting fixes into the portals

Covers #4023, #4024, #4027, #4029, the re-vendor item of #4033, and olafkfreund/AIFactory#2351.

## Design

### D1. One source commit

Copy from hub commit `a1a7707a3ea397d5602a682bb7bbe7822e5ff583`. `origin/main` (`3b8aa364` on 2026-12-22) has identical `shared/` and `scripts/` trees, and CFactory's `factory_common` is already pinned there, so one pin covers the fleet.

### D2. One pull request per portal, base `dev`, byte copies only

No portal has a vendoring script. The copy is: extract `shared/` from the pinned commit, copy the `*.py` files, move the pin in the same commit. `factory_common` is pinned by `.hub-sha` beside each copy; factory-github by `HUB_SHA` in `.github/workflows/factory-github-drift.yml`. No vendored file is edited by hand. Vendored `README.md` files are portal-owned and stay.

### D3. Files per portal

`GH` below means `apps/backend/runners/github`.

| File | AIFactory | PFactory | TFactory | CFactory |
|---|---|---|---|---|
| `apps/backend/factory_common/{secrets.py,.hub-sha}` | yes | n/a | n/a | current, unchanged |
| `apps/web-server/factory_common/{secrets.py,.hub-sha}` | yes | yes | yes | n/a |
| `GH/gh_client.py` | yes | yes | yes | yes |
| `GH/providers/github_provider.py` | yes | yes | yes | yes |
| `GH/providers/{azure_devops_provider,gitlab_provider,http_github_provider,jira_provider,protocol}.py` | yes | yes | yes | current, unchanged |
| `.github/workflows/factory-github-drift.yml` (`HUB_SHA` line only) | yes | yes | yes | yes |

### D4. What changes in behaviour

- `redact()` masks a credential in a URL whatever the case of the scheme (#4024), reads a long unbroken token once (#4023), and removes a private key's body, including a cut one and PGP armor (#4033). `secrets.py` is the only `factory_common` file that differs.
- `gh` calls name the configured repository instead of taking it from the working directory (#4027, #4029). With no configured repository the arguments are unchanged.
- AIFactory, PFactory and TFactory also gain `reopen_issue` on the provider protocol and providers (#4008). Azure DevOps and Jira raise `NotImplementedError`. No class outside `providers/` implements the protocol in those three.

### D5. AIFactory's task logger (olafkfreund/AIFactory#2351)

In `apps/backend/task_logger/`:

- `transcript.py`: `_PRIVATE_KEY` stops being a local pattern and becomes the hub's, `next(p.regex for p in SECRET_PATTERNS if p.name == "private-key-block")`. Its `sub` call stays first in `_clean`. It must see the untouched string: the environment-value replacement that follows can damage a key's header (a value of `PRIVATE KEY` did so in a probe), and then the final `redact()` misses the body. The rest of the order is unchanged.
- `tool_input.py`: the same. `_PEM` stops being a local pattern and becomes the hub's rule, still run before `redact()`; `import re` goes; the docstring is updated. `redact()` alone is not enough: it applies token rules first, and one of them can consume the header of a key that directly follows a token. Changing that order in the hub is a follow-up, not part of this work.

`_ANTHROPIC_KEY` in `transcript.py` stays: the hub helper now covers the same shape, but the approved intent is about private keys.

### D6. Tests

Each copy that changes gets one test that an uppercase-scheme URL credential is redacted:

| Test file | Copy it exercises |
|---|---|
| AIFactory `apps/backend/task_logger/test_transcript.py` | backend |
| AIFactory `apps/web-server/tests/test_logsafe_vendored.py` | web-server |
| PFactory `apps/web-server/tests/test_logsafe_vendored.py` | web-server |
| TFactory `apps/web-server/tests/test_logsafe_vendored.py` | web-server |

CFactory's `factory_common` does not change, so it gets no new test.

AIFactory also gets tests in `test_transcript.py` and `test_tool_input.py` for a key with no footer, PGP armor, every header label the old local pattern matched, a masked environment value that overlaps a key header, and a token directly before a key. Key bodies in tests are short and obviously fake.

## Alternatives rejected

- Copying only the changed functions: both drift gates compare bytes.
- Pinning hub `origin/main`: identical shared code, and it would move CFactory's already-current `factory_common` pin for nothing.
- A wider local pattern in AIFactory's task logger (the other fix #2351 offers): a second copy of the rule, which is how this gap arose.
- Writing a vendoring script: four one-time copies; the drift gates already verify the result.

## Risks

- A portal test that asserts an old `gh` argument list, or a fake that lacks `reopen_issue`, could fail. A dry run on throwaway copies of the four `origin/dev` trees (2026-12-22) ran the GitHub, provider and redaction tests before and after the copy and saw no new failure. That was a selection, not the full suites; the full suites and CI decide.
- A call that used to follow the working directory's remote now goes to the configured repository. That is the fix; a deployment with a wrong configured repository would now show it.
- A key header with no footer is redacted to the end of the value, so a quoted header line loses the rest of that value (accepted by the owner for #2351).
- Two gaps against the outcomes of #2351, listed under Open questions.
- Running portals keep the old behaviour until their next release. No deploy is part of this work.
- Reverting a portal pull request restores the weaker redaction.

## Open questions

Both need the owner; this spec and its plan are not approved until they are settled.

1. **AIFactory O1.** "A private key with no footer is redacted" is not true for `-----BEGIN ENCRYPTED PRIVATE KEY-----`: neither the hub helper nor AIFactory's old pattern matches that header. Meeting O1 for it needs a hub change.
2. **AIFactory O4.** "Everything redacted today is still redacted" is not true for one malformed shape: a header of label A, an END line of label B, more text, then the END line of label A. The old local rule removes all of it; the hub rule stops at B and leaves the rest. I know of no key tool that writes that shape. Ways to keep the coverage: change the hub pattern, or have the task logger drop everything from any key header to the end of the value (the hub's matcher, no second pattern, but ordinary text after a complete key would be lost, which the owner has accepted only for a key with no footer).

Choices: narrow O1 and O4 in the AIFactory intent to what the hub rule covers; or change the hub pattern first and re-vendor from that commit. The drop-to-end rule settles question 2 only.

## Verification

- O1: for each portal, a byte comparison of every `*.py` under each `factory_common` with the pinned commit, and the hub's `check_factory_github_drift.py` against the same commit.
- O2: on each portal's `dev` after merge, the factory-common and factory-github drift workflows and the repository tests are green.
- O3: the pins read from each `origin/dev` name the commit in D1; the manager closes #4023, #4024, #4027 and #4029 with those results and ticks the re-vendor item of #4033. `scripts/check_pin_freshness.py` is not used as evidence: it has no factory-github gate, and on 2026-12-22 it exits 2 because CFactory is missing from its factory-ui layout (unrelated, not changed here).
- AIFactory#2351 O1 and O2: the new tests in D6 fail before the change and pass after. O3: no private-key pattern remains in `task_logger/`. O4: the existing tests and the per-label test pass.
