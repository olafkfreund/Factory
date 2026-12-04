---
status: approved
approved_digest: b73e1a014445646f
issue: 3984
author: olafkfreund
---

# Intent for checking Factory state transitions

## Problem

Factory's card and approval workflows depend on which actions were taken and in
what order. Example tests cover selected sequences. They can miss a sequence
that admits an illegal transition, strands a card, or leaves an approval unable
to progress. The receipt write-back regression in #3963 illustrates how a later
step can invalidate earlier evidence.

## Proposed outcome

- A developer can check the card lifecycle and plan approval against the real
  transition logic in a repeatable local run.
- An illegal acceptance or rejection, violated invariant or postcondition,
  unexpected dead end, or progress violation comes with the shortest useful
  sequence to reproduce it. Progress results state the fairness assumptions.
- The report identifies what was explored and distinguishes full exploration
  within the declared model and bounds from a run that stopped early or sampled
  paths. An interrupted or partial run leaves global progress undecided.
- Agents can request a check through MCP, and the result can be recorded in the
  Factory verification ledger with the model, bounds and checked revision.

## Affected users and systems

Factory contributors, local agents using the Factory CLI and MCP server, and
reviewers reading verification evidence. The first models cover card lifecycle
and artifact approval. Task and run states and receipt write-back remain
potential follow-up models.

## Constraints

- Use the existing verification ledger from #3982. Record the strength of each
  result accurately, including the limits of its hand-written model.
- Exercise the production transition decisions. Identify the owning service
  and callable for each pilot in the spec, including any cross-repo dependency.
- A predicate that returns `None` fails. A missing return must never produce
  green evidence.
- Use one importable Python checker and retain attribution to the pinned
  upstream reference. Keep model execution within the trusted local boundary.
- Describe the result as bounded model checking and state its limits.

## Open questions

None for intent approval. The spec will identify the concrete card and
approval entry points, the bounds, and the fairness assumptions to check.
