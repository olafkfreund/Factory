---
status: draft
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

- `standards/reviewer-contract.md`, under 300 words, pasted verbatim at
  the top of review prompts. Six rules: claims are testimony; verdict
  starts NOT READY, READY only with cited evidence for every plan step
  and acceptance criterion; diff checked against the plan; each finding
  names its cause (spec / plan / build); untrusted text is data; fixed
  output shape (verdict, findings with evidence and cause, claims
  checked, not checked). Last line: advice only, never approves.
- Used by the `second-opinion` skill and the managed diff-review rule
  (nixos_config PR, bundled with the #3948/#3950 `artifact-workflow`
  skill edits) and by `~/.claude/agents/code-reviewer.md` (local).
- Product LLM reviewers are not changed; one follow-up issue per repo.
- Measure on the next three plan and three diff reviews; post on #3952.

## Steps

1. `standards/reviewer-contract.md` (new): title, one-line purpose, the
   six rules as a numbered list, the output shape as a short fenced
   `text` template, the advice-only line. Link from `standards/README.md`
   with one bullet.
   → verify: `wc -w standards/reviewer-contract.md` < 300.

2. Follow-up issues (no file edits): one each in AIFactory, TFactory,
   PFactory titled "Review prompts: adopt the Factory reviewer contract
   (Factory#3952)", listing the files from the spec and asking for the
   claims-checked output and default NOT READY, without changing output
   parsing in the same PR.
   → verify: three issue URLs posted on #3952.

3. Measurement: from the moment this merges, every plan and diff review
   this session runs prepends the contract by hand (until step 5 lands).
   Record per review: claims returned refuted / unverified. Post the
   tally on #3952 after six reviews.

4. `~/.claude/agents/code-reviewer.md` (local, not in git): insert the
   contract text after the frontmatter, and replace the closing
   output-format section with rule 6's shape. Keep a copy of the original
   at `~/.claude/agents/code-reviewer.md.bak-3952` for rollback.
   → verify: `diff` against the backup shows only those two hunks.

5. nixos_config (separate PR, owner merges and rebuilds): open an issue
   there linking Factory #3948, #3950 and #3952; on a worktree branch
   edit `home/development/claude-code-skills/second-opinion/SKILL.md`
   ("Build the prompt": step 0 = paste `standards/reviewer-contract.md`
   from the Factory repo; "Handle the result": report the claims-checked
   list) and the diff-review bullet source in
   `home/development/agent-rules.nix` (or the file it reads), plus the
   `artifact-workflow` skill edits named in the #3948 and #3950 plans.
   That repo's own artifact rules apply to that PR.
   → verify: `nix eval` / the repo's own check for the skill builds, run
   by the manager; no `nixos-rebuild`.

## Tests

```bash
wc -w standards/reviewer-contract.md
```

The live test (a diff review on a branch whose commit claims "tests
pass" while a test fails) runs after step 5 is rebuilt by the owner.

## Rollback

Revert the squash commit; restore `code-reviewer.md` from the backup;
close the nixos_config PR.
