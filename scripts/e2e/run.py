"""Offline-first entry point for the minimum viable campaign slice."""

import argparse
import json
import math
import sys
import tempfile
import time
from datetime import UTC, datetime
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.e2e.cleanup import LiveDelete, sweep
from scripts.e2e.config import CAMPAIGN_CAP_USD, HOSTS
from scripts.e2e.cost import Budget
from scripts.e2e.evidence import redact, safe_fields
from scripts.e2e.github import GitHub, is_commit_sha
from scripts.e2e.guard import Guard
from scripts.e2e.journey import STAGES, Journey
from scripts.e2e.probes import matches
from scripts.e2e.registry import Registry
from scripts.e2e.report import summarize
from scripts.e2e.services import Services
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

# Packed verify status.json terminal states and the legacy completion states.
TF_TERMINAL = {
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


def _p1_test_paths(paths: object) -> set[str] | None:
    if not isinstance(paths, list) or not paths:
        return None
    valid = set()
    for path in paths:
        if (
            not isinstance(path, str)
            or not path.startswith("tests/")
            or "\\" in path
            or "\0" in path
            or {"", ".", ".."}.intersection(path.split("/"))
            or path in valid
        ):
            return None
        filename = path.rsplit("/", 1)[-1]
        if not (fnmatchcase(filename, "test_*.py") or fnmatchcase(filename, "*_test.py")):
            return None
        valid.add(path)
    return valid


def _p1_writeback_matches(
    github: GitHub, full_name: str, source: str, head: str, status: object
) -> bool:
    if not isinstance(status, dict) or status.get("status") != "triaged":
        return False
    writer = status.get("git_writer")
    if not (
        isinstance(writer, dict)
        and writer.get("ok") is True
        and writer.get("skipped") is False
        and writer.get("dry_run") is False
        and writer.get("commit_sha") == head
    ):
        return False
    paths = _p1_test_paths(writer.get("committed_paths"))
    if paths is None:
        return False

    commit = github.read_commit(full_name, head)
    if commit is None:
        return False
    parents = commit.get("parents")
    if not (
        isinstance(parents, list)
        and len(parents) == 1
        and isinstance(parents[0], dict)
        and parents[0].get("sha") == source
    ):
        return False
    files = commit["files"]
    return all(isinstance(row, dict) and row.get("status") == "added" for row in files) and (
        _p1_test_paths([row.get("filename") for row in files]) == paths
    )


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
                    else _p1_writeback_matches(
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
            or event.get("status") not in TF_TERMINAL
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


def measured_cost(usage: dict[str, Any]) -> float | None:
    cost = usage.get("cost_usd")
    if isinstance(cost, int | float) and not isinstance(cost, bool) and 0 <= cost < math.inf:
        return float(cost)
    return None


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


def observe_p1_x(
    services: Services, github: GitHub, guard: Guard, scope: dict[str, Any]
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
    token_row = (
        next(
            (
                row
                for row in services.tokens().get("by_work_item", [])
                if row.get("correlation_key") == key
            ),
            None,
        )
        if key
        else None
    )
    total = measured(token_row)
    aif_rollup = measured((workitem.get("aifactory") or {}).get("usage"))
    aif_cost = measured_cost(aif)
    pf_usage = (workitem.get("pfactory") or {}).get("usage")
    pf_rollup = measured(pf_usage)
    expected = [*amounts, *(amount for amount in (aif_rollup, pf_rollup) if amount is not None)]
    expected_tokens = sum(tokens for tokens, _ in expected)
    expected_cost = sum(cost for _, cost in expected)
    if (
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
        total is None
        or total[0] != expected_tokens
        or abs(total[1] - expected_cost) > max(expected_cost * 0.01, 0.01)
    ):
        mismatches.append("work_item")
    return {
        "cost_reconciled": not (missing or invalid or mismatches),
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


def selected(journeys: list[str], slice_name: str | None) -> list[Journey]:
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
        "X": "reconcile scoped TFactory receipts and CFactory totals"
        if journey.project == "P1"
        else "read CFactory card timeline",
    }
    return [
        f"{journey.project} {journey.surface} #{journey.repeat}: {stage} {descriptions[stage]}"
        for stage in STAGES
    ]


def run_live(  # noqa: PLR0915
    runs: list[Journey], campaign: str, evidence_root: Path, cap_usd: float = CAMPAIGN_CAP_USD
) -> list[dict[str, Any]]:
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
        name = f"e2e-{day}-{journey.project}-{time.time_ns()}"
        with tempfile.TemporaryDirectory(prefix="factory-e2e-work-") as temp:
            operations = LiveOperations(journey, guard, services, github, Path(temp) / name)
            stages = build(journey, guard, operations, name)

            def readback(  # noqa: PLR0911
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
                    session = services.read_resource(
                        "pfactory", "session", str(surface.get("session_id", ""))
                    )
                    task = (
                        services.read_resource("aifactory", "task", str(surface.get("task_id", "")))
                        if surface.get("task_id")
                        else None
                    )
                    review = (session or {}).get("review") or {}
                    findings = review.get("findings") or []
                    return {
                        **surface,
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
                        observe_p1_x(services, github, guard, surface) if project == "P1" else None
                    )
                    observed = services.timeline(key) if key else None
                    events = (observed or {}).get("events", [])
                    times = [event.get("updated_at") for event in events]
                    common = {
                        "events_ordered": bool(events) and times == sorted(times),
                        "registry_filtered": bool(
                            key and observed and observed.get("correlation_key") == key
                        ),
                        "no_card_anomaly": not any(
                            item.get("correlation_key") == key for item in services.anomalies()
                        ),
                    }
                    if proof is not None:
                        return {**common, **proof}
                    workitem = services.workitem(key)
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
                if operations.hidden_skip_reason:
                    result["status"] = "skipped"
                    result["stage_results"] = {
                        "S5": {"status": "skipped", "reason": operations.hidden_skip_reason}
                    }
            result["probes"] = {key: dict(value) for key, value in SKIPPED_PROBES.items()}
            for key, outcome in operations.probes.items():
                result["probes"][key] = {
                    "status": "passed" if matches(key, **outcome) else "failed",
                    "reason": outcome["reason"],
                }
            rows.append(result)
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", nargs="?", choices=["sweep"])
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--journey", action="append", default=[])
    choice.add_argument("--slice", choices=["mvr"])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--live", action="store_true")
    parser.add_argument("--cap-usd", type=float, default=CAMPAIGN_CAP_USD)
    parser.add_argument("--cap-test", action="store_true")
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
    if args.cap_test:
        if not args.live:
            parser.error("--cap-test requires --live")
        runs = [Journey("P1", "cli", "Claude", 1)]
    if args.live:
        live_rows = run_live(
            runs, args.campaign, args.evidence_root, 0.01 if args.cap_test else args.cap_usd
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
                },
            )
            for row in live_rows
        ]
        path.write_text(json.dumps({"journeys": evidence, "hosts": HOSTS}, sort_keys=True) + "\n")
        print(json.dumps(summarize(live_rows), indent=2))  # noqa: T201
        expected = "cap_confirmed" if args.cap_test else "passed"
        return 0 if all(row["status"] == expected for row in live_rows) else 1
    rows: list[dict[str, Any]] = []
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
                },
                {"project", "surface", "model", "repeat", "status"},
            )
        )
    path = args.evidence_root / args.campaign / "run.meta.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"journeys": rows, "hosts": HOSTS}, sort_keys=True) + "\n")
    print(json.dumps(summarize(rows), indent=2))  # noqa: T201
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
