"""Offline-first entry point for the minimum viable campaign slice."""

import argparse
import json
import math
import os
import sys
import tempfile
import time
from collections.abc import Callable, Set as AbstractSet
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.e2e import acceptance
from scripts.e2e.cleanup import LiveDelete, sweep
from scripts.e2e.config import CAMPAIGN_CAP_USD, HOSTS
from scripts.e2e.cost import TF_TERMINAL, Budget, measured_cost
from scripts.e2e.evidence import (
    RUNTIME_DIAGNOSTIC,
    RUNTIME_SERVICE_ROLES,
    redact,
    runtime_entries,
    safe_fields,
)
from scripts.e2e.github import GitHub, is_commit_sha
from scripts.e2e.guard import Guard
from scripts.e2e.journey import STAGES, Journey
from scripts.e2e.probes import matches
from scripts.e2e.registry import Registry
from scripts.e2e.report import pilot_summary, summarize
from scripts.e2e.services import (
    CFactoryReadUnavailableError,
    Services,
    aif_usage_observed,
    matches_task,
)
from scripts.e2e.stages import LiveOperations, build, p1_writeback_matches

PILOT_TERMINAL = {
    "pfactory": {"emitted", "rejected", "discarded"},
    "aifactory": {"completed", "done", "failed", "cancelled", "stopped", "needs_you"},
    "tfactory": TF_TERMINAL,
}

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

# Packed verify status.json terminal states and the legacy completion states.
TF_RECEIPT_TERMINAL = {
    "triaged",
    "triaged_empty",
    "triager_failed",
    "failed",
    "planner_failed",
    "gen_functional_failed",
    "generated_empty",
    "completed",
    "done",
}


def canonical(model: str) -> str:
    low = model.strip().lower()
    return ALIASES.get(low, low)


P1_SUITE_PATH = "tests/test_wordfreq.py"

# The emitted plan requires a CI secret-scan, and AIFactory adds .gitignore
# itself so parallel waves merge cleanly; both are in scope (Factory#3882).
# The RFC-0005 nix provisioner commits flake.nix/flake.lock from the contract's
# toolchain manifest as a platform deliverable, not a coder edit.
P1_PLAN_FILES = frozenset(
    {
        "wordfreq/cli.py",
        P1_SUITE_PATH,
        ".github/workflows/tests.yml",
        ".gitignore",
        "flake.nix",
        "flake.lock",
    }
)
VERDICT_SIGNALS = {"coverage_delta_pct", "stability", "mutation", "ci_parity", "confidence"}


def _p1_source_suite_verified(
    row: dict[str, Any], merge_sha: object, github: GitHub, workspace: Path
) -> bool:
    suite = row["source_suite"]
    if not (
        isinstance(suite, dict)
        and row.get("verdict") == "accept"
        and row.get("test_file") == suite.get("path") == P1_SUITE_PATH
        and suite.get("source_sha") == merge_sha
        and all(type(suite.get(field)) is int for field in ("returncode", "failed", "executed"))
        and suite["returncode"] == suite["failed"] == 0
        and suite["executed"] > 0
    ):
        return False
    junit = suite.get("junit")
    if not (
        isinstance(junit, str)
        and junit.startswith("findings/")
        and junit.endswith(".xml")
        and "\\" not in junit
        and "\0" not in junit
        and not {"", ".", ".."}.intersection(junit.split("/"))
    ):
        return False
    digest = github.blob_sha256(workspace, merge_sha, P1_SUITE_PATH)
    return digest is not None and suite.get("blob_sha256") == digest


def _p1_verdict_evidence(
    document: object, merge_sha: object, github: GitHub, workspace: Path
) -> dict[str, Any]:
    rows = document.get("verdicts") if isinstance(document, dict) else None
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        return {"signals": 0, "source_suite_verified": False}
    generated = [row for row in rows if "source_suite" not in row]
    complete = bool(generated) and all(
        isinstance(summary, dict) and summary.keys() >= VERDICT_SIGNALS
        for summary in (row.get("signals_summary") for row in generated)
    )
    suites = [row for row in rows if "source_suite" in row]
    return {
        "signals": len(VERDICT_SIGNALS) if complete else 0,
        "source_suite_verified": len(suites) == 1
        and _p1_source_suite_verified(suites[0], merge_sha, github, workspace),
    }


def wip_squashed(commits: list[dict[str, Any]]) -> bool:
    """No pause checkpoint commit survived the merge on the default branch."""
    return not any(
        str(row.get("commit", {}).get("message", "")).startswith("wip: paused for question")
        for row in commits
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


def p1_sources(
    services: Services,
    github: GitHub,
    guard: Guard,
    scope: dict[str, Any],
    qa: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    project, repo, key = (
        scope.get(field) for field in ("tfactory_project", "repo_node_id", "correlation_key")
    )
    if not project or not repo or not key:
        return {}, ["journey"]
    entry = guard.check("tfactory", "project", project)
    if entry["repo_node_id"] != repo:
        return {}, ["project"]
    registered_repo = guard.registry.find("github", "repo", repo)
    if registered_repo is None or registered_repo["full_name"] != scope.get("full_name"):
        return {}, ["repository"]

    pre_spec = str(scope.get("task_id") or "").partition(":")[2]
    post_project, _, post_spec = str(scope.get("post_merge_spec") or "").partition(":")
    if pre_spec and pre_spec == post_spec:
        return {}, ["distinct_specs"]
    listing = services.tf_runs(project)
    base, head = scope.get("reviewed_base"), scope.get("reviewed_head")
    reviewed = qa.get("reviewed_head")
    full_name = registered_repo["full_name"]
    sources = {}
    invalid = []
    for role, spec in (("pre_merge", pre_spec), ("post_merge", post_spec)):
        candidates = [row for row in listing if row.get("spec_id") == spec]
        if (
            not spec
            or (role == "post_merge" and post_project != project)
            or len(candidates) != 1
            or candidates[0].get("project_id") != project
            or candidates[0].get("correlation_key") != key
        ):
            invalid.append(role)
            continue
        identity = f"{project}:{spec}"
        detail = services.read_resource("tfactory", "spec", identity) or {}
        sha = detail.get("source_sha")
        if (
            detail.get("id") != identity
            or detail.get("project_id") != project
            or detail.get("spec_id") != spec
            or detail.get("repo_node_id") != repo
            or not isinstance(sha, str)
            or not sha
        ):
            invalid.append(role)
            continue
        if role == "post_merge":
            source_matches = sha == scope.get("merge_sha")
        else:
            source_matches = (
                is_commit_sha(base)
                and is_commit_sha(head)
                and is_commit_sha(sha)
                and base != sha
                and (head == reviewed or (qa.get("status") == "approved" and sha == reviewed))
                and github.is_ancestor(full_name, base, sha)
                and (
                    github.is_ancestor(full_name, sha, head)
                    if head == reviewed
                    else p1_writeback_matches(
                        github, full_name, sha, head, detail.get("status_json")
                    )
                )
            )
        if not source_matches:
            invalid.append(role)
            continue
        if role == "pre_merge" and guard.registry.find("tfactory", "spec", identity) is None:
            guard.create_resource("spec", "tfactory", repo, detail.copy)
        sources[role] = detail
    return sources, invalid


def tf_receipts(
    workitem: dict[str, Any], key: str, sources: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    if workitem.get("correlation_key") != key:
        return {}
    aliases = {}
    for role, source in sources.items():
        project, spec = source["project_id"], source["spec_id"]
        aliases.update(dict.fromkeys((spec, f"{project}:{spec}", f"{project}/{spec}"), role))
    receipts: dict[str, dict[str, Any]] = {}
    latest: dict[str, datetime] = {}
    for event in workitem.get("timeline", []):
        task = str(event.get("task_id") or "").removeprefix("tf:")
        matched_role = aliases.get(task)
        if (
            matched_role is None
            or event.get("service") != "tfactory"
            or event.get("correlation_key") != key
            or event.get("project_id") not in {None, sources[matched_role]["project_id"]}
            or event.get("status") not in TF_RECEIPT_TERMINAL
            or event.get("phase") in {"worker", "worker_progress", "progress"}
            or event.get("worker") is not None
            or not event.get("id")
            or not event.get("usage")
        ):
            continue
        stamp = event.get("time") or event.get("updated_at")
        if not isinstance(stamp, str):
            continue
        try:
            when = datetime.fromisoformat(stamp)
        except ValueError:
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        if matched_role not in latest or when >= latest[matched_role]:
            latest[matched_role] = when
            receipts[matched_role] = event
    return receipts


def measured(usage: object) -> tuple[int, float] | None:
    if not isinstance(usage, dict):
        return None
    tokens, cost = usage.get("total_tokens"), measured_cost(usage)
    if tokens is None:
        input_tokens, output_tokens = usage.get("input_tokens"), usage.get("output_tokens")
        if (
            type(input_tokens) is int
            and type(output_tokens) is int
            and min(input_tokens, output_tokens) >= 0
        ):
            tokens = input_tokens + output_tokens
    if type(tokens) is int and tokens >= 0 and cost is not None:
        return tokens, cost
    return None


def observe_p1_x(  # noqa: PLR0912, PLR0915
    services: Services,
    github: GitHub,
    guard: Guard,
    scope: dict[str, Any],
    *,
    pilot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    key = str(scope.get("correlation_key") or "")
    task_id = scope.get("task_id")
    aif = services.usage(task_id) if task_id else {}
    raw_qa = aif.get("qaEvidence")
    qa = raw_qa if isinstance(raw_qa, dict) else {}
    reviewed = qa.get("reviewed_head")
    sources, invalid = p1_sources(services, github, guard, scope, qa)
    workitem: dict[str, Any] = {}
    receipts: dict[str, dict[str, Any]] = {}
    token_rows: list[dict[str, Any]] = []
    diagnostics: dict[str, Any] = {}
    if pilot is not None:
        pilot["tf_runtime_readbacks"] = {
            role: {"correlation_key": key, **detail} for role, detail in sources.items()
        }
        workitem, receipts, totals, diagnostics = paired_x_reads(
            services, scope, key, sources, invalid
        )
        token_rows = (totals or {}).get("by_work_item", [])
        if workitem:
            pilot["workitem_reconciled"] = workitem
    else:
        while key and time.monotonic() < scope["deadline"]:
            snapshot = services.workitem(key) or {}
            if time.monotonic() >= scope["deadline"]:
                break
            workitem = snapshot if snapshot.get("correlation_key") == key else {}
            receipts = tf_receipts(workitem, key, sources)
            if invalid or len(receipts) == len(sources):
                break
            remaining = scope["deadline"] - time.monotonic()
            if remaining > 0:
                time.sleep(min(1, remaining))
        if key:
            token_rows = services.tokens().get("by_work_item", [])

    missing = [role for role in ("pre_merge", "post_merge") if role not in receipts]
    mismatches = []
    evidence = {}
    amounts = []
    for role, receipt in receipts.items():
        detail = sources[role]
        usage = (detail.get("status_json") or {}).get("usage")
        source = measured(usage)
        event = measured(receipt["usage"])
        if event is not None:
            amounts.append(event)
        if (
            source is None
            or event is None
            or source[0] != event[0]
            or abs(source[1] - event[1]) > max(event[1] * 0.05, 0.01)
        ):
            mismatches.append(role)
        evidence[role] = {
            "spec_id": detail["id"],
            "source_sha": detail["source_sha"],
            "event_id": receipt["id"],
            "source_tokens": source[0] if source else None,
            "source_cost_usd": source[1] if source else None,
            "receipt_tokens": event[0] if event else None,
            "receipt_cost_usd": event[1] if event else None,
        }
    if receipts and len({row["id"] for row in receipts.values()}) != len(receipts):
        invalid.append("distinct_events")
    token_row = next((row for row in token_rows if row.get("correlation_key") == key), None)
    total = measured(token_row)
    aif_rollup = measured((workitem.get("aifactory") or {}).get("usage"))
    aif_cost = measured_cost(aif)
    pf_usage = (workitem.get("pfactory") or {}).get("usage")
    pf_rollup = measured(pf_usage)
    expected = [*amounts, *(amount for amount in (aif_rollup, pf_rollup) if amount is not None)]
    expected_tokens = sum(tokens for tokens, _ in expected)
    expected_cost = sum(cost for _, cost in expected)
    if (workitem or pilot is None) and (
        aif_rollup is None
        or aif_cost is None
        or not aif_rollup[1]
        or abs(aif_rollup[1] - aif_cost) > max(aif_rollup[1] * 0.05, 0.01)
    ):
        mismatches.append("aifactory")
    if pf_usage is not None and pf_rollup is None:
        mismatches.append("pfactory")
    # A matching subtotal is still incomplete when either receipt is missing.
    if not missing and (
        (total is None and (pilot is None or token_row is not None))
        or (
            total is not None
            and (
                total[0] != expected_tokens
                or abs(total[1] - expected_cost) > max(expected_cost * 0.01, 0.01)
            )
        )
    ):
        mismatches.append("work_item")
    return {
        **diagnostics,
        "cost_reconciled": not (
            missing
            or invalid
            or mismatches
            or diagnostics.get("unavailable_reads")
            or diagnostics.get("missing_reads")
            or diagnostics.get("late_evidence")
        )
        and total is not None,
        "correlation_key": key,
        "reviewed_head": scope.get("reviewed_head"),
        "qa_reviewed_sha": reviewed
        if qa.get("status") == "approved" and is_commit_sha(reviewed)
        else None,
        "writeback_verified": "pre_merge" in sources and reviewed != scope.get("reviewed_head"),
        "tf_receipts": evidence,
        "missing_receipts": missing,
        "receipt_scope_errors": invalid,
        "usage_mismatches": mismatches,
        "work_item_expected_tokens": expected_tokens if not missing else None,
        "work_item_expected_cost_usd": expected_cost if not missing else None,
        "work_item_observed_tokens": total[0] if total else None,
        "work_item_observed_cost_usd": total[1] if total else None,
    }


def paired_x_reads(  # noqa: PLR0912, PLR0915
    services: Services,
    scope: dict[str, Any],
    key: str,
    sources: dict[str, dict[str, Any]],
    invalid: list[str],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, Any] | None, dict[str, Any]]:
    deadline = scope["deadline"]
    workitem: dict[str, Any] = {}
    receipts: dict[str, dict[str, Any]] = {}
    totals: dict[str, Any] | None = None
    proof: dict[str, Any] = {}
    unavailable: list[str] = []
    missing = ["work_item"]
    late = False
    while key and time.monotonic() < deadline:
        observed = scope["budget_poll"](check_deadline=False)
        unavailable, missing = [], []
        proof, workitem, receipts, totals = {}, {}, {}, None
        if observed.workitem_status == "unavailable":
            unavailable.append("work_item")
        elif observed.workitem is None:
            missing.append("work_item")
        if time.monotonic() >= deadline:
            late = observed.workitem is not None
            break
        if observed.workitem is not None:
            workitem = observed.workitem
            receipts = tf_receipts(workitem, key, sources)
            if invalid:
                break
        if workitem and len(receipts) == len(sources):
            reads: tuple[tuple[str, Callable[[], Any]], ...] = (
                ("timeline", lambda: services.timeline(key, paired=True)),
                ("anomalies", lambda: services.anomalies(paired=True)),
                ("token_totals", lambda: services.tokens(paired=True)),
            )
            results: dict[str, Any] = {}
            for index, (name, read) in enumerate(reads):
                if time.monotonic() >= deadline:
                    missing.extend(pending for pending, _ in reads[index:])
                    break
                try:
                    value = read()
                except CFactoryReadUnavailableError:
                    unavailable.append(name)
                    continue
                if time.monotonic() >= deadline:
                    late = True
                    break
                if value is None:
                    missing.append(name)
                else:
                    results[name] = value
            if late:
                break
            timeline = results.get("timeline") or {}
            events = timeline.get("events", [])
            times = [event.get("updated_at") for event in events]
            if not events and "timeline" in results:
                missing.append("timeline")
            totals = results.get("token_totals")
            if totals is not None and not any(
                row.get("correlation_key") == key for row in totals["by_work_item"]
            ):
                missing.append("token_totals")
            proof = {
                "events_ordered": bool(events)
                and all(isinstance(stamp, str) and stamp for stamp in times)
                and times == sorted(times),
                "registry_filtered": timeline.get("correlation_key") == key,
                "no_card_anomaly": "anomalies" in results
                and not any(row.get("correlation_key") == key for row in results["anomalies"]),
            }
            if not (unavailable or missing):
                break
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(1, remaining))
    if late:
        workitem, receipts, totals, proof = {}, {}, None, {}
    diagnostics = {
        **proof,
        "unavailable_reads": unavailable,
        "missing_reads": missing,
        "late_evidence": late,
    }
    return workitem, receipts, totals, diagnostics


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
    plain_parts = len(("project", "surface", "repeat"))
    for item in journeys:
        parts = item.split(":")
        if (
            len(parts) not in {plain_parts, plain_parts + 1}
            or parts[0] not in {"P1", "P5"}
            or parts[1] not in {"cli", "mcp"}
            or (len(parts) > plain_parts and parts[plain_parts] != "ask-human")
        ):
            raise ValueError("journey must be P1|P5:cli|mcp:repeat[:ask-human]")
        repeat = int(parts[2])
        if repeat < 1:
            raise ValueError("repeat must be positive")
        result.append(
            Journey(parts[0], parts[1], "Claude", repeat, ask_human=len(parts) > plain_parts)
        )
    return result


def planned_calls(journey: Journey) -> list[str]:
    descriptions = {
        "S1": "guarded GitHub repo create, starter push, three project onboardings",
        "S2": "guarded factory submit of fixture triple",
        "S3": "poll AIF task and usage with budget stop",
        "S4": "read GitHub PR, checks and merge",
        "S5": "guarded factory test at merge SHA, then local hidden suite",
        "X": "reconcile scoped TFactory receipts and CFactory totals"
        if journey.project == "P1"
        else "read CFactory card timeline",
    }
    if journey.arm == "pilot":
        descriptions["S2"] = "freeze independent acceptance design, then " + descriptions["S2"]
        descriptions["S5"] += ", then frozen acceptance suite"
    label = f"{journey.project} {journey.surface} #{journey.repeat}"
    if journey.arm:
        label += f" [{journey.arm}]"
    stages: tuple[str, ...] = STAGES
    if journey.ask_human:
        label += " [ask-human]"
        descriptions["S2"] = "guarded AIFactory quick task create and start"
        descriptions["S3"] = (
            "poll AIF task and questions; answer over MCP (P1) or one merger sweep (P5)"
        )
        stages = STAGES[: 3 if journey.project == "P5" else 4]
    return [f"{label}: {stage} {descriptions[stage]}" for stage in stages]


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


def scoped_runtime(
    service: str,
    scope: dict[str, str],
    detail: dict[str, Any],
    events: list[dict[str, Any]],
    *,
    verification: str | None = None,
) -> dict[str, list[dict[str, str]]]:
    roles = {role: verification or role for role in RUNTIME_SERVICE_ROLES[service]}
    observations: dict[str, list[dict[str, str]]] = {role: [] for role in roles.values()}
    identity, repo, key = (
        scope.get(field) for field in ("task_id", "repo_node_id", "correlation_key")
    )
    if not identity or not repo or (not key and service != "pfactory"):
        return observations
    project, _, spec = identity.partition(":")
    if service != "pfactory" and scope.get("project_id", project) != project:
        return observations
    project = scope.get("project_id", project)
    sha = scope.get("source_sha")
    is_tf = service == "tfactory"
    if is_tf and (not key or not is_commit_sha(sha)):
        return observations

    # Task and session routes normalize "id" to the requested value. Check the producer echo.
    echoed = detail.get("session_id") if service == "pfactory" else detail.get("task_id")
    verified = (
        detail.get("id") == identity
        and detail.get("repo_node_id") == repo
        and detail.get("project_id", None if is_tf else project) == project
        and detail.get("correlation_key") == key
        and (
            detail.get("spec_id") == spec
            and detail.get("source_sha") == sha
            and matches_task(detail.get("task_id", identity), identity, service)
            if is_tf
            else matches_task(echoed, identity, service)
        )
    )
    readbacks = [detail] if verified else []
    status = detail.get("status_json")
    if (
        is_tf
        and verified
        and isinstance(status, dict)
        and status.get("spec_id", spec) == spec
        and matches_task(status.get("task_id", identity), identity, service)
        and status.get("project_id", project) == project
        and all(
            status.get(field, scope[field]) == scope[field]
            for field in ("repo_node_id", "correlation_key", "source_sha")
        )
    ):
        readbacks.append(status)
    relay = [
        event
        for event in events
        if key
        and event.get("correlation_key") == key
        and event.get("service") == service
        and isinstance(event.get("status"), str)
        and event["status"] in PILOT_TERMINAL[service]
        and matches_task(event.get("task_id"), identity, service)
        and (event.get("repo_node_id") == repo or (event.get("repo_node_id") is None and verified))
        and event.get("project_id", project) == project
        and (not is_tf or (event.get("spec_id", spec) == spec and event.get("source_sha") == sha))
        and event.get("phase") not in ("worker", "worker_progress", "progress")
        and event.get("worker") is None
    ]
    for source, rows in (("readback", readbacks), ("relay", relay)):
        for row in rows:
            if "runtime" not in row:
                continue
            entries = runtime_entries(row["runtime"], service)
            if entries is None:
                entries = [(role, {"diagnostic": RUNTIME_DIAGNOSTIC}) for role in roles]
            for role, observed in entries:
                observations[roles[role]].append({**scope, "source": source, **observed})
    return observations


def pilot_runtime(
    operations: LiveOperations, result: dict[str, Any], item: dict[str, Any]
) -> dict[str, list[dict[str, str]]]:
    data = operations.pilot
    repo, key = data.get("runtime_repo"), operations._correlation_key
    events = item.get("timeline", []) if key and item.get("correlation_key") == key else []
    scope = {"repo_node_id": repo} if repo else {}
    if key:
        scope["correlation_key"] = key
    runtime = {}
    for service, identity, readback in (
        ("pfactory", data.get("session_id"), "pf_runtime_readback"),
        ("aifactory", operations._task_id, "aif_runtime_readback"),
    ):
        resource_scope = {**scope, "task_id": identity} if identity else scope.copy()
        if project := operations.projects.get(service):
            resource_scope["project_id"] = project
        runtime.update(scoped_runtime(service, resource_scope, data.get(readback) or {}, events))
    tf_readbacks = data.get("tf_runtime_readbacks") or {}
    tf_ids = {
        role: data.get(field) or (tf_readbacks.get(role) or {}).get("id")
        for role, field in (("pre_merge", "handoff_spec"), ("post_merge", "post_merge_spec"))
    }
    for role, identity in tf_ids.items():
        # P1 X validates the spec and source against the registered build and merge.
        detail = tf_readbacks.get(role) or {}
        resource_scope = scope.copy()
        if project := operations.projects.get("tfactory"):
            resource_scope["project_id"] = project
        if identity and tf_ids["pre_merge"] != tf_ids["post_merge"]:
            registered_sha = operations._tf_sources.get(identity)
            reconciled_sha = (
                detail.get("source_sha")
                if detail.get("id") == identity and detail.get("correlation_key") == key
                else None
            )
            if (sha := registered_sha or reconciled_sha) and reconciled_sha in (None, sha):
                resource_scope.update(task_id=identity, source_sha=sha)
        runtime.update(
            scoped_runtime(
                "tfactory", resource_scope, detail, events, verification=f"verification_{role}"
            )
        )
    if result.get("expected_stop") and repo:
        stop = result.get("stop_stage")
        unrun_roles: list[str] = []
        if stop == "S2":
            unrun_roles.extend(RUNTIME_SERVICE_ROLES["aifactory"])
        if stop in {"S2", "S3"}:
            unrun_roles.append("verification_post_merge")
            if not data.get("handoff_spec"):
                unrun_roles.append("verification_pre_merge")
        for role in unrun_roles:
            runtime[role].append({**scope, "source": "confirmed_stop", "status": "unrun"})
    return runtime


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
    item = data.get("workitem_reconciled") or data.get("workitem_observed") or {}
    observed = {}
    terminal: dict[str, bool | dict[str, str]] = {}
    expected_ids: dict[str, AbstractSet[str | None]] = {
        "pfactory": {data.get("session_id")},
        "aifactory": {operations._task_id},
        "tfactory": operations._registered_tf,
    }
    for service, statuses in PILOT_TERMINAL.items():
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
                    terminal[f"tfactory_{scope}"] = (
                        any(
                            matches_task(event.get("task_id"), identity, service)
                            for event in events
                        )
                        if identity
                        else False
                    )
        usage = operations.observed_usage(item, service, expected_ids[service])
        amount = usage.get("cost_usd")
        tokens = usage.get("total_tokens")
        if service == "tfactory" and operations.journey.project == "P1":
            x_stage = stages.get("X") or {}
            receipts = x_stage.get("tf_receipts") or {}
            if x_stage.get("cost_reconciled") is True and receipts.keys() == {
                "pre_merge",
                "post_merge",
            }:
                amounts = [row["receipt_cost_usd"] for row in receipts.values()]
                receipt_tokens = [row["receipt_tokens"] for row in receipts.values()]
                if all(value is not None for value in (*amounts, *receipt_tokens)):
                    amount, tokens = sum(amounts), sum(receipt_tokens)
        if service == "aifactory" and aif_usage_observed(aif):
            amount = aif["totalCostUsd"]
            tokens = aif.get("totalTokens")
        if service == "pfactory":
            pf_usage = data.get("pf_usage") or {}
            pf_cost = pf_usage.get("cost_usd")
            if (type(pf_cost) is float or type(pf_cost) is int) and 0 <= pf_cost < float("inf"):
                amount = max(amount or 0, pf_cost)
            counts = (pf_usage.get("input_tokens"), pf_usage.get("output_tokens"))
            if all(type(count) is int and count >= 0 for count in counts):
                tokens = sum(cast(tuple[int, int], counts))
        observed[service] = {
            "status": "unrun" if unrun else ("known" if amount is not None else "missing"),
            "cost_usd": amount,
            "tokens": tokens,
        }
    design_usage = design.get("usage") or {}
    if operations.journey.arm == "pilot":
        subscription = design.get("billing_mode") == "subscription"
        cost = None if subscription else design_usage.get("cost_usd")
        tokens = design_usage.get("total_tokens")
        observed["design"] = {
            "status": "unrun"
            if design.get("status") == "not_run"
            else (
                "known" if cost is not None or (subscription and tokens is not None) else "missing"
            ),
            "cost_usd": cost,
            "tokens": tokens,
            **({"billing_mode": design["billing_mode"]} if "billing_mode" in design else {}),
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
    pilot: dict[str, Any] = {
        "arm": operations.journey.arm,
        "work_item": key or name,
        **{
            field: data[field]
            for field in ("workitem_status", "usage_incomplete", "measured_subtotal_usd")
            if field in data
        },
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
        "runtime_roles": pilot_runtime(operations, result, item),
        "usage": observed,
        "terminal_event": terminal,
        "elapsed_seconds": elapsed,
        "design_elapsed_seconds": design.get("wall_seconds", design.get("elapsed_seconds")),
        "followup_elapsed_seconds": verification.get("elapsed_seconds"),
        "design_billing_mode": design.get("billing_mode"),
        "design_cost_usd": None
        if design.get("billing_mode") == "subscription"
        else design_usage.get("cost_usd"),
        "followup_cost_usd": 0 if verification.get("status") == "completed" else None,
        "traceability": trace,
        "stop_stage": stop,
        "stop_reason": cast(dict[str, Any], finding).get("reason") if stop else None,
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


class DesignerPreflightError(RuntimeError):
    """The preflight failed to admit the campaign."""


def pinned_designer(
    designer_checkout: Path | None, designer_python: Path | None
) -> tuple[acceptance.Design, dict[str, str]]:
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
    try:
        source = acceptance.git(
            checkout,
            "show",
            f"{pins['designer_revision']}:apps/backend/agents/acceptance_design.py",
        )
    except RuntimeError:
        raise DesignerPreflightError(
            "pinned TFactory checkout has no acceptance designer"
        ) from None
    if b'DESIGNER_AUTH_CONTRACT = "console_api_key_v1"' not in source.splitlines():
        raise DesignerPreflightError("pinned TFactory checkout lacks the Console-key contract")
    try:
        acceptance.git(
            checkout, "merge-base", "--is-ancestor", pins["designer_revision"], "origin/dev"
        )
    except RuntimeError:
        raise DesignerPreflightError(
            "pinned TFactory designer is not published on origin/dev"
        ) from None
    return acceptance.Design(checkout, interpreter, pins["designer_revision"]), pins


def _designer_failure_category(message: str) -> str:
    reason = message.removeprefix("acceptance designer exited unsuccessfully: provider ")
    return {
        "acceptance designer requires ANTHROPIC_API_KEY": "sign_in",
        "acceptance designer refuses CLAUDE_CODE_OAUTH_TOKEN": "sign_in",
        "acceptance designer timed out": "timeout",
        "authentication_failed": "sign_in",
        "invalid_request": "request_rejected",
        "rate_limit": "quota",
    }.get(reason, "unclassified")


def designer_preflight(
    designer: acceptance.Design, pins: dict[str, str], budget: Budget, directory: Path
) -> None:
    lane = "designer-preflight"
    directory.mkdir(parents=True, exist_ok=True)
    receipt: dict[str, Any] = {
        "harness_revision": pins["harness_revision"],
        "designer_revision": pins["designer_revision"],
        "billing_mode": "metered",
        "status": "failed",
        "failure_stage": "budget",
        "failure_category": "budget",
    }
    started = time.monotonic()
    try:
        limit = min(1.0, budget.cap_usd - budget.spent - budget.reserved)
        try:
            budget.reserve(lane, limit)
        except ValueError:
            raise DesignerPreflightError(
                "campaign budget unavailable for designer preflight"
            ) from None
        receipt.update(failure_stage="launcher", failure_category="unclassified")
        try:
            # Let the backend's 180-second SDK deadline fire before killing the child.
            design = designer.invoke(acceptance.preflight_inputs(limit), timeout=200)
        except acceptance.InvalidDesignBundleError as exc:
            receipt.update(failure_stage="validation", failure_category="invalid_bundle")
            if exc.cost_usd is not None:
                budget.release(lane, exc.cost_usd)
                receipt["cost_usd"] = exc.cost_usd
            raise DesignerPreflightError("designer preflight returned an invalid bundle") from None
        except acceptance.DesignerLaunchError as exc:
            receipt["failure_category"] = _designer_failure_category(str(exc))
            raise DesignerPreflightError(str(exc)) from None
        except Exception:  # noqa: BLE001 - exclude raw child and launcher diagnostics
            raise DesignerPreflightError("acceptance designer preflight did not complete") from None

        cost = measured_cost(design["usage"])
        if cost is not None:
            budget.release(lane, cost)
            receipt["cost_usd"] = cost
        receipt.update(failure_stage="validation", failure_category="missing_evidence")
        token = os.environ.get(acceptance.DESIGNER_API_KEY_ENV, "").strip()
        model = design["model"]
        if (
            design["provider"] != "claude"
            or not model.startswith("claude-")
            or (token and token in model)
        ):
            raise DesignerPreflightError("designer preflight has no valid served identity")
        receipt.update(
            provider=design["provider"], model=model, elapsed_seconds=design["elapsed_seconds"]
        )
        if cost is None:
            raise DesignerPreflightError("designer preflight has no measured cost")
        if cost > limit:
            receipt.update(failure_stage="budget", failure_category="budget")
            raise DesignerPreflightError("designer preflight exceeded its budget reservation")
        if not design["files"]:
            receipt["failure_category"] = "invalid_bundle"
            raise DesignerPreflightError("designer preflight returned an empty bundle")
        receipt["usage"] = {
            key: value for key, value in design["usage"].items() if key != "cost_usd"
        }
        receipt["status"] = "passed"
        del receipt["failure_stage"], receipt["failure_category"]
    finally:
        receipt.setdefault("elapsed_seconds", time.monotonic() - started)
        (directory / "designer-preflight.json").write_text(
            json.dumps(redact(receipt), sort_keys=True) + "\n", encoding="utf-8"
        )


def require_designer_route(provider: str | None, billing_mode: str | None) -> None:
    if billing_mode is None:
        billing_mode = "subscription"
    if provider is None and billing_mode == "subscription":
        provider = "claude"
    if billing_mode == "subscription" and provider in {"claude", "codex", "agy"}:
        raise DesignerPreflightError(f"{provider} subscription designer unavailable on this runner")
    if (provider, billing_mode) != ("claude", "metered"):
        raise DesignerPreflightError("only Claude supports the metered designer route")


def run_live(  # noqa: PLR0912, PLR0913, PLR0915
    runs: list[Journey],
    campaign: str,
    evidence_root: Path,
    cap_usd: float = CAMPAIGN_CAP_USD,
    *,
    designer_checkout: Path | None = None,
    designer_python: Path | None = None,
    designer_provider: str | None = None,
    designer_billing_mode: str | None = None,
) -> list[dict[str, Any]]:
    pilot = any(journey.arm for journey in runs)
    if not math.isfinite(cap_usd) or cap_usd <= 0:
        raise ValueError("campaign cap must be finite and positive")
    pins: dict[str, str] = {}
    fixture_pairs: dict[str, Any] = {}
    designer = None
    if pilot:
        if runs != selected([], "acceptance-pilot") or cap_usd > CAMPAIGN_CAP_USD:
            raise ValueError("acceptance pilot requires its four journeys and at most $60")
        require_designer_route(designer_provider, designer_billing_mode)
        designer, pins = pinned_designer(designer_checkout, designer_python)
    registry = Registry(campaign, evidence_root)
    github = GitHub()
    services = Services(registry=registry)
    guard = Guard(registry, github.read_repo, services.read_resource)
    budget = Budget(guard, cap_usd)
    if designer is not None:
        designer_preflight(designer, pins, budget, evidence_root / campaign)
        if budget.spent + budget.reserved >= budget.cap_usd:
            raise DesignerPreflightError("designer preflight left no journey allocation")
    for service, path in {
        "aifactory": "/api/mcp-stdio/projects",
        "pfactory": "/api/mcp-stdio/projects",
        "tfactory": "/api/mcp-stdio/projects",
        "cfactory": "/api/workitems",
    }.items():
        if services._request(service, "GET", path) is None:
            raise RuntimeError(f"{service} authentication preflight returned no data")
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

            def readback(  # noqa: PLR0911, PLR0912, PLR0913, PLR0915
                stage: str,
                surface: dict[str, Any],
                operations: LiveOperations = operations,
                name: str = name,
                project: str = journey.project,
                ask_human: bool = journey.ask_human,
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
                    if pilot:
                        operations.pilot["runtime_repo"] = live_repo["node_id"]
                    return {
                        **surface,
                        "registered": bool(repo),
                        "branch_protection": bool(github.main_protection(f"olafkfreund/{name}")),
                        "projects": dict.fromkeys(operations.projects, 1),
                        "cards": 1,
                    }
                if stage == "S2":
                    if ask_human:
                        task = services.read_resource(
                            "aifactory", "task", str(surface.get("task_id", ""))
                        )
                        return {**surface, "question_task": bool(task)}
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
                        operations.pilot["pf_runtime_readback"] = session
                        if session and surface.get("session_id") != operations.pilot.get(
                            "session_id"
                        ):
                            guard.check("pfactory", "session", str(surface["session_id"]))
                            operations.pilot["session_id"] = session["id"]
                            operations.pilot["pf_usage"] = session.get("usage")
                            operations.pilot["pf_terminal"] = session.get("status") in {
                                "emitted",
                                "rejected",
                                "discarded",
                            }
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
                                if confirmed:
                                    operations._dispatch_pending = False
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
                    if ask_human and project == "P5":
                        status = (
                            "needs_input"
                            if task.get("reviewReason") == "needs_input"
                            else task.get("status")
                        )
                        return {**surface, "status": status}
                    if ask_human and project == "P1":
                        answer = surface.get("answer")
                        return {
                            **surface,
                            "terminal": surface.get("status") == "completed"
                            and task.get("status") in {"done", "human_review"}
                            and task.get("reviewReason") != "needs_input",
                            "answer_delivered": isinstance(answer, str)
                            and answer in str(services.task_logs(task_id)),
                            "question_answered": surface.get("question_answered"),
                        }
                    if pilot:
                        operations.pilot["aif_runtime_readback"] = task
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
                    squashed = (
                        wip_squashed(github.default_branch_commits(f"olafkfreund/{name}"))
                        if ask_human and project == "P1" and sha
                        else None
                    )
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
                        "squashed": squashed,
                        "question_variant": ask_human,
                    }
                if stage == "S5":
                    verdict = services.verdict(str(surface["spec_id"]))
                    if verdict is None:
                        raise RuntimeError("TF verdict read-back unavailable")
                    if (
                        pilot
                        and operations.journey.arm == "current"
                        and verdict["verdict_sha"] == surface.get("merge_sha")
                    ):
                        operations.pilot["normal_traceability"] = normal_traceability(
                            services.acceptance_fidelity(str(surface["spec_id"]))
                        )
                    if project == "P1":
                        return {
                            **surface,
                            "verdict_sha": verdict["verdict_sha"],
                            **_p1_verdict_evidence(
                                verdict.get("verdicts"),
                                surface.get("merge_sha"),
                                github,
                                operations.workspace,
                            ),
                        }
                    rows = verdict["verdicts"].get("verdicts", [])
                    complete = bool(rows) and all(
                        set(row.get("signals_summary") or {}) >= VERDICT_SIGNALS for row in rows
                    )
                    return {
                        **surface,
                        "verdict_sha": verdict["verdict_sha"],
                        "signals": len(VERDICT_SIGNALS) if complete else 0,
                    }
                if stage == "X":
                    key = str(surface.get("correlation_key") or "")
                    proof = (
                        observe_p1_x(
                            services,
                            github,
                            guard,
                            surface,
                            pilot=operations.pilot if pilot else None,
                        )
                        if project == "P1"
                        else None
                    )
                    if proof is not None and pilot:
                        return proof
                    observed = services.timeline(key) if key else None
                    events = (observed or {}).get("events", [])
                    times = [event.get("updated_at") for event in events]
                    common = {
                        "events_ordered": bool(events) and times == sorted(times),
                        "registry_filtered": bool(
                            key and observed and observed.get("correlation_key") == key
                        ),
                        "no_card_anomaly": not any(
                            item.get("correlation_key") == key
                            for item in services.anomalies() or []
                        ),
                    }
                    if proof is not None:
                        return {**common, **proof}
                    workitem = services.workitem(key)
                    if pilot and workitem and workitem.get("correlation_key") == key:
                        operations.pilot["workitem_observed"] = workitem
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
                    return {
                        **surface,
                        **common,
                        "cost_reconciled": bool(
                            token_row
                            and costs[1]
                            and abs(sum(costs) - float(token_row["cost_usd"]))
                            <= max(sum(costs) * 0.01, 0.01)
                            and abs(costs[1] - float(aif_cost)) <= max(costs[1] * 0.05, 0.01)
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
                    monitor=operations.monitor if pilot else None,
                    tf_remote=(operations.tf_stop, operations.tf_stop_status) if pilot else None,
                )
                result["status"] = "passed"
            except Exception as exc:  # noqa: BLE001
                result = {
                    "project": journey.project,
                    "surface": journey.surface,
                    "model": journey.model,
                    "repeat": journey.repeat,
                    **({"ask_human": True} if journey.ask_human else {}),
                    "status": "cap_confirmed"
                    if str(exc) == "journey cap reached; remote stop confirmed"
                    else "failed",
                    "failure": type(exc).__name__,
                    # Redacted message only (tokens, bearer values); needed to triage live runs.
                    "failure_detail": str(redact(str(exc)))[:700],
                    "failure_stage": getattr(exc, "e2e_stage", None),
                    "stage_results": getattr(exc, "e2e_stage_results", None),
                    "cost_usd": getattr(exc, "e2e_cost_usd", None),
                    **(
                        {"stop_unconfirmed": True}
                        if getattr(exc, "e2e_stop_unconfirmed", False)
                        else {}
                    ),
                }
                if operations.hidden_skip_reason and not pilot:
                    result["status"] = "skipped"
                    result["stage_results"] = {
                        "S5": {"status": "skipped", "reason": operations.hidden_skip_reason}
                    }
            if pilot:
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
    mode.add_argument("--designer-preflight", action="store_true")
    parser.add_argument("--cap-usd", type=float, default=CAMPAIGN_CAP_USD)
    parser.add_argument("--cap-test", action="store_true")
    parser.add_argument("--designer-checkout", type=Path)
    parser.add_argument("--designer-python", type=Path)
    parser.add_argument("--designer-provider", choices=["claude", "codex", "agy"])
    parser.add_argument("--designer-billing-mode", choices=["subscription", "metered"])
    parser.add_argument("--campaign", default=datetime.now(UTC).strftime("e2e-campaign-%Y-%m-%d"))
    parser.add_argument("--evidence-root", type=Path, default=Path("evidence"))
    args = parser.parse_args(argv)
    if not math.isfinite(args.cap_usd) or args.cap_usd <= 0:
        parser.error("--cap-usd must be finite and positive")
    if args.designer_preflight and (args.command or args.slice != "acceptance-pilot"):
        parser.error("--designer-preflight requires --slice acceptance-pilot")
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
    if any(run.project == "P5" and run.ask_human for run in runs) and len(runs) != 1:
        parser.error("P5 ask-human merger sweep requires a campaign with only that journey")
    pilot = args.slice == "acceptance-pilot"
    if pilot:
        if args.cap_test or args.cap_usd > CAMPAIGN_CAP_USD:
            parser.error("acceptance pilot requires its four journeys and at most $60")
        if args.live or args.designer_preflight:
            try:
                require_designer_route(args.designer_provider, args.designer_billing_mode)
            except DesignerPreflightError as exc:
                parser.exit(1, f"{exc}\n")
            if not (args.designer_checkout and args.designer_python):
                parser.error(
                    "acceptance designer requires --designer-checkout and --designer-python"
                )
    if args.cap_test:
        if not args.live:
            parser.error("--cap-test requires --live")
        runs = [Journey("P1", "cli", "Claude", 1)]
    if args.live or args.designer_preflight:
        try:
            if args.designer_preflight:
                designer, pins = pinned_designer(args.designer_checkout, args.designer_python)
                registry = Registry(args.campaign, args.evidence_root)
                budget = Budget(Guard(registry, lambda _: None, lambda *_: None), args.cap_usd)
                designer_preflight(designer, pins, budget, registry.path.parent)
                return 0
            live_rows = run_live(
                runs,
                args.campaign,
                args.evidence_root,
                0.01 if args.cap_test else args.cap_usd,
                **(
                    {
                        "designer_checkout": args.designer_checkout,
                        "designer_python": args.designer_python,
                        "designer_provider": args.designer_provider,
                        "designer_billing_mode": args.designer_billing_mode,
                    }
                    if pilot
                    else {}
                ),
            )
        except DesignerPreflightError as exc:
            parser.exit(1, f"{exc}\n")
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
                    "ask_human",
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
                    **({"ask_human": True} if run.ask_human else {}),
                },
                {"project", "surface", "model", "repeat", "status", "pilot", "ask_human"},
            )
        )
    path = args.evidence_root / args.campaign / "run.meta.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"journeys": rows, "hosts": HOSTS}, sort_keys=True) + "\n")
    print(json.dumps(summarize(rows), indent=2))  # noqa: T201
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
