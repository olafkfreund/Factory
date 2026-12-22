---
status: approved
approved_digest: 7d489c502fd5f3a9
spec_digest: 7134046c9102c7b2
issue: 4023
spec: spec/2026-12-22-4023-revendor-redact-gh-repo.md
coders:
  1: claude # independent: AIFactory's own repository, pull request and checks
  2: claude # independent: PFactory only
  3: claude # independent: TFactory only
  4: claude # independent: CFactory only
tiers:
  1: "heavy - secret redaction and the target of authenticated gh calls, plus removing AIFactory's own key patterns"
  2: "heavy - secret redaction and the target of authenticated gh calls"
  3: "heavy - secret redaction and the target of authenticated gh calls"
  4: "heavy - the target of authenticated gh calls"
reviewers:
  - codex # plan review: security-relevant copy across four repositories
  - codex (diff) # one per portal pull request; the owner's merge condition is a clean Codex diff review
files:
  - intent/2026-12-22-4023-revendor-redact-gh-repo.md
  - spec/2026-12-22-4023-revendor-redact-gh-repo.md
  - plan/2026-12-22-4023-revendor-redact-gh-repo.md
  - AIFactory/intent/2026-12-22-2351-transcript-private-key.md
  - AIFactory/spec/2026-12-22-2351-transcript-private-key.md
  - AIFactory/plan/2026-12-22-2351-transcript-private-key.md
  - AIFactory/apps/backend/factory_common/secrets.py
  - AIFactory/apps/backend/factory_common/.hub-sha
  - AIFactory/apps/web-server/factory_common/secrets.py
  - AIFactory/apps/web-server/factory_common/.hub-sha
  - AIFactory/apps/backend/runners/github/gh_client.py
  - AIFactory/apps/backend/runners/github/providers/github_provider.py
  - AIFactory/apps/backend/runners/github/providers/azure_devops_provider.py
  - AIFactory/apps/backend/runners/github/providers/gitlab_provider.py
  - AIFactory/apps/backend/runners/github/providers/http_github_provider.py
  - AIFactory/apps/backend/runners/github/providers/jira_provider.py
  - AIFactory/apps/backend/runners/github/providers/protocol.py
  - AIFactory/.github/workflows/factory-github-drift.yml
  - AIFactory/apps/backend/task_logger/transcript.py
  - AIFactory/apps/backend/task_logger/tool_input.py
  - AIFactory/apps/backend/task_logger/test_transcript.py
  - AIFactory/apps/backend/task_logger/test_tool_input.py
  - AIFactory/apps/web-server/tests/test_logsafe_vendored.py
  - PFactory/apps/web-server/factory_common/secrets.py
  - PFactory/apps/web-server/factory_common/.hub-sha
  - PFactory/apps/backend/runners/github/gh_client.py
  - PFactory/apps/backend/runners/github/providers/github_provider.py
  - PFactory/apps/backend/runners/github/providers/azure_devops_provider.py
  - PFactory/apps/backend/runners/github/providers/gitlab_provider.py
  - PFactory/apps/backend/runners/github/providers/http_github_provider.py
  - PFactory/apps/backend/runners/github/providers/jira_provider.py
  - PFactory/apps/backend/runners/github/providers/protocol.py
  - PFactory/.github/workflows/factory-github-drift.yml
  - PFactory/apps/web-server/tests/test_logsafe_vendored.py
  - TFactory/apps/web-server/factory_common/secrets.py
  - TFactory/apps/web-server/factory_common/.hub-sha
  - TFactory/apps/backend/runners/github/gh_client.py
  - TFactory/apps/backend/runners/github/providers/github_provider.py
  - TFactory/apps/backend/runners/github/providers/azure_devops_provider.py
  - TFactory/apps/backend/runners/github/providers/gitlab_provider.py
  - TFactory/apps/backend/runners/github/providers/http_github_provider.py
  - TFactory/apps/backend/runners/github/providers/jira_provider.py
  - TFactory/apps/backend/runners/github/providers/protocol.py
  - TFactory/.github/workflows/factory-github-drift.yml
  - TFactory/apps/web-server/tests/test_logsafe_vendored.py
  - CFactory/apps/backend/runners/github/gh_client.py
  - CFactory/apps/backend/runners/github/providers/github_provider.py
  - CFactory/.github/workflows/factory-github-drift.yml
dependencies:
  - AIFactory/apps/backend/factory_common/.hub-sha
  - AIFactory/apps/web-server/factory_common/.hub-sha
  - AIFactory/.github/workflows/factory-github-drift.yml
  - PFactory/apps/web-server/factory_common/.hub-sha
  - PFactory/.github/workflows/factory-github-drift.yml
  - TFactory/apps/web-server/factory_common/.hub-sha
  - TFactory/.github/workflows/factory-github-drift.yml
  - CFactory/.github/workflows/factory-github-drift.yml
---

# Plan: re-vendor the redaction and repository-targeting fixes into the portals

Covers #4023, #4024, #4027, #4029, the re-vendor item of #4033, and olafkfreund/AIFactory#2351. Entries in `files:` that start with a portal name are paths in that repository.

## Decisions carried from the spec

- **Source.** Hub commit `a1a7707a3ea397d5602a682bb7bbe7822e5ff583`. `shared/` and `scripts/` are identical on `origin/main` (`3b8aa364`, 2026-12-22), and CFactory's `factory_common` is already pinned there.
- **Shape.** One pull request per portal, base `dev`, byte copies only. Never edit, reformat or lint-fix a vendored file. Vendored `README.md` files are portal-owned and stay.
- **State on `origin/dev`** (AIFactory `b05efd16`, PFactory `8225e1f4`, TFactory `8769afc4`, CFactory `20e14571`; re-checked 2026-12-22): AIFactory's two `factory_common` copies are pinned `46b35a7f`, PFactory's and TFactory's `b9936d51`; only `secrets.py` differs. Their factory-github `HUB_SHA` is `479f2a5b` with seven files behind. CFactory's `factory_common` is current; its factory-github `HUB_SHA` is `d29ed565` with two files behind.
- **Behaviour.** URL credentials are masked whatever the scheme's case, long tokens are read once, private key bodies (cut keys and PGP armor included) are removed, and `gh` calls name the configured repository. `GHClient` leaves the arguments unchanged with none configured; `GitHubProvider` methods always pass `-R` with the repository they were built with. AIFactory, PFactory and TFactory also gain `reopen_issue` (#4008).
- **AIFactory task logger.** Its two local private-key patterns go; the vendored hub rule is the only one. `tool_input.py` runs it first, before `redact()`. `transcript.py` reads it, `_ANTHROPIC_KEY` and the secret environment values all from the original string and masks the union, then `redact()`: run one after another, each can damage what the next has to match. `_ANTHROPIC_KEY` stays (not a private-key pattern).
- **Settled (owner, option A, comment on olafkfreund/AIFactory#2351, 2026-12-22).** Ship from `a1a7707a`; AIFactory's O1 and O4 are narrowed to what the hub rule covers; the rest is olafkfreund/Factory#4039. Do not add a local pattern. `investigation_scrub.py` and `security_reviewer.py` are out of scope.
- **Given up, all malformed text no key tool writes** (spec D7): (1) after a mismatched END line before the block's own, the tail stays (AIFactory task logger); (2) a URL password, a key header and `@host` run together keep the password, for every `redact()` caller; (3) a token or header value under its rule's minimum, written against a key header, stays. An `ENCRYPTED PRIVATE KEY` block, and PGP armor whose comment holds an END line, are not redacted before or after.
- **Accepted.** A key header with no footer redacts to the end of the value.
- **Evidence already seen** (throwaway copies, not the portals' CI): the GitHub, provider and redaction tests gave the same results before and after the copy in all four, and `security_lint.py .` passed on the copied trees. Full suites were not run.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 every portal copy of `factory_common` and factory-github matches the hub at `a1a7707a` or later | the comparison in "Copy and compare" run on each `origin/dev` | post-merge |
| O2 both drift gates and the repository tests pass on each portal's `dev` | the drift and test workflows on the merge commit of each `dev` | post-merge |
| O3 the four issues can be closed with that evidence and a comment on #4033 records its re-vendor | pins read from each `origin/dev` plus the O1 and O2 results | post-merge |

## Copy and compare

For every step. Work in a fresh worktree off `origin/dev` under the session scratchpad (AIFactory: the existing worktree of branch `fix/2351-transcript-private-key`, if `git status` is clean). Guard every `cd` with `|| exit 1`. Run from inside the worktree, as a script so `exit` stops it. Each script is **Setup** followed by one of **Copy** or **Compare**, so Compare always reads the checkout it runs in.

Setup:

```bash
SHA=a1a7707a3ea397d5602a682bb7bbe7822e5ff583
WT=$(git rev-parse --show-toplevel) || exit 1
cd "$WT" || exit 1
HUB=$(mktemp -d) || exit 1   # empty directory for the hub tree; point TMPDIR at the session scratchpad
git -C /mnt/code/Source-home/GitHub/Factory fetch -q origin || exit 1
git -C /mnt/code/Source-home/GitHub/Factory archive "$SHA" shared scripts | tar -x -C "$HUB" || exit 1
```

Copy:

```bash
DIRS="..."         # factory_common directories to copy into; empty for CFactory
for d in $DIRS; do
  cp "$HUB"/shared/factory-common/factory_common/*.py "$d"/ || exit 1
  printf '%s\n' "$SHA" > "$d"/.hub-sha
done
(cd "$HUB"/shared/factory-github && find . -name '*.py' -exec cp --parents -t "$WT"/apps/backend/runners/github/ {} +) || exit 1
sed -i "s/HUB_SHA: \"[0-9a-f]\{40\}\"/HUB_SHA: \"$SHA\"/" .github/workflows/factory-github-drift.yml
```

Compare (stops at the first mismatch). It checks every `factory_common` copy in the repository, CFactory's too, whether or not this step copied it, and the module set as well as the bytes:

```bash
CANON="$HUB"/shared/factory-common/factory_common
ALL=$(git ls-files '*/factory_common/.hub-sha' | xargs -r -n1 dirname)
[ -n "$ALL" ] || exit 1
for d in $ALL; do
  [ "$(cat "$d"/.hub-sha)" = "$SHA" ] || exit 1
  [ "$(cd "$d" && ls -- *.py)" = "$(cd "$CANON" && ls -- *.py)" ] || exit 1
  for f in "$CANON"/*.py; do cmp "$f" "$d/${f##*/}" || exit 1; done
done
python3 "$HUB"/scripts/check_factory_github_drift.py --canonical "$HUB"/shared/factory-github --service "$WT"/apps/backend/runners/github || exit 1
grep -q "HUB_SHA: \"$SHA\"" .github/workflows/factory-github-drift.yml || exit 1
git status --short   # only this step's files
```

Run Compare again after committing, so a hook that rewrote a vendored file is caught.

Run the hub checker with plain `python3`: with `-I` it cannot import `gate_evidence`.

The CI drift checks each pull request must pass:

| Repository | factory_common | factory-github |
|---|---|---|
| AIFactory | `cq-factory-common-drift.yml` | `factory-github-drift.yml` |
| PFactory, TFactory | `factory-common-drift.yml` | `factory-github-drift.yml` |
| CFactory | `factory-common-drift.yml` (unchanged, stays green) | `factory-github-drift.yml` |

Traps for every step:

- `.hub-sha` and `HUB_SHA` must be a commit on hub `main`.
- Tests run with a temporary `HOME`, at most 6 workers per pytest run, `authlib<1.10`. Interpreter: `PY=/mnt/code/Source-home/GitHub/<Repo>/apps/backend/.venv/bin/python`, run from the worktree (no `pytest-xdist` there; run separate suites in parallel instead). Never install into a shared clone.
- A local failure counts as new only if the same command does not fail the same way on a clean `origin/dev` worktree; record pre-existing ones under Deviations. A matching baseline failure explains a local run only: it does not prove O2, which needs green workflows.
- A portal test that expects an old `gh` argument list or lacks `reopen_issue` on a fake: fix the test, never the vendored file, and record it as a deviation.
- If pre-commit fails only on `test_mcp_remote_session_key` (stale local `mcp` package), commit with `--no-verify` and record it.
- Merge `origin/dev` once before finishing. PR body writes `Refs olafkfreund/Factory#4023`, `#4024`, `#4027`, `#4029`, `#4033` each with the `olafkfreund/Factory` prefix, and no closing keyword. It ends with "🤖 Generated with [Claude Code](https://claude.com/claude-code)".
- Public repositories: fake values only in tests; general terms for weaknesses.

The uppercase-scheme test, called **T-URL** below:

```python
def test_uppercase_scheme_url_credential_is_redacted() -> None:
    assert redact("HTTPS://bot:not-a-real-pass@example.invalid/r.git") == (
        "HTTPS://bot:***REDACTED***@example.invalid/r.git"
    )
```

## Steps

1. AIFactory, one pull request (`DIRS="apps/backend/factory_common apps/web-server/factory_common"`). In this order:
   a. Add the tests. In `apps/web-server/tests/test_logsafe_vendored.py` add `from factory_common.secrets import redact` after the `logsafe` import, and T-URL. In `apps/backend/task_logger/test_transcript.py` add:

      ```python
      def test_uppercase_scheme_url_credential_is_redacted(tmp_path):
          transcript.start(tmp_path)
          url = "HTTPS://bot:not-a-real-pass@example.invalid/r.git"
          transcript.tool_start("Bash", {"cmd": url}, "id-1")
          assert "not-a-real-pass" not in transcript.written_files()[0].read_text()


      def test_cut_and_armored_private_keys_are_redacted(tmp_path):
          begin, end = "-----BEGIN ", "-----END "
          cut = f"{begin}RSA PRIVATE KEY-----\nfakebody"
          armor = (
              f"{begin}PGP PRIVATE KEY BLOCK-----\nfakebody\n{end}PGP PRIVATE KEY BLOCK-----"
          )
          glued = "sk-ant-" + "q" * 12 + cut
          transcript.start(tmp_path)
          transcript.tool_start("Read", {"cut": cut, "armor": armor, "glued": glued}, "id-1")
          assert "fakebody" not in transcript.written_files()[0].read_text()
      ```

      In `apps/backend/task_logger/test_tool_input.py` add:

      ```python
      def test_cut_and_armored_private_keys_are_scrubbed():
          begin, end = "-----BEGIN ", "-----END "
          cut = f"{begin}RSA PRIVATE KEY-----\nfakebody"
          armor = (
              f"{begin}PGP PRIVATE KEY BLOCK-----\nfakebody\n{end}PGP PRIVATE KEY BLOCK-----"
          )
          for text in (cut, armor):
              assert "fakebody" not in scrub(text)
              assert "fakebody" not in describe_tool_input({"command": text})


      def test_every_label_the_old_pattern_matched_is_still_scrubbed():
          for label in ("", "RSA ", "EC ", "OPENSSH ", "DSA ", "PGP "):
              pem = f"-----BEGIN {label}PRIVATE KEY-----\nfakebody\n-----END {label}PRIVATE KEY-----"
              assert scrub(f"a {pem} z") == "a ***REDACTED*** z"


      def test_a_token_next_to_a_key_cannot_unmask_it():
          pem = "-----BEGIN RSA PRIVATE KEY-----\nfakebody\n-----END RSA PRIVATE KEY-----"
          text = "sk-ant-" + "q" * 12 + pem
          assert "fakebody" not in scrub(text)
          assert "fakebody" not in describe_tool_input({"command": text})
      ```

      Also in `test_transcript.py`, the two guards for the masking order (they pass before the change and must still pass after):

      ```python
      def test_value_masking_cannot_unmask_a_private_key(tmp_path, monkeypatch):
          monkeypatch.setenv("CUSTOM_KEY_FOR_TEST", "PRIVATE KEY")
          pem = "-----BEGIN RSA PRIVATE KEY-----\nfakebody\n-----END RSA PRIVATE KEY-----"
          transcript.start(tmp_path)
          transcript.tool_start("Read", {"pem": pem}, "id-1")
          assert "fakebody" not in transcript.written_files()[0].read_text()


      def test_a_masked_value_holding_an_armored_key_is_masked_whole(tmp_path, monkeypatch):
          begin, end = "-----BEGIN ", "-----END "
          value = (
              f"before-not-real\n{begin}PGP PRIVATE KEY BLOCK-----\nfakebody\n"
              f"{end}PGP PRIVATE KEY BLOCK-----\nafter-not-real"
          )
          monkeypatch.setenv("CUSTOM_KEY_FOR_TEST", value)
          transcript.start(tmp_path)
          transcript.tool_start("Read", {"text": value}, "id-1")
          written = transcript.written_files()[0].read_text()
          assert "not-real" not in written and "fakebody" not in written
      ```

      Run them and keep the failing output (the URL, cut and armored tests fail before the copy; the per-label, token and two masking tests are guards and pass). To run the web-server file alone, set `PYTHONPATH=apps/backend` (its `conftest.py` imports backend modules).
   b. Copy and compare. Both `factory_common` copies move in the same commit.
   c. `apps/backend/task_logger/transcript.py`: import `SECRET_PATTERNS` beside `redact`, keep `import re`, and replace the `_PRIVATE_KEY = re.compile(...)` definition (lines 18-22) with:

      ```python
      # The hub's rule; no private-key pattern of our own.
      _PRIVATE_KEY = next(p.regex for p in SECRET_PATTERNS if p.name == "private-key-block")
      ```

      Add this above `_clean`, and make the `str` branch of `_clean` the single line `return redact(_mask_spans(value, secrets))` (it replaces the two `sub` calls, the `for secret in secrets` loop and the old `return`):

      ```python
      def _mask_spans(text: str, secrets: list[str]) -> str:
          """Mask keys and secret values, every match read from the original text.

          Masking one first can damage what another has to match.
          """
          patterns = [_PRIVATE_KEY, _ANTHROPIC_KEY]
          patterns += [re.compile(re.escape(secret)) for secret in secrets]
          out, end = [], 0
          for start, stop in sorted(m.span() for p in patterns for m in p.finditer(text)):
              if start >= end:
                  out += [text[end:start], "***REDACTED***"]
              end = max(end, stop)
          return "".join(out) + text[end:]
      ```

   d. `apps/backend/task_logger/tool_input.py`: import `SECRET_PATTERNS` beside `redact`, replace the `_PEM = re.compile(...)` definition (lines 10-14) with the same `_PRIVATE_KEY = next(...)` line as in 1c, under the comment `# The hub's rule, run first: other masking can damage a key's header.`, and delete `import re`. `scrub` becomes `return str(redact(_PRIVATE_KEY.sub("***REDACTED***", text)))` after its `None` check, docstring `"""Remove known secret shapes, private keys first."""`. Do not call `redact()` alone here.
   → verify by Compare; `grep -nE "PRIVATE KEY" apps/backend/task_logger/transcript.py apps/backend/task_logger/tool_input.py` finds nothing; `$PY -m pytest apps/backend -q -o asyncio_mode=auto`; `$PY -m pytest apps/web-server/tests -q -o asyncio_mode=auto`; `$PY -m pytest tests/ -m "not slow" -q`; the ruff and mypy `scripts/cq_ratchet.py` calls from `.github/workflows/cq-ratchet.yml` with `--base origin/dev`; `ruff format --check` on the edited files; `python3 security-lint/security_lint.py .`.
   Deps: none
   Traps: the two `factory_common` copies share one package name and must be at one SHA. AIFactory also has its own `intent/`, `spec/` and `plan/` for #2351, already on the branch; `Refs #2351`.
   Skills: none
2. PFactory (`DIRS="apps/web-server/factory_common"`). Add `from factory_common.secrets import redact  # noqa: E402` after the `logsafe` import and T-URL to `apps/web-server/tests/test_logsafe_vendored.py`; run it and keep the failure; then copy.
   → verify by Compare; `$PY -m pytest tests/ apps/web-server/tests/ -m "not slow" -q`; `$PY scripts/ratchet_lint.py --base origin/dev --package apps/backend --package apps/web-server --package scripts`; `python3 security-lint/security_lint.py .`.
   Deps: none
   Traps: none further.
   Skills: none
3. TFactory (`DIRS="apps/web-server/factory_common"`). The same test edit as step 2 in `apps/web-server/tests/test_logsafe_vendored.py`; run it and keep the failure; then copy.
   → verify by Compare; `$PY -m pytest apps/web-server/tests/ -m "not slow" -q`; `$PY -m pytest tests/ -m "not slow" -q`; `$PY scripts/ratchet_lint.py --base origin/dev --package apps/backend --package apps/web-server --package scripts`; `python3 security-lint/security_lint.py .`.
   Deps: none
   Traps: none further.
   Skills: none
4. CFactory (`DIRS=""`). Run Compare first and keep its failure (`gh_client.py` differs), then copy factory-github only. Do not touch `apps/backend/factory_common`.
   → verify by Compare; `PYTHONPATH=apps/backend $PY -m pytest -q`; `python3 security-lint/security_lint.py .`.
   Deps: none
   Traps: branch from `origin/dev`, not `main`.
   Skills: none

Each pull request then gets one read-only Codex diff review (this plan, `git diff origin/dev...HEAD`, the reviewer contract). Workers do not merge.

## Post-merge

1. Manager: for each portal, fetch, then run Compare on a clean checkout of `origin/dev` and confirm the drift and test workflows on the merge commit are green.
2. Manager: close #4023, #4024, #4027, #4029 and olafkfreund/AIFactory#2351 with that evidence, and comment on #4033 (closed, no checklist) that its re-vendor is done.
3. Manager: leave olafkfreund/Factory#4039 open (the follow-up for spec D7 and the encrypted header); when it is fixed it needs its own re-vendor.
4. No deploy. Running portals get the fixes with their next release.

## Tests

The per-step commands, with no new local failure against `origin/dev`, and each pull request's CI, green.

## Rollback

Revert the portal's pull request on `dev`: the files and their pins return together. This also restores the weaker redaction and working-directory targeting, so prefer a forward fix in the hub.

## Deviations

- TFactory (step 3), https://github.com/olafkfreund/TFactory/pull/1834, head `420005d9`: copied and compared as planned; T-URL failed before the copy and passes after it; all required checks passed. Committed with `--no-verify` (only `test_mcp_remote_session_key`, stale local `mcp`; the rest of the critical lane passed). Locally, web-server tests had the same 21 failures as a clean `origin/dev`; `tests/` was run in six parts, with nine failures also on clean `origin/dev` and one order-dependent failure that passes alone. Codex diff review not run by the implementer. (Recorded here because the Evidence section is covered by the approval digest.)

## Evidence

- 1: olafkfreund/AIFactory#2371, merged as `b720d732`. `git ls-tree` blob ids of every vendored `factory_common` and factory-github module on `origin/dev` against hub `a1a7707a` → identical, none missing
- 2: olafkfreund/PFactory#1228, merged as `4decaaa6`. `git ls-tree` blob ids of every vendored `factory_common` and factory-github module on `origin/dev` against hub `a1a7707a` → identical, none missing
- 3: olafkfreund/TFactory#1834, merged as `21fb6280`. `git ls-tree` blob ids of every vendored `factory_common` and factory-github module on `origin/dev` against hub `a1a7707a` → identical, none missing
- 4: olafkfreund/CFactory#663, merged as `d8a113cb`. `git ls-tree` blob ids of every vendored `factory_common` and factory-github module on `origin/dev` against hub `a1a7707a` → identical, none missing

The drift and test workflows on those merge commits are checked before the issues are closed (Post-merge 1 and 2).

Planning dry run (2026-12-22, throwaway copy of AIFactory `origin/dev`): step 1a's `task_logger` tests gave 3 failed, 16 passed before the change and 19 passed with the hub `secrets.py` and steps 1c and 1d applied.
The Setup, Copy and Compare scripts, run on throwaway copies of all four `origin/dev` trees: Compare failed before Copy and passed after it (12, 10, 10 and 3 files changed).

## Review triage

- codex r1: 5 findings
- codex r1 F1 [blocker] value masking before redact() can damage a key header and leave the body => fixed (step 1c runs the hub rule first; new guard test; reproduced on a throwaway copy)
- codex r1 F2 [blocker] crossed END labels leave a tail the old local rule removed (AIFactory O4) => fixed (spec/2026-12-22-4023-revendor-redact-gh-repo.md: owner option A, O4 narrowed, D7; #4039)
- codex r1 F3 [blocker] ENCRYPTED PRIVATE KEY header is not redacted (AIFactory O1) => fixed (spec/2026-12-22-4023-revendor-redact-gh-repo.md: owner option A, O1 narrowed, D7; #4039)
- codex r1 F4 [blocker] Compare skipped CFactory's factory_common and ignored extra modules => fixed (Compare checks every copy and the module set)
- codex r1 F5 local baseline failures must not count as proof of O2 => fixed (Copy and compare, traps; Tests)
- codex r2: 4 findings
- codex r2 F1 [blocker] redact() alone in scrub lets an earlier token rule consume a key header => fixed (step 1d runs the hub rule first; new guard test; reproduced on a throwaway copy)
- codex r2 F2 [blocker] crossed END labels, same as r1 F2; a drop-to-end rule is a third choice => fixed (spec/2026-12-22-4023-revendor-redact-gh-repo.md: owner option A; the drop-to-end rule is rejected there)
- codex r2 F3 [blocker] ENCRYPTED PRIVATE KEY header, same as r1 F3 => fixed (spec/2026-12-22-4023-revendor-redact-gh-repo.md: owner option A; #4039)
- codex r2 F4 Compare would not notice a deleted .hub-sha => rejected: the pins are rewritten, not deleted, by each step, and the changed-file list would show a deletion
- codex r3: 6 findings
- codex r3 F1 [blocker] hub rule run first stops the whole-value mask of an environment value holding an armored key among other text => fixed (step 1c masks the union of matches on the original string; new test; spec D5)
- codex r3 F2 [blocker] an armor comment holding an END line ends the match early (PGP O2) => fixed (not redacted today either; AIFactory O2 worded for it; spec D7; #4039 item 2)
- codex r3 F3 [blocker] the URL-password loss also occurs with a footer => fixed (spec D7 shape 2 reworded)
- codex r3 F4 [blocker] Compare used WT set only by the copy script => fixed (shared Setup block for Copy and Compare)
- codex r3 F5 [blocker] O3 asked to tick a checklist #4033 does not have => fixed (intent O3 asks for a comment; intent sent back to draft for re-approval)
- codex r3 F6 provider methods pass -R even with an empty repository => fixed (spec D4 and plan wording)
- codex r4: 2 findings
- codex r4 F1 [blocker] the companion plan's reference resolved to the older pushed plan => fixed (branch pushed; companion requires the approved copy)
- codex r4 F2 triage claimed an intent re-approval that had not happened => fixed (wording)
- codex r5: 0 findings
