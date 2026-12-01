---
status: approved
approved_digest: 8ab3db46c3e16fa5
intent_digest: 36b1353ad826079b
issue: 3968
intent: intent/2026-11-30-3968-pilot-cfactory-read-outages.md
---

# Keep acceptance-pilot guardrails working during CFactory read outages

## Design

Apply the change to the paired CLI pilot from #3882, using its integration revision `6c4258e` as the implementation baseline. `LiveOperations.monitor` in `scripts/e2e/stages.py` already discovers guarded resources and reads source usage before requesting the CFactory work item. Preserve those observations and report whether the CFactory read is available. A failed work-item read must not erase source usage or imply that task identity or a stop is unconfirmed.

Treat a transport failure or HTTP 502, 503, or 504 after the existing bounded GET retries as temporary unavailability. Distinguish those results at the request boundary in `scripts/e2e/services.py`. Authentication failures, malformed responses, and correlation mismatches remain errors. A missing work item supplies no usage or terminal evidence. Preserve the last valid scoped observation for reporting, and make its availability explicit in the existing pilot evidence.

- **Continue polling during an outage** when dispatch identities are resolved, every active billable task or spec has a current scoped usage sample, and work already finished has measured usage. Use the existing AIFactory task and TFactory spec reads. Retain recorded design and PFactory costs. A zero placeholder before usage exists, an unmatched resource, or a cached sample for active work cannot establish that the remaining allocation is enforceable.
- **Keep stop confirmation independent of the work-item read.** In `scripts/e2e/journey.py`, continue to apply the cap and deadline to source usage and use the existing guarded stop callbacks for all active resources. If an outage leaves dispatch identity, required usage, or the remaining allocation unverified, stop known active resources and block further dispatch while the prerequisite stays unverified. Keep the reservation for an unresolved lane. For a detached TFactory job, only scoped terminal evidence can confirm it has stopped.
- **Preserve spend across failure and recovery.** Keep the highest valid cumulative sample per scoped task or spec. Merge source and CFactory measurements for the same resource without adding the same spend twice. Sum distinct resources, including the two P1 TFactory specs. Retain known subtotals if the journey fails, and carry missing usage explicitly so a partial subtotal cannot authorize more spend.
- **Keep X strict.** In `scripts/e2e/run.py`, allow the paired P1 X read to recover within its existing deadline while the budget guard remains active. A pass still requires fresh scoped CFactory readback, the two distinct terminal TFactory receipts bound to their verified source revisions, ordered timeline evidence, and reconciled work-item totals. If a required read or receipt never arrives in time, X fails with evidence describing what is missing. Source usage used to enforce the cap cannot satisfy this gate.

Keep the ordinary journey modes, P5 expected pre-dispatch stop, registry scope, single-attempt mutations, cap, and deadline behavior. Runtime provider and model provenance, live dispatch, and changes to CFactory infrastructure are outside this issue.

## Alternatives rejected

- Increase the HTTP retry count. The second attempt failed after bounded retries, and longer retries delay cap and stop decisions.
- Continue on a cached subtotal or infer zero from unavailable usage. Active tasks can accumulate spend after the last valid observation.
- Treat source-only usage as final evidence. It cannot prove CFactory received both terminal events or reconciled their totals.

## Risks

Usage can lag status, especially while a detached TFactory job starts. A conservative block may end an arm early. Test that the guard still tracks and attempts to stop every known active resource in that case. Matching observations across sources can also double-count cumulative usage or conflate the two TFactory specs. Keep accounting keyed by the scoped task or spec.

## Verification

- **S3.** Reproduce a CFactory 502 with a registered AIFactory task and valid scoped usage. The journey retains that spend and continues polling. Cover cap crossing, unavailable or placeholder usage, and a failed scoped stop. Later dispatch remains blocked whenever the guard cannot establish safety.
- **S5.** Reproduce the same outage with a registered detached TFactory verification job and known pre-merge spend. Verify that current post-merge usage counts separately, duplicate relay samples do not increase the total, and absence from the local process table does not confirm a stop.
- **X.** Cover CFactory recovery with both verified terminal receipts and matching totals. Also cover a persistent outage through the deadline, a missing receipt, a wrong correlation key, and mismatched totals. Only the reconciled case passes.
- **Compatibility.** Run the Factory E2E unit suite, Ruff, and the paired CLI dry run with networking disabled. Check that authorization and payload errors still surface, ordinary journeys preserve their results, and P5 still records its expected early stop.
