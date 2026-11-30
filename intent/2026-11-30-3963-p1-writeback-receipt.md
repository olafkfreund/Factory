---
status: approved
approved_digest: a4673a650d4cd3d8
issue: 3963
author: olafkfreund
---

# Intent: recognize the P1 pre-merge receipt after verified test writeback

## Problem

The `3939-p1-3961-20261130a` guarded run passed S1 through S5. The X oracle rejected
the pre-merge scope because AIFactory's approved QA revision differed from the final
PR head. The pre-merge receipt belongs to the approved QA revision `19d942e`.
The final PR head `8704164` is its single direct child. The scoped TFactory result
identifies that exact commit and the six test files it added. GitHub confirms its
parent and file list.

CFactory recorded both terminal receipts. The source and receipt usage and the
work-item total matched in an independent read-back of the same campaign. The
automated run remains red at X.

[Issue](https://github.com/olafkfreund/Factory/issues/3963) · [Live P1 PR](https://github.com/olafkfreund/e2e-20261130-P1-1796023641692555524/pull/2)

## Proposed outcome

The P1 oracle verifies the pre-merge receipt when the final PR head is ahead solely
because of verified TFactory test writeback. It still refuses unexpected commits
or file changes, unrelated writeback evidence, and receipts outside the registered
scope. A fresh guarded P1 passes S1 through X automatically.

## Affected users and systems

Factory's P1 X read-back consumes AIFactory QA evidence, TFactory writeback and
usage evidence, GitHub revision evidence, and the CFactory work-item timeline.

## Constraints

Preserve the normal merge and exact-merge S5 checks and both receipt checks. Keep
the repository, project, spec, correlation, ancestry and usage validation. Keep
the original run record and use offline regressions before a fresh guarded attempt.

## Open questions

None.
