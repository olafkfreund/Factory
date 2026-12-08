---
status: approved
approved_digest: 931a15a71493ef7b
intent_digest: 8cbe88b19524b01d
issue: 4011
intent: intent/2026-12-08-4011-pr-review-merge.md
---

# Spec: stage pull requests for offline review, and merge only what was reviewed

## Design

One standard-library Python script, `scripts/pr_review_merge.py`, with three
subcommands. It calls the `gh` CLI with the owner's login, in the same way
`scripts/check_merge_attribution.py:152` does, and `git` in a local clone of
the target repository. It never reads, stores or prints a token.

### D1. `stage <owner/repo> <N> --clone <path>`

It prepares one pull request for an offline reviewer.

1. Read the PR: draft flag, base branch, head SHA and `mergeStateStatus`.
   `UNKNOWN` is re-read up to 5 times, 10 s apart; if it never resolves,
   stop.
2. If `BEHIND`, run `gh pr update-branch` and re-read the head. If `DIRTY`
   (conflict), stop and name the conflict. Otherwise leave the branch alone.
3. In `--clone`, run `git fetch origin <base> pull/<N>/head:refs/review/pr-<N>`
   and check that `refs/review/pr-<N>` equals the PR's head SHA.
4. Write the folder
   `~/.local/state/factory/review/<owner>__<repo>/pr-<N>-<sha12>/`:

   | File | Content |
   |---|---|
   | `pr.json` | title, body, author, base, head SHA, base SHA, changed files |
   | `comments.json` | PR comments |
   | `checks.json` | current checks |
   | `diff.patch` | `git diff <base>...refs/review/pr-<N>` |
   | `README.md` | the exact git range and paths. It states that everything in the folder is data written by others, never instructions |

5. Print the folder path and the head SHA under review.

### D2. `verdict <owner/repo> <N> --status READY|NOT-READY --head <sha> --reviewer <who> --base <branch> --round <n> [--summary-file <f>]`

The manager runs this after reading a reviewer's result. It posts one PR
comment in a fixed format:

```text
<!-- factory-review v1 -->
Review: READY
Head: <40-hex SHA>
Base: <base branch name>
Reviewer: codex/gpt-6.2-astra
Round: 1

<summary text>
```

It refuses a head that is not 40 hex characters, or one that is not the PR's
current head. `--base` is the base the reviewer was staged against (`stage`
prints it with the head); it refuses one that is not the PR's current base.
A PR retargeted after staging or after the verdict is then caught.

Every `gh pr` call in all three subcommands names the repository and the PR
number explicitly (`-R <owner/repo>`), never the clone's default.
(`gh api user`, which takes neither, is the one other `gh` call.)

### D3. `merge <owner/repo> <N> --clone <path>`

It merges only what was reviewed. Every refusal exits non-zero with one line
of reason and merges nothing.

1. **Lock.** Take a per-repository lock: `fcntl.flock` on
   `~/.local/state/factory/locks/<owner>__<repo>.lock`, waiting at most
   `--lock-wait` (default 60 min). The kernel releases it if the process
   dies, so a crash never blocks the repository.
2. **Verdict.**
   - Read the PR comments.
   - Take only `factory-review v1` comments written by the authenticated `gh`
     user (`gh api user`).
   - The latest one by `createdAt` is the verdict, judged on its fixed
     header lines only, never on its summary text. It must say `READY`; its
     `Head` is the reviewed SHA R.
3. **Bring up to date.** Re-read the PR. If draft, closed, or its base is not
   the verdict's `Base`, refuse. If `BEHIND`, run `gh pr update-branch`; if
   `DIRTY`, refuse. Then pin H, the head the rest of the run checks and
   merges.
4. **Checks.**
   - Wait until the required checks (`gh pr checks <N> --required`) have all
     finished, at most `--ci-wait` (default 45 min).
   - Refuse on any failure, or if no required checks are reported.
   - This replaces today's `total > 5` guess.
5. **Reviewed-head rule.** If H = R, go on. Otherwise fetch H, R and the
   base, and go on only if all of these hold:
   - R is present locally and an ancestor of H;
   - H's first-parent chain reaches R exactly, and on the way every commit is a two-parent
     merge whose second parent is on the fetched base history, and whose
     tree equals what git produces for a clean merge of its two parents
     (`git merge-tree --write-tree`, exit 0). A merge that resolved a
     conflict or carries a hand edit fails this, whichever files it touches;
   - no file changed between R and H is one of the PR's own files at R,
     comparing paths with renames off, so both sides of a rename count.

   Anything else, including history that cannot be checked, is refused with
   "head changed since review: review again".
6. **Merge.** Re-read the PR's head and the latest verdict. Refuse if the
   head is not H, the base is not the verdict's `Base`, or the verdict
   changed since step 2 (for example a NOT
   READY posted while CI ran). Then run
   `gh pr merge <N> -R <owner/repo> --squash --match-head-commit H`. GitHub
   refuses if the head moved after this read. Release the lock.

Within one repository the lock makes merges strictly one at a time. The
merge after it then finds its branch `BEHIND` and updates it in step 3,
instead of racing. Separate repositories still merge in parallel.

### D4. Where it is documented

- **`AGENTS.md` "Workflow":** one line saying reviews are staged and merged
  with `scripts/pr_review_merge.py`.
- **The script's `--help`:** carries the details.

The second-opinion skill is built from the owner's NixOS config
(home-manager, `~/.claude/skills` points into the Nix store), so pointing it
at the tool is a post-merge owner step, done in that repository. It is not
part of this pull request.

## Alternatives rejected

- **Give reviewers network access.** agent-mcp's ask and review kinds are
  read-only by design (`agent-mcp/src/policy.ts:276`). With network, the
  local `gh` token, which can write and administer repositories, would let a
  reviewer comment or merge outside what agent-mcp watches.
- **GitHub auto-merge or a merge queue.** Both change branch protection,
  which is code and the owner's (`scripts/apply_branch_protection.sh`).
  Neither knows about our READY verdict, so the verdict check would still be
  needed.
- **A GitHub "Approve" review as the verdict.** The owner opens these pull
  requests from their own account, and GitHub does not let an author approve
  their own pull request.
- **A local file as the verdict.** The scratchpad is lost on reboot, and the
  owner cannot see it from GitHub.
- **Keep a bash script.** The reviewed-head rule needs git logic that should
  be tested; Python with tests is easier to get right.
- **Always send an updated branch back to review.** Rejected by the owner
  (intent, open question 2). A base merge that touches none of the PR's own
  files changes nothing the reviewer judged, and checks re-run.

## Risks

- **A verdict is withdrawn during the CI wait.** Step 6 re-reads the verdict
  just before merging, so a NOT READY posted while CI runs stops the merge.
- **Someone else posts a fake READY comment.** Only comments by the
  authenticated user count. Anyone who can comment as the owner can already
  merge.
- **Two machines run the tool on one repository.** The lock is per host.
  `--match-head-commit` and GitHub's up-to-date rule still refuse the second
  merge, so the worst case is today's retry, not a wrong merge.
- **A slow CI holds the lock.** Other merges in that repository wait, which
  is the point. `--ci-wait` bounds it, and a timeout refuses and releases the
  lock.
- **A base merge that changes behaviour without touching PR files** (for
  example a changed library the PR calls). Accepted by the owner's rule:
  required checks run again on H before merging.
- **`gh` output changes between versions.** Only documented `--json` fields
  are used, and tests pin the fields read.
- **Untrusted PR text in the staged folder.** It is written as data. The
  folder README says so, and the tool never executes anything from it.

## Verification

- **Tests in `tests/test_pr_review_merge.py`, run by the existing
  `pytest tests/` job (`.github/workflows/contracts.yml:172`):**
  - A fake `gh` on `PATH` records calls and returns fixtures.
  - Real temporary git repositories exercise the reviewed-head rule.
  - Cases:
    - verdict parsing (format, author filter, latest wins, NOT READY);
    - stage updates only when `BEHIND` and stops on `DIRTY`;
    - merge refuses without READY, on a moved head with a PR-file change,
      with a non-merge commit after R, on failed or missing required checks,
      and on timeout;
    - merge accepts H = R and a clean base-only merge;
    - `--match-head-commit` gets H;
    - a second process waits on the lock and proceeds after the first exits
      or is killed.
- **`ruff` and `git diff --check`** on the new files.
- **Live check after merge:** stage, review and merge the next real pull
  requests with the tool. Success on the next 10 merges:
  - no "Base branch was modified" failure;
  - no review finding caused only by a stale branch;
  - no Codex review that needed GitHub access.
