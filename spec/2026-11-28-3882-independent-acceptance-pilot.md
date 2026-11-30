---
status: approved
approved_digest: 61e1345dc2314a5c
intent_digest: 76d6bf4ff778a8d3
issue: 3882
intent: intent/2026-11-28-3882-independent-acceptance-pilot.md
---

# Spec for the independent acceptance pilot

## Design

Run four guarded CLI journeys under the existing #3882 campaign. Run P1 and P5 once with the current workflow and once with the pilot. Pin the harness revision, each fixture's starting tree and approved artifacts, and the requested model profile across each pair. Use separate work items for every journey and record the actual provider and model by role where observed. If the shared roles differ or their runtime identity is missing, mark the pair incomparable for judging whether the pilot helped. A stage skipped because P5 stopped as expected is recorded as such. The 2026-11-28 P1 run establishes that the current path can pass and shows the telemetry gap. The comparison uses a fresh control from the same pilot window.

In the pilot, a separate TFactory test design session receives the approved spec and base revision. The candidate diff, branch, PR commentary, coder transcript, and hidden suite stay outside its input. If PFactory catches P5's contradiction before this session can run, preserve that stop and report the design stage as unrun. For each case that reaches design, freeze the acceptance tests and their criterion IDs before candidate code is available to the designer. Run the P1 tests on its starter and reference overlay before using them on a candidate. Only a failure that exercises the intended behavior counts as a negative control. Setup and collection errors invalidate the test.

Keep the existing approval, signed handoff, merge, and verification paths in both arms. Run pilot tests in the existing isolated verification environment after the normal merge, against the exact merge SHA. Keep the pilot bundle outside the candidate repository and the coder's context. Run the existing hidden suite independently in both arms and keep it as the outcome oracle. For a fixture that stops before merge, record the stop stage and reason with the criterion IDs implicated. A generic failure, timeout, or outage cannot count as a contradiction finding.

Use Factory's existing `verification.traceability[]` shape for criterion ID, test IDs, verification level, and status. The campaign evidence ties those results to the approved spec digest, design base SHA, frozen test bundle digest, tested SHA, and the trusted runner outcome. The harness checks the returned identity against what it dispatched. Missing bindings, a changed test bundle, a stale SHA, and a check that never ran must all stay visible and cannot support a pass. Include a reason for any uncovered criterion or omitted check. Keep this evidence within the campaign. The pilot makes no changes to production merge criteria.

For each pair, report accepted builds, hidden-suite failures, uncovered criteria, actionable findings, handbacks, elapsed time, and measured cost by service. Record design and follow-up verification overhead separately. For #3939, distinguish a reconciled observed subtotal from complete usage. Show a missing TFactory terminal event or usage as missing, even when the harness's existing reconciliation check passes. A partial subtotal cannot support an all-in cost comparison or a claim that spending stayed below the total ceiling. Use the existing P1/P5 limits of $15 in observable spend and 60 minutes per journey, with a $60 pilot dispatch budget within the campaign allocation. Stop further dispatch if the harness cannot confirm a required stop.

Consider expanding the pilot only if it catches at least one actionable gap the current workflow missed and the hidden suite, reference overlay, or contradiction confirms it. Both arms must protect the P1 and P5 outcome expectations, the stale-evidence probe must fail for the right reason, and the report must show the observed time and cost trade-off. Four journeys support a decision about further evaluation. Fleet-wide adoption needs repeat evidence.

## Alternatives rejected

- Install the upstream router and shell gates. They would add another place to decide approvals, command execution, and run state. Bring the independent-design and evidence rules into Factory's existing services and harness.
- Use the existing rules-and-skills ablation for the comparison. Changing all rules and skills at once makes the effect of independent test design hard to identify.
- Use the hidden suite to design the pilot tests. That would leak the evaluation oracle into the method being evaluated and invalidate the comparison.

## Risks

- Model fallback or production timeouts can make a pair incomparable. Keep the result and its reason, and exclude it from claims of improvement.
- A useful P5 stop can prevent the pilot from reaching verification. Record which stage caught the contradiction and leave later stages unrun.
- A generated test can be broad enough to pass a broken implementation or narrow enough to reject correct code. Require the starter and reference controls and verify attribution to a criterion.
- Partial usage can make a measured subtotal look like total spend. Report instrumented and missing producers separately.

## Verification

- P1 pilot tests fail for the intended reason on the starter and pass on the reference. Both live P1 arms produce a service-merged PR and a green hidden verdict at the merge SHA to count as valid positive controls.
- Both P5 arms stop on an identified contradiction. A merge, a green final verdict, or an infrastructure failure does not satisfy the negative control.
- In isolated runner checks, substitute evidence from a different candidate SHA and from a different test bundle. Each is rejected with the specific mismatch. A missing binding or skipped check cannot turn green.
- The campaign comparison shows per-criterion evidence and distinguishes observed usage from complete usage. A missing TFactory usage record or terminal event stays visible.
