---
status: approved
approved_digest: 3fafd4bc0fb0b8b4
issue: 4082
author: olafkfreund
---

# Intent: the verdict sentence names every level that did not pass

## Problem

A real verify had VAL-0 passed, VAL-1 not run, VAL-2 passed and VAL-3 not run. Its
verdict said "Verified to VAL-2. NOT verified: VAL-3 not_run". A reader takes VAL-1
as passed. Likewise a failed VAL-0 below a passed VAL-2 reads "Verified to VAL-0."

## Proposed outcome

- **O1.** The sentence names every declared level that failed, was skipped or did not run.
- **O2.** When the lowest level failed, the sentence says NOT VERIFIED.
- **O3.** The reached level and the recorded violations stay as they are.
- **O4.** TFactory carries the file.

## Affected users and systems

Readers of a verdict in TFactory. The file is shared: the hub owns it, TFactory copies it.

## Constraints

The reached level must not change. The script gets no new asserts, because the lint
ratchet of both repositories counts them.

## Open questions

None.
