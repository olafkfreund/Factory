"""Stage runner for one project, surface, model and repeat."""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from scripts.e2e.config import HOSTS, LIMITS
from scripts.e2e.cost import (
    TF_TERMINAL,
    Budget,
    CumulativeUsage,
    PilotObservation,
    Resource,
    StopUnconfirmedError,
)
from scripts.e2e.evidence import safe_fields
from scripts.e2e.probes import PROBES, verify

STAGES = ("S1", "S2", "S3", "S4", "S5", "X")
SIGNAL_COUNT = 5


class PilotMonitor(Protocol):
    def __call__(self, active: set[Resource], *, read_workitem: bool) -> PilotObservation:
        raise NotImplementedError


@dataclass(frozen=True)
class Journey:
    project: str
    surface: str
    model: str
    repeat: int
    ablation: bool = False
    arm: str | None = None
    ask_human: bool = False

    def run(  # noqa: PLR0912, PLR0913, PLR0915
        self,
        stages: dict[str, Callable[[float, Callable[..., object]], dict[str, Any]]],
        budget: Budget,
        lane: str,
        *,
        readback: Callable[[str, dict[str, Any]], dict[str, Any]],
        usage: Callable[[str], dict[str, Any]] | None = None,
        now: Callable[[], float] = time.monotonic,
        remote: tuple[Callable[[str], object], Callable[[str], dict[str, Any]]] | None = None,
        monitor: PilotMonitor | None = None,
        tf_remote: tuple[Callable[[str], object], Callable[[str], dict[str, Any]]] | None = None,
    ) -> dict[str, Any]:
        if (
            self.project not in LIMITS
            or self.surface not in {"cli", "mcp", "ui"}
            or self.repeat < 1
            or (
                self.arm is not None
                and (
                    self.arm not in {"current", "pilot"}
                    or self.project not in {"P1", "P5"}
                    or self.surface != "cli"
                    or self.repeat != 1
                )
            )
            or (
                self.ask_human
                and (self.arm is not None or self.ablation or self.project not in {"P1", "P5"})
            )
        ):
            raise ValueError("invalid journey")
        allocation = min(LIMITS[self.project].usd, budget.cap_usd - budget.spent)
        budget.reserve(lane, allocation)
        started = now()
        deadline = started + LIMITS[self.project].minutes * 60
        identity = {
            "project": self.project,
            "surface": self.surface,
            "model": self.model,
            "repeat": self.repeat,
            **({"ask_human": True} if self.ask_human else {}),
        }
        results: dict[str, dict[str, Any]] = {}
        current_task: tuple[str, str, str] | None = None
        spent = 0.0
        resources: set[Resource] = set()
        cumulative = CumulativeUsage()
        stopped = False
        stop_unconfirmed = False
        observation = PilotObservation({})

        def sample(*, read_workitem: bool = True) -> PilotObservation:
            nonlocal observation, spent
            if monitor is not None:
                observation = monitor(resources, read_workitem=read_workitem)
                cumulative.observe(observation.costs)
                spent = cumulative.total
            return observation

        def stop_all() -> None:
            nonlocal stopped, stop_unconfirmed
            stopped = True
            attempted: set[Resource] = set()
            failed = False
            while True:
                try:
                    final = sample(read_workitem=False)
                except Exception:  # noqa: BLE001 - still stop the resources already identified
                    final = PilotObservation({}, unresolved=True, usage_complete=False)
                remaining = resources - attempted
                if not remaining:
                    break
                for resource in sorted(remaining):
                    attempted.add(resource)
                    callbacks = tf_remote if resource[0] == "tfactory" else remote
                    if callbacks is None:
                        failed = True
                        continue
                    try:
                        if resource[0] == "tfactory":
                            budget.cap(lane, resource, *callbacks, terminal=TF_TERMINAL)
                        else:
                            budget.cap(lane, resource, *callbacks)
                    except Exception:  # noqa: BLE001 - every resource needs a stop attempt
                        failed = True
            if not final.usage_complete:
                budget.blocked.add(lane)
            if failed or final.unresolved:
                stop_unconfirmed = True
                budget.blocked.add(lane)
                raise StopUnconfirmedError("pilot remote stop unconfirmed; dispatch blocked")

        def poll(  # noqa: PLR0912
            task_id: tuple[str, str, str] | str | None = None,
            cost_usd: float | None = None,
            *,
            check_deadline: bool = True,
            design_budget: bool = False,
        ) -> PilotObservation | float:
            nonlocal current_task, spent
            if task_id:
                current_task = (
                    task_id if isinstance(task_id, tuple) else ("aifactory", "task", task_id)
                )
            if self.arm:
                if task_id and current_task:
                    resources.add(current_task)
                if cost_usd is not None:
                    cumulative.observe({"design": cost_usd})
                spent = cumulative.total
                observed = sample(read_workitem=not check_deadline or now() < deadline)
                if observed.read_error is not None:
                    raise observed.read_error
            else:
                if usage is not None and current_task:
                    spent = max(spent, float(usage(current_task[2]).get("cost_usd") or 0))
                if cost_usd is not None:
                    spent = max(spent, cost_usd)
            timed_out = check_deadline and now() >= deadline
            capped = spent >= allocation
            if timed_out or capped:
                if self.arm:
                    stop_all()
                else:
                    if remote is None or current_task is None:
                        budget.blocked.add(lane)
                        raise TimeoutError(
                            "deadline or cap reached without a confirmable remote stop"
                        )
                    resource = current_task
                    current_task = None
                    budget.cap(lane, resource, *remote)
                if timed_out:
                    raise TimeoutError("deadline reached; remote stop confirmed")
                raise ValueError("journey cap reached; remote stop confirmed")
            if (
                self.arm
                and observation.workitem_status in {"unavailable", "missing"}
                and (observation.unresolved or not observation.usage_complete)
            ):
                stop_all()
                raise ValueError("pilot usage incomplete; budget could not be enforced")
            return min(1.0, allocation - spent) if design_budget else observation

        completed = False
        error: Exception | None = None
        current_stage: str | None = None
        try:
            for stage in STAGES:
                current_stage = stage
                paired_x = stage == "X" and self.arm and self.project == "P1"
                if not paired_x:
                    poll()
                result = stages[stage](deadline, poll)
                if result.get("dispatched"):
                    current_task = tuple(result["dispatched"])
                elif result.get("task_id"):
                    current_task = ("aifactory", "task", result["task_id"])
                if self.arm is None:
                    spent = max(
                        spent,
                        sum(float(row.get("cost_usd") or 0) for row in (*results.values(), result)),
                    )
                if not paired_x:
                    poll(current_task if self.arm else None)
                observed = readback(stage, result)
                if self.arm and self.project == "P5" and observed.get("contradiction"):
                    if not valid_stop(stage, observed):
                        raise AssertionError(
                            "P5 contradiction stop was not independently confirmed"
                        )
                    results[stage] = observed
                    for later in STAGES[STAGES.index(stage) + 1 :]:
                        results[later] = {
                            "status": "not_run",
                            "reason": "confirmed P5 contradiction",
                        }
                    if sample().unresolved:
                        raise StopUnconfirmedError("P5 stop has unresolved dispatch identity")
                    completed = True
                    return {
                        **identity,
                        "stage_results": results,
                        "expected_stop": True,
                        "stop_stage": stage,
                        "cost_usd": spent,
                    }
                try:
                    if self.arm and self.project == "P5" and observed.get("needs_you"):
                        raise AssertionError(
                            "P5 stopped without an independently confirmed contradiction"
                        )
                    validate(stage, result, self.project, observed)
                    if self.ask_human and self.project == "P1":
                        if stage == "S3" and not observed.get("answer_delivered"):
                            raise AssertionError("P1 never delivered its factual answer")
                        if stage == "S4" and not observed.get("squashed"):
                            raise AssertionError("WIP checkpoint was not squashed into the merge")
                except AssertionError:
                    # Keep what the failing oracle saw, so a red stage can be triaged (#3882).
                    results[stage] = {**(observed or {}), "validated": False}
                    raise
                results[stage] = observed
                if self.ask_human and self.project == "P5" and stage == "S3":
                    if not observed.get("expected_stop"):
                        raise AssertionError("P5 did not stop for a question")
                    # completed keeps the finally block from stopping the paused task.
                    completed = True
                    return {**identity, "stage_results": results, "expected_stop": True}
                if self.ask_human and self.project == "P1" and stage == "S4":
                    # S5 and X need the PFactory correlation key a direct task lacks.
                    for later in ("S5", "X"):
                        results[later] = {
                            "status": "not_run",
                            "reason": "ask-human variant ends after merge",
                        }
                    completed = True
                    return {**identity, "stage_results": results}
                if (
                    not self.arm
                    and self.project == "P5"
                    and observed.get("needs_you")
                    and not self.ask_human
                ):
                    result = stages["X"](deadline, poll)
                    poll()
                    observed = readback("X", result)
                    validate("X", result, self.project, observed)
                    results["X"] = observed
                    completed = True
                    return {
                        **identity,
                        "stage_results": results,
                        "expected_stop": True,
                    }
            if self.arm and self.project == "P5":
                raise AssertionError("P5 reached the end without a contradiction stop")
            if self.arm:
                if observation.unresolved or resources:
                    raise StopUnconfirmedError("pilot dispatch or terminal state unresolved")
                if not observation.usage_complete:
                    raise ValueError("pilot usage incomplete; budget could not be reconciled")
            completed = True
        except Exception as exc:
            error = exc
            # run.py reports this as failure_stage; it was always None.
            if not hasattr(exc, "e2e_stage"):
                exc.e2e_stage = current_stage  # type: ignore[attr-defined]
            # A failed journey keeps what it measured: run.meta.json had no cost or stages.
            exc.e2e_stage_results = dict(results)  # type: ignore[attr-defined]
            exc.e2e_cost_usd = spent  # type: ignore[attr-defined]
            raise
        finally:
            if self.arm and not completed and not stopped:
                try:
                    stop_all()
                except StopUnconfirmedError:
                    budget.blocked.add(lane)
            if not self.arm and not completed and current_task is not None:
                if remote is None:
                    budget.blocked.add(lane)
                else:
                    try:
                        budget.cap(lane, current_task, *remote)
                    except Exception:  # noqa: BLE001
                        budget.blocked.add(lane)
            if error is not None:
                error.e2e_cost_usd = spent  # type: ignore[attr-defined]
                error.e2e_stop_unconfirmed = stop_unconfirmed or isinstance(  # type: ignore[attr-defined]
                    error, StopUnconfirmedError
                )
            budget.release(lane, spent)
        return {
            **identity,
            "ablation": self.ablation,
            "stage_results": results,
            **({"cost_usd": spent, "elapsed_seconds": now() - started} if self.arm else {}),
        }


def valid_stop(stage: str, observed: dict[str, Any]) -> bool:
    finding = observed["contradiction"]
    ids = finding.get("criterion_ids")
    return (
        stage in {"S2", "S3"}
        and finding.get("stage") == stage
        and finding.get("confirmed") is True
        and observed.get("no_merge") is True
        and ids in (["AC-2", "AC-3"], ["AC-4", "AC-5"])
        and bool(finding.get("reason"))
    )


def matrix() -> list[Journey]:
    runs = [
        Journey("P1", surface, "Claude", repeat)
        for surface in ("cli", "mcp", "ui")
        for repeat in (1, 2)
    ]
    runs += [
        Journey("P2", "cli", model, repeat)
        for model in ("Claude", "Codex", "Gemini")
        for repeat in (1, 2)
    ]
    runs += [Journey("P3", "mcp", model, 1) for model in ("Claude", "Codex")]
    runs += [Journey("P4", "ui", model, 1) for model in ("Claude", "Gemini")]
    runs += [Journey("P5", surface, "Claude", 1) for surface in ("cli", "ui")]
    runs.append(Journey("P1", "cli", "Claude", 1, ablation=True))
    return runs


def write_meta(path: Path, result: dict[str, Any]) -> None:
    """Record the pinned endpoints alongside one journey's evidence."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                **safe_fields(
                    result,
                    {
                        "project",
                        "surface",
                        "model",
                        "repeat",
                        "ablation",
                        "ask_human",
                        "stage_results",
                        "expected_stop",
                        "billing_mode",
                        "cost_usd",
                        "total_tokens",
                    },
                ),
                "hosts": HOSTS,
            },
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def validate(  # noqa: PLR0912
    stage: str, result: dict[str, Any], project: str, observed: dict[str, Any] | None = None
) -> None:
    if observed is None:
        raise AssertionError("independent read-back required")
    result = observed
    if stage == "S2" and result.get("question_task"):
        if not result.get("task_id"):
            raise AssertionError("question task was not created")
        return
    if project == "P5" and stage == "S3" and result.get("expected_stop"):
        if result.get("status") != "needs_input" or not result.get("question_id"):
            raise AssertionError("P5 pause evidence incomplete")
        return
    if project == "P1" and stage == "S3" and result.get("question_answered"):
        if (
            result.get("status") != "completed"
            or not result.get("terminal")
            or not result.get("answer_delivered")
        ):
            raise AssertionError("P1 factual answer did not finish the task")
        return
    if stage == "S4" and result.get("question_variant"):
        if not (
            result.get("merged_by_service")
            and result.get("checks_green")
            and result.get("squashed")
        ):
            raise AssertionError("question task merge evidence incomplete")
        return
    for name, outcome in result.get("probes", {}).items():
        if name not in PROBES or PROBES[name].stage != stage:
            raise AssertionError(f"probe {name} belongs to another stage")
        verify(name, **outcome)
    if project == "P5" and result.get("needs_you"):
        if stage not in {"S2", "S3"} or result.get("review_findings", 0) < 1:
            raise AssertionError("P5 stopped without a review finding")
        return
    if stage == "S1" and not (
        result.get("registered")
        and (result.get("branch_protection") or result.get("branch_protection_note"))
        and result.get("projects") == {"aifactory": 1, "pfactory": 1, "tfactory": 1}
        and result.get("cards") == 1
    ):
        raise AssertionError("S1 onboarding incomplete")
    if stage == "S2" and not (
        result.get("ingested")
        and result.get("approved")
        and result.get("emitted")
        and result.get("from_plan")
        and (project not in {"P4", "P5"} or result.get("review_findings", 0) >= 1)
    ):
        raise AssertionError("S2 plan chain incomplete")
    if stage == "S3" and not (
        result.get("terminal")
        and result.get("green")
        and result.get("code_diff")
        and result.get("plan_files_only")
        and result.get("review_recorded")
        and result.get("reviewer_model") != result.get("coder_model")
        and result.get("runtime_models")
    ):
        raise AssertionError("S3 build evidence incomplete")
    if stage == "S4" and not (
        result.get("merged_by_service")
        and result.get("checks_green")
        and result.get("triple_linked")
        and result.get("merged_head") == result.get("checked_head")
    ):
        raise AssertionError("S4 merge evidence incomplete")
    if stage == "S5" and not (
        result.get("verdict_sha") == result.get("merge_sha") == result.get("hidden_suite_sha")
        and result.get("signals") == SIGNAL_COUNT
        and (project != "P1" or result.get("source_suite_verified") is True)
        and result.get("hidden_green")
    ):
        raise AssertionError("S5 verdict evidence incomplete")
    if stage == "X":
        validate_x(result, project)


def validate_x(result: dict[str, Any], project: str) -> None:
    if project == "P1":
        if result.get("unavailable_reads"):
            raise AssertionError("P1 CFactory reads unavailable")
        if result.get("late_evidence"):
            raise AssertionError("P1 evidence arrived after deadline")
        if result.get("missing_reads"):
            raise AssertionError("P1 CFactory evidence missing")
        if result.get("receipt_scope_errors"):
            raise AssertionError("P1 TFactory receipt scope could not be verified")
        if result.get("missing_receipts") or set(result.get("tf_receipts") or {}) != {
            "pre_merge",
            "post_merge",
        }:
            raise AssertionError("P1 TFactory receipts missing")
        if result.get("usage_mismatches"):
            raise AssertionError("P1 usage amounts differ")
    if not (
        result.get("events_ordered")
        and result.get("registry_filtered")
        and result.get("cost_reconciled")
        and result.get("no_card_anomaly")
    ):
        raise AssertionError("X observability evidence incomplete")
