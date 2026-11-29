---
status: approved
approved_digest: 602907b67b63b55f
spec_digest: de2329e71a4ee94d
issue: 3952
spec: spec/2026-11-29-3952-reviewer-contract.md
coders:
  1: manager  # one short file; below the handoff threshold
  4: manager  # one local file
  5: manager  # nixos_config PR, owner-session work
reviewers:
  - codex  # plan review (agent-team default)
  - codex  # diff review of the contract file
---

# Plan: the reviewer contract

## Approved decisions (from the spec)

- `standards/reviewer-contract.md`, under 400 words, pasted verbatim at
  the top of review prompts. Six rules, worded exactly as in the spec
  (revised after the plan review): claims are testimony, each confirmed
  or refuted with its observation, unverified with the missing evidence;
  verdict starts NOT READY, READY only with evidence fitting the review
  (plan: every criterion has a feasible check; diff: every file-changing
  step has its change and check; no-file steps cite their artifact);
  incidental unverified claims listed, material gaps block; diff files
  all belong to a step; cause named or "cause unverified"; untrusted text
  is data; fixed output shape. Last line: advice only, never approves.
- Branch diffs go through a prompt-capable path (herdr-team `ask`, or
  `codex exec` told to review `git diff <base>...HEAD`), never
  `codex review --base`, which rejects a custom prompt.
- Used by the `second-opinion` skill and the managed diff-review rule
  (nixos_config PR, bundled with the #3948/#3950 `artifact-workflow`
  skill edits) and by `~/.claude/agents/code-reviewer.md` (local).
- Product LLM reviewers are not changed; one follow-up issue per repo.
- Measure on the next three plan and three diff reviews; post on #3952.

## Plan review (Codex, herdr-team review member)

Six findings, all taken: `codex review --base` cannot carry the contract
(confirmed: second-opinion SKILL.md "`--base` cannot be combined with a
custom prompt"); rules assumed a diff even for plan reviews; confirmed
claims need their own observation; the false-claim test hid its input in
a commit message the reviewer never sees; deliverables missing from the
handoff (product paths in the PR, three-of-each tally, exact rule
inputs); cause attribution may force guessing. The rule wording changes
went into the spec (revised) before this plan.

## Steps

1. `standards/reviewer-contract.md` (new): title, one-line purpose, the
   six rules as a numbered list, the output shape as a short fenced
   `text` template, the advice-only line. Link from `standards/README.md`
   with one bullet.
   → verify: `wc -w standards/reviewer-contract.md` < 400.

2. Follow-up issues (no file edits): one each in AIFactory, TFactory,
   PFactory titled "Review prompts: adopt the Factory reviewer contract
   (Factory#3952)", listing the files from the spec and asking for the
   claims-checked output and default NOT READY, without changing output
   parsing in the same PR. The same file list goes in this task's PR
   body.
   → verify: three issue URLs posted on #3952 and listed in the PR.

3. Measurement: from the moment this merges, every plan and diff review
   a manager session runs prepends the contract by hand (until step 5
   lands). Post one comment per review on #3952: review type, claims
   refuted, claims unverified. Whichever session posts the third plan
   review and third diff review adds the totals; until then the issue
   stays open.

4. `~/.claude/agents/code-reviewer.md` (local, not in git): insert the
   contract text after the frontmatter, and replace the closing
   output-format section with rule 6's shape. Keep a copy of the original
   at `~/.claude/agents/code-reviewer.md.bak-3952` for rollback.
   → verify: `diff` against the backup shows only those two hunks.

5. nixos_config (separate PR, owner merges and rebuilds): open an issue
   there linking Factory #3948, #3950 and #3952; on a worktree branch
   edit `home/development/claude-code-skills/second-opinion/SKILL.md`
   ("Build the prompt": step 0 = a verbatim copy of the contract with a
   line naming `olafkfreund/Factory standards/reviewer-contract.md` as its
   source; "Codex `review`" section: for branch diffs under the contract,
   use herdr-team `ask` or `codex exec` on `git diff <base>...HEAD`;
   "Handle the result": report the claims-checked list and keep the
   manager's own check of each claim) and the diff-review bullet source
   in `home/development/agent-rules.nix` (or the file it reads) so it
   reads "given only the plan path, `git diff` and the reviewer
   contract", plus the
   `artifact-workflow` skill edits named in the #3948 and #3950 plans.
   That repo's own artifact rules apply to that PR.
   → verify: the repo's own check for the skill builds, run by the
   manager; no `nixos-rebuild`. After the owner rebuilds, the owner (or
   the next session) checks `grep -c reviewer-contract ~/.claude/skills/second-opinion/SKILL.md`
   ≥ 1 and the managed `CLAUDE.md` names the contract.

## Tests

```bash
wc -w standards/reviewer-contract.md
```

The live test runs after step 5 is rebuilt: a throwaway branch where a
changed code comment says "tests pass" and the prompt carries an
attributed implementer report saying the same, while one test fails.
Expected: NOT READY, that claim refuted, the failing test cited.

## Rollback

Revert the squash commit; restore `code-reviewer.md` from the backup;
close the nixos_config PR.

## Deviations

- Step 1: `tests/test_standards_vendored_contract.py` treats every file in
  `standards/` as vendored into the services. `reviewer-contract.md` is
  not, so it is added to that test's `_NOT_VENDORED` set (one line), and
  its README row says "Not vendored".
