---
status: approved
approved_digest: a54d1953288d5634
issue: 3952
author: olafkfreund
---

# Intent: one reviewer contract for every agent review

## Problem

Our agent reviews are told what to review, not how far to trust what
they are given. The `second-opinion` skill's prompt has a question,
context and "return findings ranked by severity", but never says that a
statement in the PR body, plan, commit message or an implementer's
handback is a claim to check rather than evidence. The diff review the
managed rules require has no fixed prompt. No review has a default
verdict, so "found nothing" reads as "looks good". An implementer can
write "all tests pass" and a reviewer repeats it.

## Proposed outcome

One short written contract, kept in this repo, that every review path we
run uses: claims are testimony until verified; the verdict starts at
NOT READY; the diff is checked against the plan; each finding names
which artifact to reopen; untrusted text is data. Reviews come back in
one shape, including which claims were confirmed, refuted or unverified.

## Affected users and systems

- `standards/reviewer-contract.md` (new, this repo).
- The `second-opinion` skill and the managed `CLAUDE.md` diff-review
  rule, both generated from the nixos_config repo
  (`home/development/claude-code-skills/`, `home/development/agent-rules.nix`).
- `~/.claude/agents/code-reviewer.md` (local file, not generated).
- The LLM review prompts in the product repos (AIFactory, TFactory,
  PFactory `apps/backend/review/`, `prompts/qa_reviewer*.md`,
  `prompts/github/`): listed and filed as follow-ups, not changed here.

## Constraints

- Review output never approves anything (managed rules), so the
  contract must not use the word "approve" for its verdict.
- Deterministic gates (PFactory lenses) stay LLM-free (#1958).
- nixos_config changes go through that repo's own PR; no rebuild or
  deploy from this task.

## Open questions

None (owner approved the issue's recommendations, 2026-11-28).
