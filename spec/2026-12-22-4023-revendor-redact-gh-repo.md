---
status: approved
approved_digest: 7134046c9102c7b2
intent_digest: 4a048336dcd1e2be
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
- `gh` calls name the configured repository instead of taking it from the working directory (#4027, #4029). `GHClient` leaves the arguments unchanged when none is configured; `GitHubProvider`'s methods now always pass `-R` with the repository the provider was built with, a required field.
- AIFactory, PFactory and TFactory also gain `reopen_issue` on the provider protocol and providers (#4008). Azure DevOps and Jira raise `NotImplementedError`. No class outside `providers/` implements the protocol in those three.

### D5. AIFactory's task logger (olafkfreund/AIFactory#2351)

In `apps/backend/task_logger/`:

- `transcript.py`: `_PRIVATE_KEY` stops being a local pattern and becomes the hub's, `next(p.regex for p in SECRET_PATTERNS if p.name == "private-key-block")`. `_clean` also stops replacing one thing after another: a new `_mask_spans` takes the matches of that rule, of `_ANTHROPIC_KEY` and of every secret environment value from the original string, masks their union, and `redact()` runs on the result. Any one of the three run first can damage what another has to match: a value of `PRIVATE KEY` damages a key header; the key rule run first stops the whole-value mask of an environment value that holds an armored key among other text; the token rule run first eats the start of a header written against it.
- `tool_input.py`: `_PEM` stops being a local pattern and becomes the hub's rule, still run before `redact()`; `import re` goes; the docstring is updated. `redact()` alone is not enough: it applies token rules first, and one of them can consume the header of a key that directly follows a token. Changing that order in the hub is a follow-up, not part of this work.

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

AIFactory also gets tests in `test_transcript.py` and `test_tool_input.py` for a key with no footer, PGP armor, every header label the old local pattern matched, a masked environment value that overlaps a key header, a secret environment value that holds an armored key among other text, and a token directly before a key. Key bodies in tests are short and obviously fake.

### D7. Shapes redacted today that will no longer be

The owner chose option A on 2026-12-22 (comment on olafkfreund/AIFactory#2351): ship from `a1a7707a`, narrow AIFactory's outcomes O1 and O4 to what the hub rule covers, and fix the rest in the hub first (olafkfreund/Factory#4039, open). `a1a7707a` is the only source, so what follows is accepted for this work.

Compared the same day: today's AIFactory task logger (local pattern, then the vendored `redact()`) against the planned one (D5), and the old `redact()` against the new one for every other caller, on random mixes of key markers, tokens, URL parts and secret environment values, all fake. With only key markers, or with whitespace between the pieces, the one loss is shape 1. The other losses need a key header written with no space against another secret. All shapes are malformed text:

| Shape | What stays readable | Who is affected |
|---|---|---|
| 1. A key block followed first by an END line with another label (a ` BLOCK` suffix counts) and later by its own | the text after the first END line | AIFactory task logger |
| 2. A URL password, a key header and `@host` run together with no space | the password, because the key rule takes the `@` that the URL rule needs | every `redact()` caller in AIFactory, PFactory and TFactory |
| 3. A token or header value shorter than its rule's minimum, directly followed by a key header | the short value; today the header characters make up the length | task logger; other `redact()` callers only for a PGP armor header |

**No key tool writes any of them, so no local rule is kept.** Private keys written on 2026-12-22 by `openssl` 3.6.2 (PKCS#1, PKCS#8, EC, traditional encrypted), `ssh-keygen` (OpenSSH 10.6: OpenSSH, PEM and PKCS8 formats) and `gpg` 2.4.9 (armored export of keys and subkeys) each open and close with the same label on their own lines, and every key body line that is removed today is still removed. The armored `gpg` export keeps its body today and loses it after the change. The test keys were discarded.

Not losses, because they are not redacted today either. An `ENCRYPTED PRIVATE KEY` block (`openssl` does write one) stays readable before and after; it is item 1 of #4039. An armored PGP key whose comment line itself contains a private-key END line (`gpg` writes whatever text `--comment` is given) is cut short there and the rest stays; today the armor body is not redacted at all. That is item 2 of #4039, and O2 of #2351 is worded for armor without such a line. Other key file formats (four-dash SSH2, PuTTY) are outside #4039 and this work.

#4039 covers the encrypted header, the mismatched footer (shape 1) and rule order (shapes 2 and 3).

## Alternatives rejected

- Copying only the changed functions: both drift gates compare bytes.
- Pinning hub `origin/main`: identical shared code, and it would move CFactory's already-current `factory_common` pin for nothing.
- A wider local pattern in AIFactory's task logger (the other fix #2351 offers): a second copy of the rule, which is how this gap arose.
- Writing a vendoring script: four one-time copies; the drift gates already verify the result.
- Changing the hub pattern first and re-vendoring from that commit (option B): it holds back the fixes for gaps that are open in running code today. It follows as #4039.
- Keeping AIFactory's old local pattern beside the hub rule: it would only cover shape 1, which no key tool writes, and the approved intent allows no second pattern.
- Having the task logger drop everything from any key header to the end of the value: it covers shape 1 but loses ordinary text after every complete key.

## Risks

- A portal test that asserts an old `gh` argument list, or a fake that lacks `reopen_issue`, could fail. A dry run on throwaway copies of the four `origin/dev` trees (2026-12-22) ran the GitHub, provider and redaction tests before and after the copy and saw no new failure. That was a selection, not the full suites; the full suites and CI decide.
- A call that used to follow the working directory's remote now goes to the configured repository. That is the fix; a deployment with a wrong configured repository would now show it.
- A key header with no footer is redacted to the end of the value, so a quoted header line loses the rest of that value (accepted by the owner for #2351).
- The shapes in D7 are no longer redacted, or (the encrypted header) still are not, until #4039 is fixed and re-vendored.
- Running portals keep the old behaviour until their next release. No deploy is part of this work.
- Reverting a portal pull request restores the weaker redaction.

## Open questions

None. The two that blocked approval (encrypted key header, mismatched END labels) were settled by the owner's option A; see D7.

## Verification

- O1: for each portal, a byte comparison of every `*.py` under each `factory_common` with the pinned commit, and the hub's `check_factory_github_drift.py` against the same commit.
- O2: on each portal's `dev` after merge, the factory-common and factory-github drift workflows and the repository tests are green.
- O3: the pins read from each `origin/dev` name the commit in D1; the manager closes #4023, #4024, #4027 and #4029 with those results. and comments on #4033 (closed, no checklist) that its re-vendor is done. `scripts/check_pin_freshness.py` is not used as evidence: it has no factory-github gate, and on 2026-12-22 it exits 2 because CFactory is missing from its factory-ui layout (unrelated, not changed here).
- AIFactory#2351 O1 (narrowed) and O2: the new tests in D6 fail before the change and pass after. O3: no private-key pattern remains in `task_logger/`. O4 (narrowed): the existing tests, the per-label test, the two rule-order tests and the environment-value test pass; D7 is the list of exceptions.
