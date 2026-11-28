"""Offline-first entry point for the minimum viable campaign slice."""

import argparse
import json
import math
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.e2e import acceptance
from scripts.e2e.cleanup import LiveDelete, sweep
from scripts.e2e.config import CAMPAIGN_CAP_USD, HOSTS
from scripts.e2e.cost import TF_TERMINAL, Budget
from scripts.e2e.evidence import redact, safe_fields
from scripts.e2e.github import GitHub
from scripts.e2e.guard import Guard
from scripts.e2e.journey import STAGES, Journey
from scripts.e2e.probes import matches
from scripts.e2e.registry import Registry
from scripts.e2e.report import pilot_summary, summarize
from scripts.e2e.services import Services, aif_usage_observed, matches_task
from scripts.e2e.stages import LiveOperations, build

SKIPPED_PROBES = {
    "c": {"status": "skipped", "reason": "tampered ingest is disabled in the live mvr slice"},
    "d": {
        "status": "skipped",
        "reason": "an accepted invalid contract could dispatch an unregistered AIF task",
    },
    "e": {"status": "skipped", "reason": "replay could dispatch an unregistered AIF task"},
    "f": {"status": "skipped", "reason": "no isolated empty-diff AIF task is registered"},
    "g": {
        "status": "skipped",
        "reason": "zero usage cannot be forced without changing live telemetry",
    },
    "i": {"status": "skipped", "reason": "no isolated zero-test TF spec is registered"},
    "j": {"status": "skipped", "reason": "stale verdict request could merge an unregistered head"},
    "l": {
        "status": "skipped",
        "reason": "duplicate event delivery could dispatch an unregistered task",
    },
    "m": {
        "status": "skipped",
        "reason": "second repository and card are not registered in this journey",
    },
}


ALIASES = {
    "opus": "claude-opus-5-5",
    "sonnet": "claude-sonnet-5-5",
    "haiku": "claude-haiku-5-5",
    "fable": "claude-fable-5-2",
}


def canonical(model: str) -> str:
    low = model.strip().lower()
    return ALIASES.get(low, low)


# The emitted plan requires a CI secret-scan, and AIFactory adds .gitignore
# itself so parallel waves merge cleanly; both are in scope (Factory#3882).
# The RFC-0005 nix provisioner commits flake.nix/flake.lock from the contract's
# toolchain manifest as a platform deliverable, not a coder edit.
P1_PLAN_FILES = frozenset(
    {
        "wordfreq/cli.py",
        "tests/test_wordfreq.py",
        ".github/workflows/tests.yml",
        ".gitignore",
        "flake.nix",
        "flake.lock",
    }
)


def s3_models(usage: dict[str, Any], head_sha: str) -> dict[str, Any]:
    """Coder and reviewer identities from the usage payload (plan step 8, D7)."""
    phases = usage.get("phaseModels") or {}
    ids = {
        canonical(str(m)) for phase in ("coding", "qa_fixer") for m in phases.get(phase) or [] if m
    }
    evidence = usage.get("qaEvidence") or {}
    raw = (evidence.get("reviewer") or {}).get("model")
    reviewer = canonical(str(raw)) if raw else None
    # On overlap coder_model becomes the reviewer id, so validate's inequality check fails.
    overlap = reviewer is not None and reviewer in ids
    return {
        "runtime_models": bool(ids and reviewer),
        "coder_model": reviewer if overlap else ",".join(sorted(ids)) or None,
        "reviewer_model": reviewer,
        "qa_approved": evidence.get("status") == "approved"
        and evidence.get("reviewed_head") == head_sha,
    }


def selected(journeys: list[str], slice_name: str | None) -> list[Journey]:
    if slice_name == "acceptance-pilot":
        return [
            Journey(project, "cli", "Claude", 1, arm=arm)
            for project in ("P1", "P5")
            for arm in ("current", "pilot")
        ]
    if slice_name == "mvr":
        return [
            *(
                Journey("P1", surface, "Claude", repeat)
                for surface in ("cli", "mcp")
                for repeat in (1, 2)
            ),
            Journey("P5", "cli", "Claude", 1),
        ]
    result = []
    for item in journeys:
        parts = item.split(":")
        if (
            len(parts) != len(("project", "surface", "repeat"))
            or parts[0] not in {"P1", "P5"}
            or parts[1] not in {"cli", "mcp"}
        ):
            raise ValueError("journey must be P1|P5:cli|mcp:repeat")
        repeat = int(parts[2])
        if repeat < 1:
            raise ValueError("repeat must be positive")
        result.append(Journey(parts[0], parts[1], "Claude", repeat))
    return result


def planned_calls(journey: Journey) -> list[str]:
    descriptions = {
        "S1": "guarded GitHub repo create, starter push, three project onboardings",
        "S2": "guarded factory submit of fixture triple",
        "S3": "poll AIF task and usage with budget stop",
        "S4": "read GitHub PR, checks and merge",
        "S5": "guarded factory test at merge SHA, then local hidden suite",
        "X": "read CFactory card timeline",
    }
    if journey.arm == "pilot":
        descriptions["S2"] = "freeze independent acceptance design, then " + descriptions["S2"]
        descriptions["S5"] += ", then frozen acceptance suite"
    label = f"{journey.project} {journey.surface} #{journey.repeat}"
    if journey.arm:
        label += f" [{journey.arm}]"
    return [f"{label}: {stage} {descriptions[stage]}" for stage in STAGES]


def normal_traceability(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep TFactory's derived criterion IDs distinct from the frozen spec IDs."""
    result = []
    for row in rows:
        if not isinstance(row.get("ac_id"), str) or not row["ac_id"].startswith("AC#"):
            continue
        tests = [
            test["test_id"]
            for test in (row.get("tests") or [])
            if isinstance(test, dict) and isinstance(test.get("test_id"), str)
        ]
        passed = row.get("status") == "verified" and bool(tests)
        result.append(
            {
                "ac_id": row["ac_id"],
                "ac_text": row.get("text"),
                "tests": tests,
                "status": "passed" if passed else "not_run",
                **(
                    {}
                    if passed
                    else {"reason": "ordinary TFactory evidence did not verify the criterion"}
                ),
            }
        )
    return result


def pilot_fields(  # noqa: PLR0912, PLR0915
    operations: LiveOperations,
    result: dict[str, Any],
    pins: dict[str, str],
    elapsed: float,
    name: str,
) -> dict[str, Any]:
    data = operations.pilot
    stages = result.get("stage_results") or {}
    design = data.get("design") or {}
    dispatch = data.get("dispatch") or {}
    verification = data.get("verification") or {}
    fixture = data.get("fixture") or {}
    artifacts = fixture.get("artifact_digests") or {}
    finding = data.get("contradiction")
    stop = result.get("stop_stage")
    aif = data.get("aif_usage") or {}
    key = operations._correlation_key
    item = data.get("workitem_observed") or {}
    observed = {}
    terminal = {}
    service_status = {
        "pfactory": {"emitted", "rejected", "discarded"},
        "aifactory": {"completed", "done", "failed", "cancelled", "stopped", "needs_you"},
        "tfactory": TF_TERMINAL,
    }
    expected_ids = {
        "pfactory": {data.get("session_id")},
        "aifactory": {operations._task_id},
        "tfactory": operations._registered_tf,
    }
    role_models = {}
    for service, statuses in service_status.items():
        events = [
            event
            for event in item.get("timeline", [])
            if key
            and item.get("correlation_key") == key
            and event.get("correlation_key") == key
            and event.get("service") == service
            and event.get("status") in statuses
            and any(
                matches_task(event.get("task_id"), identity, service)
                for identity in expected_ids[service]
                if identity
            )
        ]
        unrun = (stop == "S2" and service != "pfactory") or (stop == "S3" and service == "tfactory")
        if unrun or (stop == "S2" and not key):
            terminal[service] = {"status": "unrun"}
        else:
            terminal[service] = bool(events)
            if service == "tfactory":
                for scope, identity in (
                    ("handoff", data.get("handoff_spec")),
                    ("post_merge", data.get("post_merge_spec")),
                ):
                    terminal[f"tfactory_{scope}"] = bool(identity) and any(
                        matches_task(event.get("task_id"), identity, service) for event in events
                    )
        usage = operations.observed_usage(item, service, expected_ids[service])
        amount = usage.get("cost_usd")
        tokens = usage.get("total_tokens")
        if service == "aifactory" and aif_usage_observed(aif):
            amount = max(amount or 0, aif["totalCostUsd"])
            tokens = aif.get("totalTokens")
        if service == "pfactory":
            pf_usage = data.get("pf_usage") or {}
            pf_cost = pf_usage.get("cost_usd")
            if type(pf_cost) in {float, int} and 0 <= pf_cost < float("inf"):
                amount = max(amount or 0, pf_cost)
            counts = (pf_usage.get("input_tokens"), pf_usage.get("output_tokens"))
            if all(type(count) is int and count >= 0 for count in counts):
                tokens = sum(counts)
        observed[service] = {
            "status": "unrun" if unrun else ("known" if amount is not None else "missing"),
            "cost_usd": amount,
            "tokens": tokens,
        }
        receipt = (events[-1].get("usage") or {}) if events else {}
        if not receipt and service == "pfactory":
            receipt = data.get("pf_usage") or {}
        role_models[service] = (
            {
                "status": "executed",
                "provider": receipt.get("provider"),
                "model": receipt.get("model"),
            }
            if receipt.get("model")
            else ("unrun" if unrun else "unknown")
        )
    qa = (aif.get("qaEvidence") or {}).get("reviewer") or {}
    role_models["reviewer"] = (
        {"status": "executed", "provider": qa.get("provider"), "model": canonical(qa["model"])}
        if qa.get("model")
        else ("unrun" if stop == "S2" else "unknown")
    )
    coder = (stages.get("S3") or {}).get("coder_model")
    if not coder and stop == "S3":
        reported = {
            model
            for phase in ("coding", "qa_fixer")
            for model in (aif.get("phaseModels") or {}).get(phase, [])
        }
        coder = canonical(reported.pop()) if len(reported) == 1 else None
    provider = None
    if coder:
        providers = aif.get("byProvider") or aif.get("by_provider") or {}
        if len(providers) == 1:
            provider = next(iter(providers))
    role_models["coder"] = (
        {"status": "executed", "provider": provider, "model": coder}
        if coder
        else ("unrun" if stop == "S2" else "unknown")
    )
    design_usage = design.get("usage") or {}
    if operations.journey.arm == "pilot":
        cost = design_usage.get("cost_usd")
        observed["design"] = {
            "status": "unrun"
            if design.get("status") == "not_run"
            else ("known" if cost is not None else "missing"),
            "cost_usd": cost,
            "tokens": design_usage.get("total_tokens"),
        }
    trace = verification.get("traceability") or [
        {
            "ac_id": row["ac_id"],
            "tests": row["tests"],
            "val_level": "VAL-0",
            "status": "not_run",
            "reason": row["reason"] or "candidate verification did not run",
        }
        for row in design.get("criteria", [])
    ]
    if operations.journey.arm == "current":
        trace = data.get("normal_traceability") or []
    if operations.journey.arm == "pilot" and not verification:
        reason = "confirmed P5 contradiction" if stop else "journey did not reach verification"
        verification = {"status": "not_run", "reason": reason}
        if not trace and fixture:
            trace = [
                {
                    "ac_id": f"AC-{index}",
                    "ac_text": text,
                    "tests": [],
                    "val_level": "VAL-0",
                    "status": "not_run",
                    "reason": reason,
                }
                for index, text in enumerate(
                    acceptance.criteria_in(operations._design_inputs["spec_text"]), 1
                )
            ]
    pilot = {
        "arm": operations.journey.arm,
        "work_item": key or name,
        "pins": {
            **pins,
            "base_tree": fixture.get("base_tree"),
            "spec_digest": artifacts.get("spec"),
            "artifacts_digest": acceptance.digest(json.dumps(artifacts, sort_keys=True).encode())
            if artifacts
            else None,
            "profile_digest": fixture.get("execution_profile_digest"),
            "design_base_sha": design.get("base_sha"),
            "bundle_digest": design.get("bundle_digest"),
            "merge_sha": dispatch.get("merge_sha"),
            "tested_sha": verification.get("tested_sha"),
        },
        "runtime_roles": role_models,
        "usage": observed,
        "terminal_event": terminal,
        "elapsed_seconds": elapsed,
        "design_elapsed_seconds": design.get("wall_seconds", design.get("elapsed_seconds")),
        "followup_elapsed_seconds": verification.get("elapsed_seconds"),
        "design_cost_usd": design_usage.get("cost_usd"),
        "followup_cost_usd": 0 if verification.get("status") == "completed" else None,
        "traceability": trace,
        "stop_stage": stop,
        "stop_reason": finding.get("reason") if stop else None,
        "contradiction": finding,
        "handbacks": sum(
            event.get("status") == "handback"
            for event in item.get("timeline", [])
            if event.get("correlation_key") == key
            and event.get("service") == "tfactory"
            and any(
                matches_task(event.get("task_id"), identity, "tfactory")
                for identity in operations._registered_tf
            )
        ),
        "hidden_green": data.get("hidden_green"),
        "accepted_build": (
            operations.journey.project == "P1"
            and bool((stages.get("S4") or {}).get("merged_by_service"))
            and bool((stages.get("S5") or {}).get("hidden_green"))
            and (stages.get("S5") or {}).get("validated") is not False
        ),
        "infra_failure": result["status"] != "passed"
        and (result.get("failure") != "AssertionError" or result.get("stop_unconfirmed") is True),
        "actionable_findings": [
            {
                "criterion_id": row["ac_id"],
                "stage": "S5",
                "reason": row.get("reason"),
                "kind": "independent_test_failure",
            }
            for row in trace
            if row["status"] == "failed"
        ],
    }
    # Only bindings and validated runner metadata enter the evidence writer.
    return {
        "pilot": pilot,
        "acceptance_binding": {
            "approved_artifact_digests": artifacts,
            "base_sha": fixture.get("base_sha"),
            "design": design,
            "dispatch": dispatch,
            "verification": {**verification, "traceability": trace},
            "controls": data.get("controls"),
            "no_merge": data.get("no_merge"),
        },
    }


def run_live(  # noqa: PLR0912, PLR0913, PLR0915
    runs: list[Journey],
    campaign: str,
    evidence_root: Path,
    cap_usd: float = CAMPAIGN_CAP_USD,
    *,
    designer_checkout: Path | None = None,
    designer_python: Path | None = None,
) -> list[dict[str, Any]]:
    pilot = any(journey.arm for journey in runs)
    if not math.isfinite(cap_usd) or cap_usd <= 0:
        raise ValueError("campaign cap must be finite and positive")
    pins = {}
    fixture_pairs: dict[str, Any] = {}
    designer = None
    if pilot:
        if runs != selected([], "acceptance-pilot") or cap_usd > CAMPAIGN_CAP_USD:
            raise ValueError("acceptance pilot requires its four journeys and at most $60")
        if designer_checkout is None or designer_python is None:
            raise ValueError("pinned designer checkout and interpreter are required")
        checkout = designer_checkout.resolve(strict=True)
        # Keep the venv launcher path: resolving its symlink would bypass the backend environment.
        interpreter = designer_python.absolute()
        if not interpreter.is_file():
            raise ValueError("pinned designer interpreter unavailable")
        pins = {
            "harness_revision": acceptance.clean_revision(Path(__file__).resolve().parents[2]),
            "designer_revision": acceptance.clean_revision(checkout),
        }
        if not (checkout / "apps" / "backend" / "agents" / "acceptance_design.py").is_file():
            raise ValueError("pinned TFactory checkout has no acceptance designer")
        designer = acceptance.Design(checkout, interpreter, pins["designer_revision"])
    registry = Registry(campaign, evidence_root)
    github = GitHub()
    services = Services(registry=registry)
    guard = Guard(registry, github.read_repo, services.read_resource)
    for service, path in {
        "aifactory": "/api/mcp-stdio/projects",
        "pfactory": "/api/mcp-stdio/projects",
        "tfactory": "/api/mcp-stdio/projects",
        "cfactory": "/api/workitems",
    }.items():
        if services._request(service, "GET", path) is None:
            raise RuntimeError(f"{service} authentication preflight returned no data")
    budget = Budget(guard, cap_usd)
    rows = []
    day = datetime.now(UTC).strftime("%Y%m%d")
    for journey in runs:
        if pilot and budget.blocked:
            rows.append(
                {
                    "project": journey.project,
                    "surface": journey.surface,
                    "model": journey.model,
                    "repeat": journey.repeat,
                    "status": "not_run",
                    "failure_detail": "previous journey stop unconfirmed",
                    "pilot": {"arm": journey.arm, "pins": pins, "infra_failure": True},
                }
            )
            continue
        name = f"e2e-{day}-{journey.project}-{time.time_ns()}"
        with tempfile.TemporaryDirectory(prefix="factory-e2e-work-") as temp:
            operations = LiveOperations(journey, guard, services, github, Path(temp) / name)
            if pilot:
                operations.designer = designer
                operations.fixture_pairs = fixture_pairs
            started = time.monotonic()
            stages = build(journey, guard, operations, name)

            def p5_stop(
                stage: str,
                row: dict[str, Any],
                operations: LiveOperations = operations,
                name: str = name,
            ) -> dict[str, Any]:
                finding = services.contradiction(stage, row)
                if finding is None:
                    return {}
                pulls = github.pull_requests(f"olafkfreund/{name}")
                # GitHub list rows do not reliably expose merged; read each PR independently.
                merged = any(
                    github.request(
                        "GET", f"/repos/olafkfreund/{name}/pulls/{int(pr['number'])}"
                    ).get("merged")
                    is not False
                    for pr in pulls
                )
                operations.pilot["contradiction"] = finding
                operations.pilot["no_merge"] = not merged
                if stage == "S2" and not operations._task_id and not operations._correlation_key:
                    operations._dispatch_pending = False
                return {"contradiction": finding, "no_merge": not merged}

            def readback(  # noqa: PLR0911, PLR0912, PLR0915
                stage: str,
                surface: dict[str, Any],
                operations: LiveOperations = operations,
                name: str = name,
                project: str = journey.project,
            ) -> dict[str, Any]:
                if stage == "S1":
                    live_repo = operations.github.read_repo(f"olafkfreund/{name}")
                    if live_repo is None:
                        raise RuntimeError("campaign repository unavailable")
                    repo = guard.check(
                        "github",
                        "repo",
                        live_repo["node_id"],
                    )
                    for service, identity in operations.projects.items():
                        guard.check(service, "project", identity)
                    guard.check("cfactory", "card", name)
                    return {
                        **surface,
                        "registered": bool(repo),
                        "branch_protection": bool(github.main_protection(f"olafkfreund/{name}")),
                        "projects": dict.fromkeys(operations.projects, 1),
                        "cards": 1,
                    }
                if stage == "S2":
                    session = (
                        services.read_resource(
                            "pfactory", "session", str(surface.get("session_id", ""))
                        )
                        if surface.get("session_id") or not pilot
                        else None
                    )
                    task = (
                        services.read_resource("aifactory", "task", str(surface.get("task_id", "")))
                        if surface.get("task_id")
                        else None
                    )
                    review = (session or {}).get("review") or {}
                    findings = review.get("findings") or []
                    confirmed = {}
                    if pilot:
                        operations.pilot["session_id"] = (session or {}).get("id")
                        operations.pilot["pf_usage"] = (session or {}).get("usage")
                        if (
                            project == "P5"
                            and session
                            and not task
                            and not surface.get("task_id")
                            and services.contradiction("S2", session)
                        ):
                            guard.check("pfactory", "session", str(session["id"]))
                            if not services.task_ids(operations.projects["aifactory"], strict=True):
                                confirmed = p5_stop("S2", session)
                    return {
                        **surface,
                        **confirmed,
                        "ingested": bool(session),
                        "approved": bool(session and session.get("status") == "emitted"),
                        "emitted": bool(session and session.get("status") == "emitted"),
                        "from_plan": bool(task),
                        "review_findings": len(findings),
                        "needs_you": bool(
                            session
                            and (
                                session.get("status") == "rejected"
                                or surface.get("outcome") == "rejected"
                            )
                        ),
                    }
                if stage == "S3":
                    task_id = str(surface["task_id"])
                    task = services.read_resource("aifactory", "task", task_id) or {}
                    if task.get("id") != task_id:
                        raise RuntimeError("AIF task read-back mismatch")
                    if pilot and project == "P5" and surface.get("status") == "needs_you":
                        guard.check("aifactory", "task", task_id)
                        execution = services.task_status(task_id)
                        confirmed = (
                            p5_stop("S3", task)
                            if execution.get("is_running") is False
                            and execution.get("queued") is False
                            else {}
                        )
                        return {**surface, "needs_you": True, **confirmed}
                    usage = services.usage(task_id)
                    pr = github.pull_request(f"olafkfreund/{name}")
                    files = github.pull_files(f"olafkfreund/{name}", pr["number"])
                    changed = {row["filename"] for row in files if row.get("status") != "removed"}
                    code = {
                        path
                        for path in changed
                        if not path.startswith(("intent/", "spec/", "plan/"))
                        and not path.endswith(".lock")
                    }
                    report = services.qa_report(task_id)
                    models = s3_models(usage, str(pr["head"]["sha"]))
                    return {
                        **surface,
                        "terminal": surface.get("status") == "completed",
                        "green": task.get("status") in {"done", "human_review"}
                        and bool(report)
                        and models["qa_approved"],
                        "code_diff": bool(code),
                        "plan_files_only": code <= P1_PLAN_FILES,
                        "review_recorded": bool(report and report.get("exists"))
                        and models["qa_approved"],
                        "runtime_models": models["runtime_models"],
                        "coder_model": models["coder_model"],
                        "reviewer_model": models["reviewer_model"],
                        "cost_usd": usage.get("cost_usd", 0),
                    }
                if stage == "S4":
                    pr = github.pull_request(f"olafkfreund/{name}")
                    sha = pr.get("merge_commit_sha")
                    checks = github.check_runs(f"olafkfreund/{name}", str(sha))
                    successful = [
                        row
                        for row in checks.get("check_runs", [])
                        if row.get("name") == "tests"
                        and row.get("conclusion") == "success"
                        and row.get("head_sha") == sha
                    ]
                    if pilot and pr.get("merged") and sha == surface.get("merge_commit_sha"):
                        operations.bind_merge(str(sha))
                    return {
                        **surface,
                        "merged_by_service": bool(
                            pr.get("merged")
                            and str((pr.get("merged_by") or {}).get("login", "")).endswith("[bot]")
                        ),
                        "checks_green": bool(successful),
                        "triple_linked": all(
                            path in str(pr.get("body") or "")
                            for path in ("intent/", "spec/", "plan/")
                        ),
                        "merged_head": sha,
                        "checked_head": sha if successful else None,
                    }
                if stage == "S5":
                    verdict = services.verdict(str(surface["spec_id"]))
                    if verdict is None:
                        raise RuntimeError("TF verdict read-back unavailable")
                    rows = verdict["verdicts"].get("verdicts", [])
                    required = {
                        "coverage_delta_pct",
                        "stability",
                        "mutation",
                        "ci_parity",
                        "confidence",
                    }
                    complete = bool(rows) and all(
                        required <= set(row.get("signals_summary") or {}) for row in rows
                    )
                    if (
                        pilot
                        and operations.journey.arm == "current"
                        and verdict["verdict_sha"] == surface.get("merge_sha")
                    ):
                        operations.pilot["normal_traceability"] = normal_traceability(
                            services.acceptance_fidelity(str(surface["spec_id"]))
                        )
                    return {
                        **surface,
                        "verdict_sha": verdict["verdict_sha"],
                        "signals": len(required) if complete else 0,
                    }
                if stage == "X":
                    key = str(surface.get("correlation_key") or "")
                    observed = services.timeline(key)
                    workitem = services.workitem(key)
                    events = (observed or {}).get("events", [])
                    times = [event.get("updated_at") for event in events]
                    slices = [
                        (workitem or {}).get(service, {}).get("usage") or {}
                        for service in ("pfactory", "aifactory", "tfactory")
                    ]
                    costs = [float(item.get("cost_usd") or 0) for item in slices]
                    token_row = next(
                        (
                            row
                            for row in services.tokens().get("by_work_item", [])
                            if row.get("correlation_key") == key
                        ),
                        None,
                    )
                    aif_cost = (
                        services.usage(str(surface.get("task_id")))["cost_usd"]
                        if (surface.get("task_id"))
                        else 0
                    )
                    anomalies = services.anomalies()
                    if pilot and workitem and workitem.get("correlation_key") == key:
                        operations.pilot["workitem_observed"] = workitem
                    return {
                        **surface,
                        "events_ordered": bool(events) and times == sorted(times),
                        "registry_filtered": bool(
                            key and observed and observed.get("correlation_key") == key
                        ),
                        "cost_reconciled": bool(
                            token_row
                            and costs[1]
                            and abs(sum(costs) - float(token_row["cost_usd"]))
                            <= max(sum(costs) * 0.01, 0.01)
                            and abs(costs[1] - float(aif_cost)) <= max(costs[1] * 0.05, 0.01)
                        ),
                        "no_card_anomaly": not any(
                            item.get("correlation_key") == key for item in anomalies
                        ),
                    }
                return surface

            try:
                result = journey.run(
                    stages,
                    budget,
                    name,
                    readback=readback,
                    usage=services.usage,
                    remote=(services.stop, services.stop_status),
                    **(
                        {
                            "monitor": operations.monitor,
                            "tf_remote": (operations.tf_stop, operations.tf_stop_status),
                        }
                        if pilot
                        else {}
                    ),
                )
                result["status"] = "passed"
            except Exception as exc:  # noqa: BLE001
                result = {
                    "project": journey.project,
                    "surface": journey.surface,
                    "model": journey.model,
                    "repeat": journey.repeat,
                    "status": "cap_confirmed"
                    if str(exc) == "journey cap reached; remote stop confirmed"
                    else "failed",
                    "failure": type(exc).__name__,
                    # Redacted message only (tokens, bearer values); needed to triage live runs.
                    "failure_detail": str(redact(str(exc)))[:700],
                    "failure_stage": getattr(exc, "e2e_stage", None),
                    "stage_results": getattr(exc, "e2e_stage_results", None),
                    "cost_usd": getattr(exc, "e2e_cost_usd", None),
                }
                if operations.hidden_skip_reason and not pilot:
                    result["status"] = "skipped"
                    result["stage_results"] = {
                        "S5": {"status": "skipped", "reason": operations.hidden_skip_reason}
                    }
            if pilot:
                if name in budget.blocked:
                    result["stop_unconfirmed"] = True
                result.update(
                    pilot_fields(operations, result, pins, time.monotonic() - started, name)
                )
            result["probes"] = {key: dict(value) for key, value in SKIPPED_PROBES.items()}
            for key, outcome in operations.probes.items():
                result["probes"][key] = {
                    "status": "passed" if matches(key, **outcome) else "failed",
                    "reason": outcome["reason"],
                }
            rows.append(result)
    return rows


def main(argv: list[str] | None = None) -> int:  # noqa: PLR0912, PLR0915
    parser = argparse.ArgumentParser()
    parser.add_argument("command", nargs="?", choices=["sweep"])
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--journey", action="append", default=[])
    choice.add_argument("--slice", choices=["mvr", "acceptance-pilot"])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--live", action="store_true")
    parser.add_argument("--cap-usd", type=float, default=CAMPAIGN_CAP_USD)
    parser.add_argument("--cap-test", action="store_true")
    parser.add_argument("--designer-checkout", type=Path)
    parser.add_argument("--designer-python", type=Path)
    parser.add_argument("--campaign", default=datetime.now(UTC).strftime("e2e-campaign-%Y-%m-%d"))
    parser.add_argument("--evidence-root", type=Path, default=Path("evidence"))
    args = parser.parse_args(argv)
    if not math.isfinite(args.cap_usd) or args.cap_usd <= 0:
        parser.error("--cap-usd must be finite and positive")
    if args.command == "sweep":
        registry = Registry(args.campaign, args.evidence_root)
        github = GitHub()
        services = Services(registry=registry)
        guard = Guard(registry, github.read_repo, services.read_resource)
        actions = sweep(
            registry, guard, LiveDelete(services, github, registry), dry_run=not args.live
        )
        print(json.dumps(actions, indent=2))  # noqa: T201
        return 0 if all(row["action"] != "failed" for row in actions) else 1
    if not args.journey and not args.slice and not args.cap_test:
        parser.error("--journey or --slice is required")
    runs: list[Journey] = []
    try:
        runs = selected(args.journey, args.slice)
    except ValueError as exc:
        parser.error(str(exc))
    pilot = args.slice == "acceptance-pilot"
    if pilot:
        if args.cap_test or args.cap_usd > CAMPAIGN_CAP_USD:
            parser.error("acceptance pilot requires its four journeys and at most $60")
        if args.live and not (args.designer_checkout and args.designer_python):
            parser.error("live acceptance pilot requires --designer-checkout and --designer-python")
    if args.cap_test:
        if not args.live:
            parser.error("--cap-test requires --live")
        runs = [Journey("P1", "cli", "Claude", 1)]
    if args.live:
        live_rows = run_live(
            runs,
            args.campaign,
            args.evidence_root,
            0.01 if args.cap_test else args.cap_usd,
            **(
                {
                    "designer_checkout": args.designer_checkout,
                    "designer_python": args.designer_python,
                }
                if pilot
                else {}
            ),
        )
        path = args.evidence_root / args.campaign / "run.meta.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        evidence = [
            safe_fields(
                row,
                {
                    "project",
                    "surface",
                    "model",
                    "repeat",
                    "status",
                    "failure",
                    "failure_detail",
                    "failure_stage",
                    "stage_results",
                    "probes",
                    "expected_stop",
                    "pilot",
                    "acceptance_binding",
                    "stop_unconfirmed",
                },
            )
            for row in live_rows
        ]
        path.write_text(json.dumps({"journeys": evidence, "hosts": HOSTS}, sort_keys=True) + "\n")
        print(json.dumps(pilot_summary(live_rows) if pilot else summarize(live_rows), indent=2))  # noqa: T201
        expected = "cap_confirmed" if args.cap_test else "passed"
        return 0 if all(row["status"] == expected for row in live_rows) else 1
    rows: list[dict[str, Any]] = []
    if pilot:
        print(f"Acceptance pilot allocation: ${args.cap_usd:g} across {len(runs)} journeys")  # noqa: T201
    for run in runs:
        for call in planned_calls(run):
            print(call)  # noqa: T201
        rows.append(
            safe_fields(
                {
                    "project": run.project,
                    "surface": run.surface,
                    "model": run.model,
                    "repeat": run.repeat,
                    "status": "planned",
                    **({"pilot": {"arm": run.arm}} if pilot else {}),
                },
                {"project", "surface", "model", "repeat", "status", "pilot"},
            )
        )
    path = args.evidence_root / args.campaign / "run.meta.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"journeys": rows, "hosts": HOSTS}, sort_keys=True) + "\n")
    print(json.dumps(summarize(rows), indent=2))  # noqa: T201
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
