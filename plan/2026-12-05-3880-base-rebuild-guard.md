---
status: approved
approved_digest: 791f079887ebe2b3
spec_digest: 470cfc571f8e4558
issue: 3880
spec: spec/2026-12-05-3880-base-rebuild-guard.md
coders:        # this wave is Claude-only by owner decision; every step is independent of the manager's context
  1: claude    # independent: PFactory only, own check
  2: claude    # independent: PFactory only, own check
  3: claude    # independent: PFactory only, own check
  4: claude    # independent: TFactory only, own check
  5: claude    # independent: TFactory only, own check
  6: claude    # independent: TFactory only, own check
  7: claude    # independent: second TFactory branch, own check
  8: claude    # independent: two gh commands
  9: claude    # independent: Factory documents only
tiers:
  1: "standard — supply-chain file, three small edits, checked by a local base and image build"
  2: "standard — narrows merge automation by one pattern, checked in a shell"
  3: "standard — one new test with its own non-vacuity asserts"
  4: "standard — same as step 1 in TFactory"
  5: "standard — same as step 2 in TFactory"
  6: "heavy — release pipeline rewrites the Dockerfile; fully proven only by the post-merge run"
  7: "standard — same test as step 3; expected red until the pin PR merges"
  8: "light — two reversible gh commands, checked with gh pr view"
  9: "light — documents only"
reviewers:
  - codex  # plan review before approval (agent-team default)
  - codex  # diff review of P1, T1 and T2, fresh, under the reviewer contract (implementer is Claude)
files:
  - intent/2026-12-05-3880-base-rebuild-guard.md
  - spec/2026-12-05-3880-base-rebuild-guard.md
  - plan/2026-12-05-3880-base-rebuild-guard.md
  - PFactory:docker/base.Dockerfile
  - PFactory:.github/workflows/dependabot-digest-automerge.yml
  - PFactory:tests/test_security_refresh.py
  - TFactory:docker/base.Dockerfile
  - TFactory:.github/workflows/dependabot-digest-automerge.yml
  - TFactory:.github/workflows/base-image.yml
  - TFactory:tests/test_security_refresh.py
  - TFactory:Dockerfile   # changed only by the base workflow's pin PR after merge, never by hand
dependencies:
  - PFactory:docker/base.Dockerfile   # Chainguard base digest goes back to 96cb9c15…; two apk floors added
  - TFactory:docker/base.Dockerfile   # same
---

# Plan: the GHCR base images rebuild again, and stay the only place that talks to Chainguard

Everything needed is on this page. Code changes are in TFactory and
PFactory (default branch `dev`); Factory gets only the three documents.

## Decisions carried from the spec

- **Hold Python 3.14.** `docker/base.Dockerfile:2` in both repos goes back
  to Chainguard digest
  `sha256:96cb9c155159daf6b21e70555f244081909ff161c5589112ddf308624c1a1c77`.
  The digest on `dev` (`b73b9e61…`) ships Python 3.15, and the application
  image does not build on 3.15 (`real_ladybug` has no cp315 wheel;
  `cmake: not found`). The `python-3.14` floors and the `py3.14-pip`
  removal are **not** touched. Moving to 3.15 is Factory#4000.
- **OpenSSL 4.0 floors** `openssl-4.0-libcrypto>=4.0.4-r0` and
  `openssl-4.0-libssl>=4.0.4-r0` go into both bases
  (CVE-2026-107494, CVE-2026-124709).
- **Base bumps wait for a person.** The auto-merge pattern stops matching
  `base.Dockerfile` in both repos; auto-merge is switched off on
  TFactory#1695 and PFactory#1151. They are not merged or closed.
- **TFactory `Dockerfile:87`** (`RUN apk add … openssl-4.0 …`) is removed
  by the base workflow in its pin PR, not by hand.
- **Guard test** in `tests/test_security_refresh.py` in both repos, the
  same text in both: no `apk add|upgrade|del` and no `FROM … cgr.dev/` in
  the root `Dockerfile`, comments dropped, continued lines joined. In
  TFactory it goes in a second, draft PR that is red until the pin PR is
  merged.
- Three PRs: **P1** (PFactory, steps 1-3), **T1** (TFactory, steps 4-6),
  **T2** (TFactory, step 7, draft). Agents merge nothing.

## Before the steps

Worktrees, one per branch, under the team scratchpad
(`S=/tmp/claude-1000/-mnt-code-Source-home-GitHub-Factory/a8afbb2b-e30d-47c2-84f4-408a17c77957/scratchpad/teams/Factory-3880`).
Create each only if missing, one command per call, never `git stash`,
never `git worktree prune`, never edit the main clones:

```
git -C /mnt/code/Source-home/GitHub/PFactory fetch -q origin dev
git -C /mnt/code/Source-home/GitHub/PFactory worktree add -b fix/3880-base-rebuild $S/pf origin/dev
git -C /mnt/code/Source-home/GitHub/TFactory fetch -q origin dev
git -C /mnt/code/Source-home/GitHub/TFactory worktree add -b fix/3880-base-rebuild $S/tf origin/dev
git -C /mnt/code/Source-home/GitHub/TFactory worktree add -b test/3880-dockerfile-guard $S/tf-guard origin/dev
```

One implementer owns each branch and does its steps in order, one commit
per step: steps 1-3 (`$S/pf`), steps 4-6 (`$S/tf`), step 7
(`$S/tf-guard`). Nobody else stages or commits in that worktree. Steps 8
and 9 belong to the lead.

Traps for every step:

- Guard every `cd`: `cd $S/pf || exit 1`. A failed `cd` followed by `;`
  has committed into a main clone before.
- Line numbers below are for `origin/dev` on 2026-12-05 (TFactory after
  #1738, PFactory after #1129). If they have moved, find the quoted text.
- If a pre-commit hook needs `apps/backend/.venv`, symlink it from the main
  clone (`ln -sfn /mnt/code/Source-home/GitHub/<Repo>/apps/backend/.venv $S/<wt>/apps/backend/.venv`).
  Never skip hooks.
- Commit trailers, exact:
  `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>` and
  `Claude-Session: https://claude.ai/code/session_01WtDyDqabJ8SR4gD3ubwYx1`.
- PRs target `dev`. `gh pr checks --watch` needs `--interval 60`.
- Pull-request CI does not build `docker/base.Dockerfile`. The local
  builds below are the only evidence before merge: paste their last lines
  into the PR description.
- Other teams are editing these repos now. Touch only the files listed.

## Steps

1. PFactory `docker/base.Dockerfile` (worktree `$S/pf`):
   - line 2: replace `sha256:b73b9e61fa9e0c6ec59c68ee2db1a08a4a61b969dbe03a39c309033749ef7f78`
     with `sha256:96cb9c155159daf6b21e70555f244081909ff161c5589112ddf308624c1a1c77`.
     Above the `FROM`, add a comment of at most three lines: held on the
     last Python 3.14 digest because the application does not build on
     3.15 (`real_ladybug`), see Factory#4000; the `python-3.14` floors
     below fail the build if the image changes minor.
   - after line 79 (`"libssl3>=3.6.3-r5" \`) add, same indentation:
     `"openssl-4.0-libcrypto>=4.0.4-r0" \` and `"openssl-4.0-libssl>=4.0.4-r0" \`.
   - in the floor list comment, after the `libssl3 / libcrypto3` entry
     (lines 31-33), add one entry: `openssl-4.0-libcrypto / -libssl 4.0.3-r2 —
     CVE-2026-107494 and CVE-2026-124709, fixed in 4.0.4-r0. Named together: same origin.`
   - Do not touch lines 91-94 (`python-3.14…` floors) or 107-108 (`py3.14-pip`).

   → verify:
   `docker build -f docker/base.Dockerfile --target runtime -t pfactory-base:probe .`
   exits 0, then
   `docker run --rm --entrypoint sh pfactory-base:probe -c 'python --version; apk info -e py3.14-pip; apk info -v | grep openssl-4.0'`
   prints `Python 3.14.x`, no `py3.14-pip`, and both `openssl-4.0-*` at
   `4.0.4-r0` or later. Then the application on it: copy the tree
   (`git archive HEAD | tar -x -C <scratch dir>`), in the copy run
   `sed -i -E 's|^FROM ghcr.io/olafkfreund/pfactory-base:[^ ]+ AS runtime$|FROM pfactory-base:probe AS runtime|' Dockerfile`
   and `docker build -t pfactory:probe .`; it exits 0.
   Deps: none
   Traps: the build pulls from `cgr.dev` and `apk.cgr.dev`; a 5xx there is
   an upstream outage, not a failure of the change: retry once, then
   report blocked. A floor above the newest index version fails the build
   outright. Do not push any image. Red check, from the main clone's
   objects without touching its tree:
   `git show origin/dev:docker/base.Dockerfile | docker build --target runtime -`
   fails with `unable to select packages`.

2. PFactory `.github/workflows/dependabot-digest-automerge.yml:50`: change
   `grep -qvE '(^|/)(Dockerfile[^/]*|[^/]+\.Dockerfile)$'` to
   `grep -qvE '(^|/)Dockerfile[^/]*$'`. In the header comment (lines
   1-16) add two lines: bumps of `docker/base.Dockerfile` are left for a
   person because no required check builds that file (Factory#3880,
   Factory#4000).
   → verify:
   `p='(^|/)Dockerfile[^/]*$'; for f in Dockerfile docker/base.Dockerfile; do printf '%s\n' "$f" | grep -qvE "$p" && echo "no auto-merge: $f" || echo "auto-merge: $f"; done`
   prints `auto-merge: Dockerfile` and `no auto-merge: docker/base.Dockerfile`;
   `actionlint .github/workflows/dependabot-digest-automerge.yml` is clean.
   Deps: none
   Traps: change the pattern only. The `disarm` job and the actor checks
   stay as they are.

3. PFactory `tests/test_security_refresh.py`: append at the end of the file

   ```python
   # --- application image (Factory#3880) ------------------------------------
   # Release builds must not pull from Chainguard. Wolfi packages are installed
   # in docker/base.Dockerfile; the root Dockerfile starts from the GHCR base.
   _PACKAGE_INDEX = re.compile(
       r"\bapk\s+(?:add|upgrade|del)\b|^\s*FROM\s+(?:--\S+\s+)*cgr\.dev/",
       re.M | re.I,
   )


   def _instructions(dockerfile: str) -> str:
       """The Dockerfile without comment lines, continuations joined."""
       lines = [ln for ln in dockerfile.splitlines() if not ln.lstrip().startswith("#")]
       return re.sub(r"\\[ \t]*\n", " ", "\n".join(lines))


   def test_the_application_dockerfile_does_not_touch_the_package_index():
       # Not vacuous: the pattern matches each form, and the scan read a real file.
       for bad in (
           "RUN apk add --no-cache curl\n",
           "RUN apk \\\n    # why\n    add curl\n",
           "RUN apk upgrade\n",
           "RUN apk del pip\n",
           "FROM cgr.dev/chainguard/python:latest-dev AS runtime\n",
           "FROM --platform=$BUILDPLATFORM cgr.dev/chainguard/python AS runtime\n",
       ):
           assert _PACKAGE_INDEX.search(_instructions(bad)), bad
       assert not _PACKAGE_INDEX.search(_instructions("# RUN apk add curl\n"))
       text = _instructions((_ROOT / "Dockerfile").read_text())
       assert re.search(r"^FROM \S+ AS runtime$", text, re.M)

       hits = [m.group(0).strip() for m in _PACKAGE_INDEX.finditer(text)]
       assert not hits, (
           f"root Dockerfile touches the Chainguard package index: {hits}. "
           "Install packages in docker/base.Dockerfile (Factory#3880)."
       )
   ```

   → verify: `apps/backend/.venv/bin/pytest tests/test_security_refresh.py -q`
   passes; `grep -nE 'apk (add|upgrade|del)|^FROM cgr\.dev' Dockerfile` is
   empty. Red check: in a scratch copy of the tree, append
   `RUN apk add --no-cache curl` to `Dockerfile` and run the same pytest
   command there; the new test fails and names `apk add`. Run
   `ruff format` and `ruff check` on the file with the repo's own config
   (PFactory's line length is 100, so `ruff format` may rejoin lines of
   the block above: keep what it produces). Only when steps 1, 2 and 3
   are committed and their checks pass: push, and open **P1** against
   `dev` titled
   `fix(image): runtime base builds again on Python 3.14; guard the root Dockerfile (Factory#3880)`.
   Deps: 1 and 2 before the push (same branch)
   Traps: comments must be dropped: PFactory `Dockerfile` lines 17, 67,
   69, 236 and 279 mention `cgr.dev` and `apk`. Do not reuse or add a
   module-level `_COMMENT`: the test brings `_instructions`. The file is
   under a ruff and mypy ratchet on changed files (`ratchet ruff + mypy`
   is a required check).

4. TFactory `docker/base.Dockerfile` (worktree `$S/tf`): the same three
   edits as step 1. Line 2 digest; the two floors after line 81
   (`"libssl3>=3.6.3-r5" \`); the comment entry after lines 46-48. In the
   new comment above `FROM`, keep TFactory's existing line 1. Do not touch
   lines 94-97 or 105-106.
   → verify: as step 1 with `tfactory-base:probe` and
   `ghcr.io/olafkfreund/tfactory-base`. For the application build the
   scratch copy also drops line 87:
   `sed -i -E "/^RUN apk add --no-cache 'openssl-4.0-libcrypto/d" Dockerfile`.
   Deps: none
   Traps: as step 1. TFactory's base keeps its `apk upgrade` layer and
   `SECURITY_REFRESH` arg (lines 18-20); `tests/test_security_refresh.py`
   depends on them.

5. TFactory `.github/workflows/dependabot-digest-automerge.yml:50`: change
   `grep -qvE '(^|/)(Dockerfile[^/]*|base\.Dockerfile)$'` to
   `grep -qvE '(^|/)Dockerfile[^/]*$'`, with the same two comment lines as
   step 2.
   → verify: as step 2, and also
   `printf 'docker/tfactory-runner-nix/Dockerfile\n' | grep -qvE "$p" || echo auto-merge`
   prints `auto-merge` (runner images keep it).
   Deps: none
   Traps: as step 2.

6. TFactory `.github/workflows/base-image.yml`: in the `python3 - <<'PY'`
   block of step `Rewrite application base pin`, between the
   `content.replace(...)` call that ends on line 97 and the
   `if any(command in content …` check on line 98, insert (10 spaces of
   indentation, like its neighbours):

   ```python
   # TFactory#1738 patched OpenSSL in the application image until a base
   # with the floors was pinned. This is that pin: drop the line (Factory#3880).
   content = re.sub(
       r"^RUN apk add --no-cache 'openssl-4\.0-libcrypto>=4\.0\.4-r0' 'openssl-4\.0-libssl>=4\.0\.4-r0'\n",
       '',
       content,
       flags=re.MULTILINE,
   )
   ```

   → verify: `actionlint .github/workflows/base-image.yml` is clean. Then
   run the block for real on a scratch copy:
   `git archive HEAD | tar -x -C <scratch dir>`, in it extract the lines
   between `python3 - <<'PY'` and the closing `PY`, strip the 10 leading
   spaces, and run them with
   `TAG=runtime-test DIGEST=sha256:$(printf 'a%.0s' $(seq 64)) python3 <file>`.
   It exits 0;
   `grep -nE 'apk (add|upgrade|del)|^FROM cgr\.dev' Dockerfile` is empty;
   `grep -n '^FROM ghcr.io/olafkfreund/tfactory-base:runtime-test@sha256:a' Dockerfile`
   finds one line; `git diff --stat` in the copy (or `diff` against the
   original) shows only those two changes. Red check: the same run with
   the block from `origin/dev` exits with
   `Main Dockerfile still contains a Chainguard package-index operation`.
   Second red check: in another scratch copy change both floors on
   `Dockerfile:87` to `4.0.5-r0`; the new block must also exit with that
   message, because the pattern matches today's line only and a raised
   floor has to reach the base first. Only when steps 4, 5 and 6 are
   committed and their checks pass: push, and open **T1** against `dev`
   titled `fix(image): runtime base builds again on Python 3.14 (Factory#3880)`.
   Deps: 4 and 5 before the push (same branch)
   Traps: the block is inside a YAML `run: |` scalar and a quoted heredoc:
   keep the indentation, and do not use `${{ }}` in it. Do not edit
   `Dockerfile` in T1: with the base pinned today (`runtime-20261124-fa46950`,
   OpenSSL 4.0.3) the Trivy gate fails without line 87. The workflow runs
   only on `dev` (`if: github.ref == 'refs/heads/dev'`), so nothing runs it
   on the PR.

7. TFactory `tests/test_security_refresh.py` (worktree `$S/tf-guard`,
   branch `test/3880-dockerfile-guard`): append the block from step 3,
   unchanged. Run `ruff format` on the file (TFactory's line length is 88,
   which the block already fits).
   → verify: `apps/backend/.venv/bin/pytest tests/test_security_refresh.py -q`
   shows exactly one failure, the new test, naming `apk add`. On a scratch
   copy without `Dockerfile:87` the whole file passes. Push and open
   **T2** as a draft (`gh pr create --draft --base dev`) titled
   `test(image): the root Dockerfile must not touch the package index (Factory#3880)`.
   Its description says: red by design until the base pin PR that follows
   T1 is merged; then update from `dev` and mark ready.
   Deps: none to open; 6 and the post-merge steps to turn green
   Traps: do not make it green by deleting `Dockerfile:87` here, and do
   not add `xfail` or `skip`.

8. Switch auto-merge off on the two armed Dependabot bumps:
   `gh pr merge --disable-auto 1695 -R olafkfreund/TFactory` and
   `gh pr merge --disable-auto 1151 -R olafkfreund/PFactory`. Comment on
   each with one line: the 3.15 image cannot be used until Factory#4000;
   see Factory#3880.
   → verify: `gh pr view <n> -R <repo> --json autoMergeRequest,state`
   shows `autoMergeRequest: null` and `state: OPEN` for both.
   Deps: none
   Traps: do not merge, close or rebase them (`@dependabot` commands
   included). Undo with `gh pr merge --auto --squash <n>`. Until P1 and
   T1 are merged the old workflow arms a bump again on every Dependabot
   `synchronize`: run the verify command again as the last thing before
   step 9, and see Post-merge 1.

9. Factory (worktree `$S/wt`, branch `fix/3880-base-rebuild-guard`): fill
   `## Evidence` and `## Review triage` below with the results of steps
   1-8 and the diff review, commit, and open the Factory PR against `main`
   linking the intent, spec and plan and the three PRs. Say who did which
   step.
   → verify: `python3 -I scripts/check_artifact_approvals.py --slug 2026-12-05-3880-base-rebuild-guard`
   passes.
   Deps: 1-8
   Traps: only the record sections (`## Deviations`, `## Evidence`,
   `## Review triage`) may change after approval.

## Post-merge

Owner or coordinator, in this order. No agent merges.

1. Before and after merging P1 and T1, check that the two Dependabot
   bumps are open and not armed:
   `gh pr view 1695 -R olafkfreund/TFactory --json autoMergeRequest,state`
   and `gh pr view 1151 -R olafkfreund/PFactory --json autoMergeRequest,state`.
   If one is armed, `gh pr merge --disable-auto <n> -R <repo>`. Once P1
   and T1 are on `dev` the workflow no longer arms them.
2. Merge P1. The `Runtime base image` run on PFactory `dev` goes green and
   opens `chore(deps): pin PFactory runtime base …`. Merge it when its CI
   is green.
3. Merge T1. The same in TFactory; its pin PR also deletes `Dockerfile:87`.
   Check that in the diff, then merge it when CI is green.
4. Update T2 from `dev`, mark it ready, merge when green.
5. If a pin PR fails Trivy, add the floor it names to
   `docker/base.Dockerfile` in a new PR. Releases keep building from the
   last pinned base meanwhile.
6. Leave TFactory#1695 and PFactory#1151 open until Factory#4000.

## Tests

- PFactory: `apps/backend/.venv/bin/pytest tests/test_security_refresh.py -q` → all pass.
- TFactory T1: the same → all pass (no test added).
- TFactory T2: the same → one failure, the new test, until the pin PR is merged.
- Both: `docker build -f docker/base.Dockerfile --target runtime .` → exit 0,
  and the application `Dockerfile` builds on the result.
- Both: `actionlint` on each changed workflow → clean.

## Rollback

Revert the PR in question; each is self-contained. Reverting P1 or T1
returns the base workflow to its failing state and changes no release
build. A pin PR is reverted like any digest bump: the `Dockerfile` goes
back to the previous base, and in TFactory line 87 comes back with it.
Auto-merge on the Dependabot PRs: `gh pr merge --auto --squash <n>`.

## Draft review

Codex plan review, 2026-12-05, `codex exec --sandbox read-only`, one
round. Verdict on the first draft: NOT READY, four findings, all
confirmed and all fixed in this text. No second round was run.

| # | Finding | Status | What changed |
| - | ------- | ------ | ------------ |
| 1 | High. The step 6 pattern matched any version, so it would delete a line whose floor had been raised above what the base carries. | confirmed | Step 6 matches today's line exactly, versions included; a second red check covers a raised floor. Spec D4 says the same. |
| 2 | High. The guard missed `FROM --platform=… cgr.dev/…` and an `apk add` split over a continued line. | confirmed | Step 3 joins continued lines, allows flags before the image, and asserts each form. Spec D5 was revised and approved again. |
| 3 | Medium. Steps 3 and 6 opened a PR with `Deps: none` while sharing a branch with two other steps. | confirmed | One owner per branch, steps in order, push only after all three; Deps lines corrected. |
| 4 | Medium. The current workflow arms a Dependabot bump again on `synchronize`, after step 8. | confirmed | Step 8 is checked again before step 9; Post-merge 1 checks before and after the merges. |

The review also confirmed, from git objects: the current and previous
digests on `docker/base.Dockerfile:2` in both repos; that the new
auto-merge pattern accepts root and runner Dockerfiles and rejects the
base; `actionlint` clean on the three workflows as proposed; and the
step 6 behaviour on TFactory's `Dockerfile`. It noted that the first
draft's test block failed `ruff format --check`; the block above is
formatted at line length 88.

Not verified by the review (no Docker or GitHub access in its sandbox):
image contents, build results, Trivy, live PR state, required checks.
The Evidence section has the designer's Docker measurements.

## Deviations

- P1 gained one comment-only commit (`docker/base.Dockerfile:72`, stale auto-merge note) after the diff review. No other deviation.
- Evidence and Review triage are inside the approved digest (only this section is excluded), so the plan was re-approved after they were filled.
- 2026-12-08, owner decision ("mirror TFactory"): PFactory#1164 added `RUN apk add 'openssl-4.0-libcrypto>=4.0.4-r0' 'openssl-4.0-libssl>=4.0.4-r0'` to PFactory's root Dockerfile after P1 was written, so P1's guard test went red after `dev` was merged in (a73ce4c6). Deleting the line in P1 would drop the OpenSSL floor from releases built before the new base is pinned. As in TFactory (steps 6-7): PFactory's `base-image.yml` pin step now deletes that exact line (3be5543e), and the guard test moved from P1 to draft PFactory#1172, which merges after the pin PR. Post-merge for PFactory therefore matches TFactory's 2-4: merge P1, check the pin PR deletes the line, merge it, then update, ready and merge #1172. The merge of `dev` into P1 conflicted only in a base.Dockerfile comment; a local base build after it exited 0 (Python 3.14.10, openssl-4.0 4.0.4-r0).
- 2026-12-08: TFactory post-merge 1-4 done by the coordinator: T1 (#1753), pin PR #1757 (deletes `Dockerfile:87`), T2 (#1754) merged; TFactory#1695 and PFactory#1151 still open and not armed.
- 2026-12-08: PFactory post-merge done by the coordinator: P1 (#1167), pin PR #1173 (deletes the OpenSSL apk line), guard test #1172 merged; the base-image runs on `dev` are green in both repos. TFactory#1695, PFactory#1151 (and AIFactory#2232, same Chainguard bump) stay open until Factory#4000.

## Evidence

Designer's measurements, 2026-12-05, on scratch copies of `origin/dev`
(not the implementers' evidence; steps 1-8 add their own):

- base on `dev`: `docker build --target runtime -` → `ERROR: unable to select packages: python-3.14-3.14.10_git20261202-r0: conflicts: python-3.15-3.15.2_git20261120-r0`, both repos
- base on digest `96cb9c15…` with the OpenSSL floors → builds, `Python 3.14.10`, `openssl-4.0-libcrypto-4.0.4-r0`, both repos
- application image on a 3.15 base → `ERROR: Failed building wheel for real_ladybug` (`cmake: not found`), both repos
- application image on the 3.14 probe base (TFactory without `Dockerfile:87`) → builds, both repos
- step 6 block on a scratch copy of TFactory: `origin/dev` version → `Main Dockerfile still contains a Chainguard package-index operation`; with the insert → exit 0, diff is the `FROM` line and line 87 only
- implementers' runs: PFactory PR olafkfreund/PFactory#1167, TFactory PRs olafkfreund/TFactory#1753 (T1) and #1754 (T2, draft); base build exit 0, `Python 3.14.10`, no `py3.14-pip`, `openssl-4.0-libcrypto/-libssl 4.0.4-r0`, application image builds on the probe base in both repos; `origin/dev` base fails `unable to select packages`; pytest tests/test_security_refresh.py: PFactory 6 passed, T1 6 passed, T2 one failure (the new test) by design; actionlint clean; ruff clean; step 6 block on a scratch copy exit 0, raised floor exits with the package-index error
- step 8: `gh pr view` shows `autoMergeRequest: null`, `state: OPEN` for TFactory#1695 and PFactory#1151 (comments added)
- step 3 test on the `origin/dev` Dockerfiles → TFactory fails with `['apk add']`, PFactory passes

## Review triage

Codex diff review, 2026-12-05, one round per repo (P1: PFactory, T1: TFactory).

- P1 medium, CONFIRMED: the guard misses exec-form `RUN ["apk", "add", ...]`. Not fixed: no Dockerfile here uses exec form for apk; the spec D5 scope is the shell form. Noted for a later hardening.
- P1 low, CONFIRMED: `docker/base.Dockerfile:72` still said green bumps auto-merge. Fixed in P1 (extra commit, comment only).
- T1: steps 4-6 CONFIRMED (digest, floors, pattern, step 6 block incl. raised-floor red check). One UNVERIFIED: the sandbox had no Docker access; the builds are in Evidence below.
