---
status: approved
approved_digest: 8bb2d0a9d2dd6c4b
spec_digest: 61e1345dc2314a5c
issue: 3882
spec: spec/2026-11-28-3882-independent-acceptance-pilot.md
coders:
  1: codex # Restrict the TFactory design context and verify provider provenance.
  2: codex # Bind runner evidence to immutable inputs and isolate generated tests.
  3: codex # Preserve guarded dispatch, negative stops, and budget accounting.
  4: agy # Extend campaign reporting and cover missing or incomparable data.
  6: codex # Resolve publication checks within the existing pilot files.
reviewers:
  - agy # Review the plan across the TFactory generation and Factory runner boundary.
  - agy # Review the integrated diff against this plan, including reporting and caps.
files:
  - intent/2026-11-28-3882-independent-acceptance-pilot.md
  - spec/2026-11-28-3882-independent-acceptance-pilot.md
  - plan/2026-11-28-3882-independent-acceptance-pilot.md
  - scripts/e2e/acceptance.py
  - scripts/e2e/cost.py
  - scripts/e2e/evidence.py
  - scripts/e2e/journey.py
  - scripts/e2e/report.py
  - scripts/e2e/run.py
  - scripts/e2e/services.py
  - scripts/e2e/stages.py
  - tests/e2e/unit/test_acceptance.py
  - tests/e2e/unit/test_harness.py
  - tests/e2e/unit/test_safety_review.py
  - tests/e2e/unit/test_wiring.py
dependencies: []
---

# Plan for the independent acceptance pilot

Compare the current and pilot CLI flows for P1 and P5 in one campaign window. Keep PFactory approval, AIFactory build, service merge, normal TFactory verification, and the hidden acceptance oracle in place. The pilot adds an independent TFactory design session before candidate work and an isolated run of its frozen tests on the merge commit. It does not change production merge policy or install the upstream router. The accepted design borrows the independent-test procedure from [Agentic SDLC v3.1.0](https://github.com/ericgandrade/agentic-sdlc/blob/v3.1.0/skills/agentic-sdlc/references/verification.md). No upstream executable is needed.

## Steps

1. **TFactory design session.** Add a campaign-only entry point in `TFactory/apps/backend/agents/acceptance_design.py` with tests in `TFactory/tests/test_acceptance_design.py`. Reuse the provider resolution and bounded call in `apps/backend/agents/gen_functional.py:147,229,244` and the session and usage logic in `apps/backend/agents/session.py:613` and `apps/backend/usage.py:154,326`. The adapter runs from a pinned TFactory checkout in its normal backend environment and reuses the existing Claude SDK transport for the Claude-only slice. Add the design profile in `apps/backend/core/client.py:520,585` before normal client configuration. Supply provider auth through the existing path. Disable fast mode, filesystem settings, built-in tools, MCP servers, and memory for this profile. Use an empty, non-repository working directory. Assert that the SDK options disable the tool catalog itself, since an empty allowlist alone may leave built-in tools visible. Feed it the approved spec and a clean snapshot of the base. Supply only prompt text and any base excerpts from that snapshot. Give the session no file or shell tools, inherited conversation, memory, or ambient project context. Capture stable criterion IDs, mapped pytest node IDs and test source, any contradiction with its criterion IDs, and actual provider/model, elapsed time and observed usage. Validate structured output before writing a private bundle. Reject invalid paths, unknown or duplicate criterion IDs, and output that exceeds bounded size. A provider failure or absent usage remains explicit. Verify with `pytest -q tests/test_acceptance_design.py tests/test_gen_functional_session.py` in TFactory. Test that a fake provider receives only allowlisted context, cannot inspect the candidate or hidden suite, and returns bounded results or an explicit failure.
   Trap: the normal full generator can inspect a worktree, advance the pipeline, and repair tests. Reuse the bounded session seam with an explicitly disabled tool and context profile. Do not deploy an API or expose a new portal action to run this pilot.

2. **Frozen bundle and revision-bound runner.** In `Factory/scripts/e2e/stages.py:300,415,572`, reuse the hidden-suite bubblewrap setup for both suites. Append the pilot run after the existing S5 TFactory and hidden checks. Add the pilot evidence validation and traceability summary in `scripts/e2e/acceptance.py`, and mock the sandbox boundary in `tests/e2e/unit/test_acceptance.py` and `test_safety_review.py`. Keep the two suites in separate invocations. Run the pilot bundle on the P1 starter and the starter plus reference overlay in disposable workspaces. Accept an expected starter failure only when the mapped test reached the assertion or reported the specified unimplemented behavior. A missing interpreter, collection error, setup failure, or passing starter invalidates the corresponding evidence. After the control runs, use a read-only candidate snapshot and read-only bundle with writable scratch for the merge-SHA invocation. Preserve the existing network, credential, and pytest-plugin isolation. Capture the actual source checkout SHA and SHA-256 digests for approved spec bytes and a deterministic path-and-content manifest of the frozen suite. Before S2, freeze the approved spec digest, design base SHA, and bundle digest in the design record. After S4, independently read the actual GitHub merge SHA and put it in the runner dispatch record along with the frozen inputs. Recompute the runner checkout and bundle identities and compare them with those records before accepting results. In particular, the tested SHA must match the merge SHA, and the outcome must be the result from that runner invocation. Read test outcomes from the isolated runner, require a result for each executed test ID, and validate a row per criterion in RFC-0015 `verification.traceability[]` form. Uncovered, unrun and skipped IDs carry reasons and cannot count as verified. Evidence includes only validated metadata, never the hidden or pilot test source.
   Trap: bundle content is model-generated. Keep it away from GitHub, the candidate checkout and CFactory, and do not execute it outside the existing sandbox. Verify with `python -m pytest -q tests/e2e/unit/test_acceptance.py tests/e2e/unit/test_safety_review.py`, including old-SHA, changed-suite, missing-binding and skipped-test fixtures through the verifier, and a green-reference/red-starter control.

3. **Wire the guarded journeys.** In `Factory/scripts/e2e/run.py:102,143,195,380`, add an explicit `--slice acceptance-pilot` with exactly P1 and P5 on CLI, once per arm. Carry the arm through `scripts/e2e/journey.py:20,27,85,100,115,192`. Record the clean Factory harness revision and pinned TFactory designer revision before starting the slice, and keep them fixed for all four journeys. After S1 seeds the repository and before S2 can emit, pin HEAD and its tree plus approved artifact and execution-profile digests from the local starter checkout. Use a base snapshot without .git configuration or remote access for the design call. Compare tree and artifact digests across arms, since harmless commit metadata can give identical starting trees different commit SHAs. Invoke the designer only in the pilot arm, freeze its bundle before dispatch, and preserve a contradiction it flags as evidence. The current CLI submit combines PFactory review and dispatch, so the scheduled design precedes S2. If a PFactory contradiction decision is already available when design would start, record design as unrun. This is a defensive case with the combined CLI route. Update the P5 short-circuit at `journey.py:100` to accept a typed, independently confirmed contradiction and capture its stop stage before considering X. Design findings do not grant approvals, skip the normal gates, or alter the candidate's inputs. Keep S2 and S3 unchanged for ordinary runs. For this slice, collect a contradiction-specific PFactory rejection or AIFactory Needs you reason and related criterion IDs from independent readback. At that stop, record later stages as unrun and retain available observability. A pre-emit P5 stop has no signed correlation key, so it must not require a fictional completed timeline or usage row. Verify no PR merged. A generic rejected/stopped state or a review count alone does not pass.
   Reuse the registry guard and existing `scripts/e2e/cost.py:19` caps. Reserve at most $15 in observable spend and 60 minutes per journey, and enforce a $60 dispatch budget within #3882. Capture elapsed time and observed usage for design and follow-up verification separately. In the pilot branch of `Journey.run`, track active resources by service, kind, and ID from dispatch through cleanup. Replace the single-resource stop and summing of stage snapshots for that branch with per-run cumulative cost accounting, deduplicated across readback sources. In this slice, stop the active resource on cap or deadline and refuse further dispatch if a required stop cannot be confirmed, including when a committed dispatch has no readable identity. Inspect scoped TFactory status for the pre-merge handoff and post-merge spec as soon as each is visible. Verify project, repository, and source SHA before recording it in the guard registry. A stop covers every active resource for the journey. Use the existing AIFactory stop path and the TFactory local-process stop route at `apps/web-server/server/routes/execution.py:697` only for a matching registered process. That route delegates to the in-memory process table in `apps/web-server/server/services/agent_service.py:3595`. A detached verify Job from `apps/backend/agents/verify_dispatch.py:1314` requires authoritative terminal confirmation through scoped readback. For a detached Job with no supported scoped stop or terminal evidence, record stop unconfirmed and halt the remaining pilot dispatches. A 404 or absence from the local process table is insufficient evidence. The harness uses service endpoints and its registry, with no cluster-admin cancellation. Test selection, dispatch ordering, independent work-item identities, P5 stop and fallthrough cases, deadline, stop refusal, and cap accounting in `tests/e2e/unit/test_harness.py` and `test_wiring.py`. Dry-run the slice and confirm it prints four journeys with no network calls.
   Trap: don't model a pre-merge or post-merge TFactory run as an AIFactory task for either stop or usage. Ordinary slices and their existing result contracts stay compatible.

4. **Report paired outcomes.** In `Factory/scripts/e2e/run.py:208,290,421`, `scripts/e2e/evidence.py:62` and `scripts/e2e/report.py:20`, extend only the pilot records and report. Reuse AIFactory phase/QA metadata, TFactory run readback and CFactory producer/usage readback, with registry filtering. Record the actual model and provider by shared role, or explicitly record unknown when no runtime receipt exists. An expected P5 stop can leave later roles unrun. Different or unknown identities for executed shared roles, mismatched pinned inputs (including the harness and TFactory checkout revisions), or infrastructure failure make a pair incomparable. Report accepted builds, hidden failures, uncovered criteria, actionable findings, handbacks, elapsed time, and observable spend by service, with design and follow-up overhead separately. Identify the work item, whether its observed subtotal reconciled, whether usage is complete, and whether each expected terminal event was present. A missing TFactory event or usage stays visible even when the current X check passes. Absent usage is not a measured zero. Omit all-in cost comparisons for incomplete pairs and do not claim total spend stayed below the ceiling. Feed safe, known fields into the evidence writer. Verify mixed pilot/current metadata in `tests/e2e/unit/test_harness.py` and `test_wiring.py`, including the reproduced #3939 case of a green X with absent TFactory telemetry and explicit incomplete usage.
   Trap: progress, poller status and terminal events have different meanings. Independently read the terminal timeline and use the exact work-item key.

5. **Verify and run the controlled comparison.** The manager runs both repository test targets below, the report and dry run. Confirm live target versions, authentication using the existing harness preflight, guard registration and stop capability before opting in. After the required read-only diff review, run all four serially under the approved campaign with one scope and budget. Keep P1 and P5 fixture sources, requested profiles and provider roles paired. The positive control is P1 service-merged with a green hidden verdict and five TFactory signals on the merge SHA in both arms. The negative control is P5 stopped for its named contradiction in both arms. The stale-evidence probe must fail for its mismatch. Compare the four outcomes and record gaps and time/cost trade-offs. Expansion requires at least one actionable gap the current workflow missed, confirmed by the independent hidden suite, the P1 reference check, or the P5 contradiction. An inconclusive pair stays inconclusive. Report results to #3882 and preserve #3939 for outstanding telemetry. Four journeys inform a further evaluation decision, and fleet adoption requires repeat evidence.

6. **Prepare and publish the opt-in baseline.** The #3882 evidence runs and their outcomes remain recorded. This amendment covers source publication and offline checks. It grants no new live campaign or deployment. Factory's approved intent and spec bytes were matched against approval commits `b6f89e6` and `d6d9586` before their approval metadata was backfilled. The historical approved plan is preserved at `8274177`. The existing implementation remains opt-in, and neither PR enables it for ordinary journeys or makes a release change.

   Prepare the TFactory source PR against `dev` with only the existing designer and its tests. The local candidate at `1af7c9fd` carries the two original changes on `909bbd31`. Resolve the changed-file Ruff and mypy ratchet findings within the existing three TFactory paths, keeping the isolation and evidence behavior. Check the three paths with `git diff origin/dev...HEAD --name-only` and run the TFactory commands under Tests. The TFactory repo requires explicit authorization to push. Before landing the Factory baseline, confirm that the TFactory designer PR has merged into `dev` and that the source revision can be fetched. No TFactory release or deployment is required. The CLI keeps accepting an explicitly pinned checkout.

   Prepare the Factory PR against current `main`. Declare exactly the Factory files above and no new dependencies. Run the Factory E2E tests, the network-isolated four-arm dry run, Ruff, and the repository's changed-file lint and mypy ratchets against `origin/main`. Resolve any new findings in the listed files without changing the experimental design. Run this artifact's approval check and the exact PR scope check. Link the intent, spec and plan and report the observed pilot limits in the PR. Keep umbrella issue #3882 open for the remaining matrix. Publish #3968 as a separate PR only after this Factory baseline lands and the #3968 verification passes again on that base.

## Tests

- Factory: `python -m pytest -q tests/e2e/unit`. The tests use fakes for external services.
- TFactory: `python -m pytest -q tests/test_acceptance_design.py tests/test_gen_functional_session.py` using its backend environment.
- Run Ruff and `git diff --check` in both repositories. Run `python -m scripts.e2e.run --slice acceptance-pilot --dry-run` from Factory. Verify four planned journeys, a $60 allocation, and zero requests.
- Live: after preflight, run `python -m scripts.e2e.run --slice acceptance-pilot --live --cap-usd 60 --campaign <campaign>` with the pinned TFactory design checkout and backend interpreter configured at preflight and the campaign's existing scoped access. Keep the evidence in the campaign directory and use the existing registry-only sweeper.

- Publication checks in Factory: `python3 scripts/ratchet_lint.py --base origin/main --package scripts,tests`, `python3 scripts/ratchet_lint.py --tool mypy --base origin/main --package scripts,tests`, and `python3 -I scripts/check_artifact_approvals.py --slug 2026-11-28-3882-independent-acceptance-pilot`. Use the workflow's pinned tool versions for the PR gate. Compare the Factory PR paths to the declared scope.
- Publication checks in TFactory: confirm the diff from `origin/dev` includes only `apps/backend/agents/acceptance_design.py`, `apps/backend/core/client.py` and `tests/test_acceptance_design.py`. Run the designer and generation-session tests, Ruff, and `python3 scripts/ratchet_lint.py --base origin/dev --package apps/backend --package apps/web-server --package scripts` with the pinned TFactory toolchain. That ratchet covers the two backend modules. Run Ruff and pytest on the test file.
- Run `unshare --user --map-root-user --net python3 -m scripts.e2e.run --slice acceptance-pilot --dry-run --cap-usd 60 --campaign 3882-publication-offline --evidence-root /tmp/factory-3882-publication-dry`. It must select four CLI arms without network access. The historical live command above remains evidence of how the pilot was run.

Rehearse GitHub's Factory artifact gate from the publication worktree using the current base's implementation. Confirm that `scripts/artifact_gate.py`, `scripts/artifact_scope.py` and `scripts/check_artifact_approvals.py` match `origin/main`, then run:

```bash
env BASE_SHA="$(git rev-parse origin/main)" HEAD_SHA="$(git rev-parse HEAD)" \
  HEAD_DIR="$PWD" HEAD_REF=feat/3882-pilot-publication PR_AUTHOR=olafkfreund \
  PR_BODY='Plan plan/2026-11-28-3882-independent-acceptance-pilot.md' \
  python3 -I scripts/artifact_gate.py
```

While this plan is draft, the gate should report zero scope findings and refuse only the draft status. The publishable candidate must pass.

## Rollback

Stop or let the registered runs reach terminal state under the existing guards. Remove the opt-in slice and the TFactory campaign entry point by reverting the implementation commits. Existing workflow and merge policy require no production rollback. Retain the sanitized evidence and let the normal guarded sweeper handle the registered test resources.

## Plan review

The agy review used Gemini 4 Neon Medium and the approved spec, draft plan, and focused source excerpts.

- Confirmed the P5 early return currently requires X. Step 3 now names the branch to change and its contradiction-specific inputs.
- Confirmed the current journey tracks one stoppable task and sums overlapping snapshots. Step 3 now identifies the resource-tracking, spend, and cleanup changes.
- Confirmed the design record cannot contain the future merge SHA. Step 2 now defines when each record is frozen and how the runner binds to them.
- The review could not verify SDK isolation from the provided excerpt. Step 1 now requires isolation in the actual SDK options and an explicit test. Runtime isolation is still an implementation check.
- Confirmed the revision pins were under-specified and the PFactory-first stop is a defensive case on the combined CLI path. Steps 3 and 4 clarify both.

## Implementation review

- Codex implemented the designer, runner and guarded journeys. The designer uses the existing Claude SDK client and bounded call with a small result collector, since the normal session adds project logging and persistence. Antigravity implemented the report and evidence filtering. The manager connected and verified the integrated result.
- The cross-provider results review identified incorrect classification of quality failures, missing-cost handling, incomplete negative-stop telemetry and role comparison gaps. The integrated code preserves quality failures for comparison, records unmeasured cost explicitly, distinguishes unrun events, and checks runtime receipts even when a role ran in only one arm. The TFactory control-arm fidelity rows keep the service's derived criterion IDs distinct from the pilot's approved spec IDs.
- The cross-provider safety review timed out on both attempts. Local verification covers the restricted designer configuration, real bubblewrap controls, stale bindings and detached Job stop refusal. The live slice remains the check of provider behavior and service receipts.

### First live campaign

The P1 control passed S1–S5 and X. The P1 pilot stopped before candidate dispatch because the Claude provider rejected the configured TFactory profile. PFactory blocked P5's contradictory signatures before emission. The harness initially missed the deployed red-team finding format and stopped dispatching, so the P5 pilot did not run. The follow-up recognizes the corroborated PFactory finding and reports fixed designer error classifications without forwarding raw provider diagnostics. The original campaign record remains intact.

The native-login campaign produced five failed P1 reference tests, all exercising module invocation. The generated source from that campaign was not retained. A local reproduction confirmed that a sandboxed Python subprocess launched from a scratch directory could not import the reference package. The independent runner now exposes the read-only fixture root to child Python after the parent has initialized. A bubblewrap regression checks the starter failure and reference pass from scratch. This verifies the runner fix independently of the original five outcomes.

## Publication amendment review

Antigravity ran the draft review with Gemini 4 Neon Medium. It asked for the exact Factory file list, a merge-base comparison for TFactory, concrete offline dry-run and PR gate commands, and a verifiable designer merge prerequisite. The plan now specifies all four. The reviewer did not execute commands. The manager observed 356 passing Factory tests and 25 passing TFactory tests, plus a Factory dry run with four CLI arms. The local Factory approval gate accepted the declared scope and refused the draft plan. The changed-file quality checks still need work in both repositories before publication.

## Deviations

- The Step 5 rerun uses a separate integration checkout based on Factory main at `594b563`. Both arms use the same harness revision with the verified P1 source-suite, test-writeback and exact-usage checks. The paired report uses the scoped X snapshot, and the budget monitor counts directly observed TFactory usage when terminal relay is delayed.
- The scoped designer continues to use the existing native Claude login and the original TFactory checkout at `9f291ed0`. Generated graph artifacts from the earlier pilot branch are excluded from this rerun.
- The first rerun halted after a CFactory 502 while polling P1 and left a detached TFactory job to reach a scoped terminal state. The retry uses bounded retries for CFactory GETs only, preserves the first run's evidence, and deducts the first arm's full $15 allocation from the original $60 dispatch budget before starting a fresh four-arm comparison.
