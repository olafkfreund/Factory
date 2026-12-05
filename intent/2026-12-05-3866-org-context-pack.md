---
status: approved
approved_digest: a810f11da4467e1f
issue: 3866
author: olafkfreund
---

# Intent: org context pack builder for the portals (handover P7, W5)

## Problem

A coding, planning or testing agent that starts work in a customer repository
does not see the rules that repository's organisation works by: how to
contribute (`CONTRIBUTING`), who owns which paths (`CODEOWNERS`), the agent
instructions (`AGENTS.md`, `CLAUDE.md`), the pull request and issue templates,
the architecture decisions (ADR directories), and which branch rules and
required checks a pull request must satisfy.

Today each portal (PFactory, AIFactory, TFactory) can only inject `CLAUDE.md`,
through an opt-in loader in its own `apps/backend/core/client.py`. The rest is
not loaded. If each portal added its own loader for the other files, the three
copies would differ in which files they read, how much they read, and how they
treat a hostile repository (a symlink to a file outside the checkout, a huge
file, a secret pasted into a document).

## Proposed outcome

- The hub ships one stdlib-only builder in `shared/factory-common` that turns a
  checked-out repository, plus branch rules the caller already has, into one
  bounded prompt section and a digest of it.
- The same repository state and branch rules always give the same text and the
  same digest, so a portal can cache by digest.
- The section says in its first lines that it is information from the
  repository, and that it does not override approvals, CI choice or secret
  policy.
- The builder is tested in the hub and vendored like the other
  `factory_common` modules, ready for the three portals to adopt.

## Affected users and systems

- `shared/factory-common` in this repository, and its byte-exact vendored copy
  in `shared/factory-cli/factory_cli/_vendor/factory_common`.
- Later, through follow-up issues outside this task: the prompt builders of
  PFactory, AIFactory and TFactory.
- No running service, cluster, or GitHub setting changes in this task.

## Constraints

- Stdlib only, like the rest of `factory_common`.
- Repository content is untrusted. The builder must not read outside the
  checkout, must bound what it reads, and must pass text through
  `factory_common.secrets.redact()`.
- Context informs agents only. Approvals, CI choice and secret bindings stay
  enforced in code (W2/W4 of Factory#3864); nothing here weakens them.
- No GitHub settings change, no new provider API method, and no
  `CONTRIBUTING`/`CODEOWNERS` files added to Factory itself.
- No portal code changes in this task; each portal adopts behind its own
  opt-in flag in its own issue.

## Open questions

None. Portal adoption and the `.factory.yml` "docs to load" override
(AIFactory#2174) are follow-ups, not decisions for this task.
