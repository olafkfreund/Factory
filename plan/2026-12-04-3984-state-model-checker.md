---
status: approved
approved_digest: d507fd6cba6af032
spec_digest: 1ada714489a99a22
issue: 3984
spec: spec/2026-12-04-3984-state-model-checker.md
tiers:
  1: "heavy — graph completeness and fairness decide whether a proof is valid"
  2: "heavy — changes the production artifact approval decision seam"
  3: "heavy — executes committed model runners across a trust boundary"
  4: "heavy — changes ledger coverage and records new proof"
  5: "heavy — binds the card check to a pinned engine and production inputs"
reviewers:
  - claude (plan) # Check graph semantics, source ownership and the ledger trust boundary.
  - claude (diff) # Check the completed hub diff against the approved behavior.
files:
  - plan/2026-12-04-3984-state-model-checker.md
  - NOTICE
  - scripts/check_artifact_approvals.py
  - scripts/model_check_artifact_approval.py
  - scripts/models/artifact-approval.json
  - shared/factory-cli/README.md
  - shared/factory-cli/factory_cli/__main__.py
  - shared/factory-cli/factory_cli/mcp_server.py
  - shared/factory-cli/factory_cli/model_checker.py
  - shared/factory-cli/factory_cli/model_report.py
  - shared/factory-cli/factory_cli/verification.py
  - shared/factory-cli/factory_cli/verification_models.py
  - shared/factory-cli/tests/test_factory_cli.py
  - shared/factory-cli/tests/test_model_checker.py
  - shared/factory-cli/tests/test_verification.py
  - shared/factory-cli/tests/test_verification_models.py
  - tests/test_check_artifact_approvals.py
  - tests/test_model_check_artifact_approval.py
  - verify/ledger.tsv
  - verify/history.tsv
  - verify/red/approved-artifact-integrity.txt
  - verify/red/model-artifact-approval.txt
dependencies: []
---

# Plan for bounded checking of Factory state transitions

Use one importable engine and two models wired to their repositories' own production decisions. A complete result is evidence for the stated model, finite inputs and fairness assumptions. The Factory change ships the engine, runner and approval model. The CFactory companion uses the merged engine pin and has a separate issue, branch, approved scope, backend checks and evidence in CFactory. A hub merge alone does not complete the companion delivery.

## Steps

1. Add `shared/factory-cli/factory_cli/model_checker.py` and `tests/test_model_checker.py`. Represent immutable canonical model states, ordered initial states, and ordered named actions over finite parameters. An action declares its precondition and postcondition and returns a typed accepted state or typed refusal carrying the observed state. Use breadth-first discovery with parent edges. Evaluate invariants on discovery, including initial states. Evaluate preconditions and actual attempts at every explored state, including forbidden attempts. Recognized refusal on an expected forbidden action must leave state unchanged. Accept only real bool predicates, and report unexpected exceptions, invalid states, precondition mismatches and failed postconditions as failures with shortest deterministic traces. Preserve every accepted edge, including waits and revisits. A state without accepted edges is an unexpected deadlock unless it is explicitly terminal. Evaluate fairness only on a complete graph. For each trigger/goal obligation, use multi-source BFS on a two-phase graph from initial states to a cyclic SCC with an outstanding obligation. Switch phases at any non-goal trigger, including an initial state at zero cost, while allowing the search to continue toward later triggers. A trigger that already meets its goal is satisfied immediately. Prune goal states after the trigger. This minimizes the complete prefix across all triggers. Weak fairness is by named action group. A group is enabled when an accepted edge in the **full** graph belongs to it. An avoiding SCC must contain an internal edge taking the group or a state disabling it. Return the shortest prefix to a qualifying SCC with deterministic BFS tie breaks and a concrete closed walk visiting the required witnesses. Add synthetic stuttering only to permitted terminal states for the liveness analysis. Bound exploration to 20,000 states, 250,000 attempts, depth 64 and 30 seconds by default. Accept lower positive integers, reject booleans, and use a monotonic deadline through exploration and progress analysis. If progress analysis times out after the graph is built, report bounded with progress undecided. At the depth frontier continue checking edges to known states. If a limit prevents required work, report bounded with progress undecided. A discovered failure stays a failure. Reserve sampled for explicit example runs. Add tests for competing routes, multiple initial states, a nearer trigger with a longer violating route, simultaneous trigger and goal, revisit edges, exact booleans, refusal mutation, errors, dead ends, unfair and fair cycles, a fairness-enabling edge leaving the avoiding graph, and each cutoff. Attribute the pinned upstream `skills/100x/assets/property-checker.mjs` in NOTICE at the verified revision `b147169877c1f0036d773163e085feeeb9616174`.
   Deps: none.
   Traps: An edge leaving the avoiding graph still enables its fairness group. Do not collapse equal-target edges with different group identities. Capture a failing regression before implementation.

2. Extract the stamp decision from `scripts/check_artifact_approvals.py:295-341` as a deterministic helper over the selected artifact and its predecessor chain. Keep reads, path/link validation and atomic writes in the existing wrapper. Preserve the exact decision order: invalid status, already approved without backfill, link/path validation and parse errors, draft predecessor, upstream findings, then write. Do not load the predecessor chain before the current artifact's status checks. Preserve exact refusal text, exception behavior and CLI exit codes. In `scripts/model_check_artifact_approval.py` and `scripts/models/artifact-approval.json`, call the real decision helper to accept or refuse and the production stamp renderer to apply. Observe validity using `check_one` in a private fixture. Use one intent, spec and plan of one valid slug, two body versions per stage, covered edits at each stage and a deviation edit on the plan, approvals and backfills for each stage, and a phase change to stable bodies with explicit waits. Classify the observed refusal in the adapter and verify unchanged text while preserving production refusal strings. Independently assert upstream validity preconditions, content-bound approval, and freshness after body or predecessor changes. Start liveness at stable bodies and group each stage's approve/backfill actions as its next approval, so waits can recur only fairly. Add fixture and legacy parity tests to `tests/test_model_check_artifact_approval.py` and `tests/test_check_artifact_approvals.py`. Run the checker self-test and existing artifact tests, including repair of a stale spec/plan and mode-preserving write. Add parity cases for invalid status or already-approved with a malformed predecessor, wrong/missing links, malformed linked content, draft predecessor and stale upstream findings. Capture the expected trace for a seeded bypass of predecessor enforcement in a disposable checkout.
   Deps: 1.
   Traps: Changing `scripts/check_artifact_approvals.py` changes the prior sampled ledger property's covered hash. Record its refreshed compatible red proof and green run in step 4. Keep expected model rules independent of computed stamps.

3. Add `verification_models.py` as the CLI/MCP adapter without importing it from `verification.py`. Register exactly `scripts/models/artifact-approval.json` and `scripts/models/cfactory-card-lifecycle.json`, each with the expected ID, owning ledger property and exact fixed argv beginning with `python3 -I` and runner `scripts/model_check_artifact_approval.py` or `scripts/model_check_cfactory_card.py`. Descriptors are data with a version and ID. They cannot select Python modules, commands or directories. Bind MCP `model_check` to the startup checkout and add `factory verify model-check <model-file>` with optional lower state, transition, depth and seconds limits. Before a run, require the expected property with the committed descriptor, runner and declared coverage, and compare both working bytes and staged entries to HEAD. Require the committed row's exact registered runner argv and exhaustive level. Refuse unsafe paths, wrong types and definitions outside the registry. Run the fixed runner inside the ledger's exact snapshot, passing only validated limit flags. Make capture and timeout separate in `verification.py:386-438` so a 30-second model run can use the existing 60-second outer safety timeout while mutation retains its five-second run limit. A runner uses an explicit snapshot-relative import path for repository code and emits one versioned JSON object with the model ID, effective limits, literal exhaustive flag, assurance, explored counts, outcomes and trace. Put the registry and shared schema validator in the dependency-free `model_report.py` so the ledger and local adapter can both import them without a cycle. Attach the verified Git commit in the parent. For both interfaces validate the model ID, effective limits, assurance and completion, outcomes and exit convention. Encode witnesses compactly and treat oversized output as an error. Registered ledger rows use the fixed runner directly with no flags inside the snapshot, then validate the same report against the full default bounds and bind the tested commit in the ledger event. Preserve the legacy exhaustive validator for unrelated properties. Complete passing results exit zero, counterexamples or incomplete results exit one, and rejected inputs or malformed reports exit two. An outer timeout represents incomplete exploration, never a pass. Test the normal CLI and MCP entry points, bound startup checkout, unsafe paths including symlinks, dirty/staged data, result parsing and timeout handling. Document the trusted local API, limits and interpretation in `shared/factory-cli/README.md`.
   Deps: 2.
   Traps: Never import a user-provided file or run a command read from the descriptor. Host check-only module stays independent of model execution. Capture the failing regression before wiring the boundary.

4. In `verification.py:157-164,278-319` admit `apps/backend/cfactory/` as one extra covered prefix and use the applicable rule's coverage for touched-file checks without a different prefix filter. Preserve the existing protected artifact paths and hosted based-on-main check-only behavior. Reject wrong-model, wrong-limit and false-pass reports even when exit is zero and exhaustive is true. Test a stale edit to a card source path and rejection of unrelated roots. Stage approval model and committed descriptor with its exhaustive ledger rule, cover its engine, report validator, script, `scripts/check_artifact_approvals.py` and `scripts/selftest_report.py`, and create compatible red evidence from the seeded failure's real report. Refresh the existing artifact integrity property using the existing mutation pilot and green check when covered files change. Commit rule definitions and red proofs first, then run `factory verify run model-artifact-approval --note 'Explored the committed approval model and replayed its red control'` and the existing sampled rule, and commit generated rows/history separately. Run Factory CLI and relevant hub tests, Ruff, strict mypy, artifact check and exact-head ledger check. Post-approval evidence and review triage go under the existing digest-excluded Deviations section on this checkout. Publish and merge the hub PR only with green CI, preserving the tested commit ancestry.
   Deps: 3.
   Traps: A bounded child must never refresh an exhaustive row to holds. The approval checker excludes only Deviations from its digest on this checkout. Capture the failing coverage or ledger regression before changing validation.

5. After the Factory merge, deliver the CFactory companion on `origin/dev`, with linked issue and its own approved artifacts. The companion plan owns `scripts/model_check_cfactory_card.py`, `scripts/models/cfactory-card-lifecycle.json`, its model tests, evidence in `verify/`, test-only Factory requirement in `scripts/models/requirements-model-check.txt` included by `tests/requirements-test.txt`, the existing Backend pytest workflow to verify the pin and check evidence as data, and the planning-board guide. Pin the merged Factory Git revision. Use the companion test virtual environment for both the installed Factory recorder and child `python3 -I`. Commit the expected Factory revision and engine file digests in the companion descriptor. Before each exploration, compare installed distribution VCS provenance and actual engine and report validator bytes to the pins, report the matched identity, and fail on mismatch. Use the same check in backend CI. Record interpreter and installed versions of the model's CFactory runtime dependencies. Existing requirement ranges are a stated environment limit, and a clean install must pass backend compatibility checks. Keep unrelated production requirements out of this change. The runner must explicitly import `cfactory` from the snapshot's `apps/backend` and verify that the loaded `card_intake.py` and production status helpers are in that snapshot, including `cfactory/status_taxonomy.py` and `cfactory/_contracts/factory_contracts/`. Cover those paths. The `factory_common.logsafe` import is outside the checked transition decisions. Exercise current `refuse_reason`, `pending_stages` and `card_status_for` on real `Card` and `WorkItem` instances. Model admission, stage records and board projection using a finite space of tier/project presence, correlation and plan/code/test state, plus representative running, success, failure and stuck input events. Dispatch and completion are model inputs using the production stage values and record vocabulary. The report identifies these modeled record changes as environmental inputs and excludes production persistence and orchestration. Verify that tests need a completed build and correlation, dispatched stages refuse repeats, unfinished work never projects a verdict and the selected failure/stuck state projects to blocked. Name the terminal completion event group for each in-flight stage and check eventual settle under weak fairness. Use no database, upstream calls, manual moves or retry orchestration. Populate `model-cfactory-card-lifecycle` with coverage including the committed model descriptor, runner, dependency pin under `scripts/models/` and relevant production files under `apps/backend/cfactory/`. Plant a one-site refusal or projection defect in a disposable checkout and capture its trace, commit red proof and run the exhaustive ledger command from the committed CFactory checkout. Add direct backend tests and verify the bound MCP report locally from that checkout. CFactory has no hosted ledger check today. Add a check-only step to its existing Backend pytest workflow that validates committed evidence with the pinned validator and exact base/head Git objects, fetching the necessary base and history. Verify that required backend CI exercises this data-only step. The companion PR needs its own review, backend pytest and frontend required checks. It targets dev and carries no deployment or promotion.
   Deps: 4.
   Traps: Use the engine from the audited pin. Never import an installed CFactory source copy outside the committed snapshot. The hub artifact's file list scopes the hub only. Confirm the companion's dependency install and source binding before claiming cross-repo proof.

## Tests

- Run the state graph, production adapter and public interface test files, then `pytest -q shared/factory-cli/tests` and the affected hub tests in `tests/`.
- Run `python3 -I scripts/check_artifact_approvals.py --self-test` and `python3 -I scripts/check_artifact_approvals.py --slug 2026-12-04-3984-state-model-checker`. Run Ruff, strict mypy, the local check-only ledger command against test base/head Git objects, and `git diff --check`.
- In each owning repository capture the failing red control and the exhaustive green result with the model ID, bounds and revision. Check that hosted validation consumes evidence only, and wait for both PRs' required CI before calling the delivery complete.

## Rollback

For an unmerged change, abandon its task branch. After merge, roll back the companion engine pin and model before rolling back the hub runner changes. An already established ledger row cannot be silently removed and ledger history stays append-only. Use a reviewed ledger migration if retiring a model. Refresh compatible red and green evidence when a rollback changes covered implementation.

## Deviations

- Step 2 uses private in-memory artifacts and the same production parser, validity check, status refusal and stamp functions as the filesystem wrapper. Repeated fixture writes exceeded the 30-second limit in a full checkout. The in-memory adapter preserves production decisions and leaves path and atomic-write parity to the wrapper tests.

### Evidence

- 1 red: `pytest -q shared/factory-cli/tests/test_model_checker.py` → failed to collect because the engine did not exist.
- 1: `pytest -q shared/factory-cli/tests/test_model_checker.py` → regression checks cover shortest paths, fairness, state identity, predicate failures, refusal behavior and resource cutoffs.
- 2 red: `pytest -q tests/test_model_check_artifact_approval.py` → the requested runner was absent.
- 2: `python3 -I scripts/model_check_artifact_approval.py` → the clean runner explored 1,376 states and 16,512 attempts. The predecessor-bypass control reported the forbidden spec approval with a one-step trace.
- 2: `python3 -I scripts/check_artifact_approvals.py --self-test` → all existing assertions passed. Wrapper parity tests preserve predecessor and parsing diagnostics.
- 3 red: `pytest -q shared/factory-cli/tests/test_verification_models.py` → argparse refused the subcommand before descriptor validation could run.
- 3: The actual MCP server returned an exhaustive result for the bound checkout and refused a traversal descriptor. The CLI, staged and working inputs, invalid reports and outer timeout are also covered by regression checks.
- 4 red: `pytest -q shared/factory-cli/tests/test_verification.py -k stale_edits_to_card_source` → the old touched-file prefix filter silently skipped the changed property.
- 4: `factory verify run model-artifact-approval --note "Explored the committed approval model with its planted control"` → model row reached holds. The prior approval-integrity row also reached holds with a refreshed red proof.
- 4: `pytest -q shared/factory-cli/tests tests/test_artifact_gate.py tests/test_artifact_scope.py tests/test_gate_honesty.py tests/test_check_artifact_approvals.py tests/test_model_check_artifact_approval.py` → 310 tests passed before the final review regressions. Targeted regressions reran after review.
- 4: `python3 -P -m factory_cli.verification check --root . --base-sha <base> --head-sha <head>` → exact-head ledger evidence check passed.
- 5: Pending the hub merge and the companion's own artifact workflow.

### Review triage


- claude-plan r1: 11 findings
- claude-plan r1 F1 [blocker] The CFactory engine pin path falls outside admitted coverage => fixed (step 5 locates the real requirement pin under scripts and includes it from the test requirements)
- claude-plan r1 F2 [blocker] Exhaustive ledger runs would validate less than ad hoc model runs => fixed (steps 3 and 4 share the report validator and require exact runners and default limits)
- claude-plan r1 F3 [blocker] Installed CFactory engine identity was only verified in CI and backend dependencies are ranged => fixed (step 5 checks engine provenance and bytes in the runner and records runtime limits)
- claude-plan r1 F4 CFactory has no hosted ledger validation => fixed (step 5 adds a data-only check to Backend pytest)
- claude-plan r1 F5 Post-approval records would re-enter the digest => fixed (evidence and triage are subsections within Deviations)
- claude-plan r1 F6 Eager predecessor reads change approval error precedence => fixed (step 2 preserves load order and adds exact message and exit parity)
- claude-plan r1 F7 Choosing the first trigger need not yield the shortest liveness prefix => fixed (step 1 specifies a two-phase BFS and competing-trigger regression)
- claude-plan r1 F8 Modeled record effects could be mistaken for production store transitions => fixed (step 5 uses production record values and names effects outside model scope)
- claude-plan r1 F9 A registered descriptor is usable in any trusted checkout containing the matching definitions => rejected: the approved local boundary is the bound trusted checkout and exact model definition; companion production imports must resolve in its snapshot
- claude-plan r1 F10 Approval coverage should name the imported reporter => fixed (step 4 names scripts/selftest_report.py)
- claude-plan r1 F11 The upstream attribution revision was implicit => fixed (step 1 names the verified upstream revision)

- claude-diff r1: 5 findings
- claude-diff r1 F1 The first red control differed from the planned predecessor bypass => fixed (committed the bypass and its one-step trace)
- claude-diff r1 F2 Several graph boundary cases had only manual checks => fixed (added multi-initial, simultaneous trigger and goal, adapter error, grouped revisit and deadline regressions)
- claude-diff r1 F3 Public entry point and dirty working model inputs lacked coverage => fixed (called the real MCP server and added public CLI, bound tool and dirty-input test cases)
- claude-diff r1 F4 More predecessor diagnostic parity cases were needed => fixed (tested exact failure text and exits for wrong, missing, malformed, draft and stale predecessor cases)
- claude-diff r1 F5 Depth cutoff skipped remaining attempts at the frontier => fixed (record the cutoff and finish checking permitted-depth states before returning bounded)
