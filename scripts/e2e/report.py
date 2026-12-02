"""Campaign report over benchmark meta records with hidden-suite outcomes."""

import json
import math
import statistics
from pathlib import Path
from typing import Any, cast

from scripts.benchmarks.report import load_file, to_run
from scripts.e2e.evidence import safe_fields

REQUIRED_PINS = (
    "harness_revision",
    "designer_revision",
    "base_tree",
    "spec_digest",
    "artifacts_digest",
    "profile_digest",
)
PILOT_RECORD_FIELDS = {
    "instance_id",
    "project",
    "surface",
    "model",
    "repeat",
    "status",
    "failure",
    "failure_stage",
    "stage_results",
    "cost_usd",
    "hidden_green",
    "pilot",
}

GAPS = (
    "Surface and model are not crossed on one fixture",
    "P3 has no Gemini run",
    "P4 has no Codex run",
    "P5 runs Claude only",
    "Dropped-event probe deferred: no safe seam",
)


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    records = [
        safe_fields(
            row,
            {
                "instance_id",
                "project",
                "surface",
                "model",
                "status",
                "stage_results",
                "billing_mode",
                "total_tokens",
                "cost_usd",
                "hidden_green",
            },
        )
        for row in records
    ]
    costs = [
        cast(float, to_run(row).cost_usd)
        for row in records
        if row.get("hidden_green") is True
        and to_run(row).passed
        and to_run(row).cost_usd is not None
        and row.get("billing_mode") != "subscription"
    ]
    return {
        "journeys": len(records),
        "median_cost_per_accepted_build_usd": statistics.median(costs) if costs else None,
        "results": [
            {
                key: row.get(key)
                for key in (
                    "instance_id",
                    "project",
                    "surface",
                    "model",
                    "status",
                    "stage_results",
                    "billing_mode",
                    "total_tokens",
                )
            }
            | {
                "cost_usd": None
                if row.get("billing_mode") == "subscription"
                else row.get("cost_usd")
            }
            for row in records
        ],
        "known_gaps": GAPS,
    }


def _num_or_none(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value >= 0 else None


def _normalize_role(entry: object) -> tuple[str, str | None, str | None]:
    if isinstance(entry, dict):
        status, provider, model = (entry.get(key) for key in ("status", "provider", "model"))
        if (
            status == "executed"
            and isinstance(provider, str)
            and provider.strip()
            and isinstance(model, str)
            and model.strip()
        ):
            return "executed", provider, model
        if status == "unrun" and provider is None and model is None:
            return "unrun", None, None
    if entry == "unrun":
        return "unrun", None, None
    return "unknown", None, None


def _role_identities(entry: object) -> set[tuple[str, str | None, str | None]]:
    if isinstance(entry, list):
        return {_normalize_role(row) for row in entry}
    return {_normalize_role(entry)}


def _summarize_usage(
    usage: dict[str, Any],
) -> tuple[dict[str, float], list[str], list[str]]:
    known: dict[str, float] = {}
    missing: list[str] = []
    unrun: list[str] = []
    for producer, entry in sorted(usage.items()):
        if not isinstance(entry, dict):
            missing.append(producer)
            continue
        status = entry.get("status")
        cost = _num_or_none(entry.get("cost_usd"))
        if status == "unrun":
            unrun.append(producer)
        elif producer == "design" and entry.get("billing_mode") == "subscription":
            tokens = entry.get("tokens")
            if status != "known" or type(tokens) is not int or tokens < 0:
                missing.append(producer)
        elif status != "known" or cost is None:
            missing.append(producer)
        else:
            known[producer] = cost
    return known, missing, unrun


def _summarize_terminal_events(terminal_event: object) -> tuple[bool, list[str]]:
    if isinstance(terminal_event, bool):
        return terminal_event, [] if terminal_event else ["terminal_event"]
    if isinstance(terminal_event, dict) and terminal_event:
        missing = [
            key
            for key, val in sorted(terminal_event.items())
            if not (
                val is True
                or (
                    isinstance(val, dict)
                    and (val.get("present") is True or val.get("status") == "unrun")
                )
            )
        ]
        return not missing, missing
    return False, ["terminal_event"]


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _summarize_arm(row: dict[str, Any]) -> dict[str, Any]:
    pilot = _as_dict(row.get("pilot"))
    usage = _as_dict(pilot.get("usage"))
    known_cost, missing_usage, unrun_usage = _summarize_usage(usage)
    te_present, missing_te = _summarize_terminal_events(pilot.get("terminal_event"))
    elapsed_raw = pilot.get("elapsed_seconds")
    elapsed_total = (
        _num_or_none(elapsed_raw.get("total"))
        if isinstance(elapsed_raw, dict)
        else _num_or_none(elapsed_raw)
    )
    design_elapsed = _num_or_none(
        pilot.get("design_elapsed_seconds")
        or (elapsed_raw.get("design") if isinstance(elapsed_raw, dict) else None)
    )
    followup_elapsed = _num_or_none(
        pilot.get("followup_elapsed_seconds")
        or (elapsed_raw.get("followup") if isinstance(elapsed_raw, dict) else None)
    )
    raw_trace = pilot.get("traceability")
    traceability: list[Any] = raw_trace if isinstance(raw_trace, list) else []
    uncovered = [
        str(item["ac_id"])
        for item in traceability
        if isinstance(item, dict)
        and "ac_id" in item
        and (not item.get("tests") or item.get("status") in {"not_run", "skipped"})
    ]
    handbacks_raw = pilot.get("handbacks")
    handbacks = (
        handbacks_raw
        if isinstance(handbacks_raw, int) and not isinstance(handbacks_raw, bool)
        else len(handbacks_raw)
        if isinstance(handbacks_raw, list)
        else 0
    )
    raw_findings = pilot.get("actionable_findings")
    findings: list[Any] = list(raw_findings) if isinstance(raw_findings, list) else []
    stage_results = _as_dict(row.get("stage_results"))
    x_stage = _as_dict(stage_results.get("X"))
    hidden_green = pilot.get("hidden_green", row.get("hidden_green"))
    accepted_build = pilot.get("accepted_build")
    if accepted_build is None:
        accepted_build = hidden_green is True and row.get("status") == "passed"
    usage_complete = bool(usage) and not missing_usage and pilot.get("usage_incomplete") is not True
    if row.get("project") == "P1":
        usage_complete = (
            usage_complete
            and x_stage.get("cost_reconciled") is True
            and all(
                x_stage.get(field) is not False
                for field in ("events_ordered", "registry_filtered", "no_card_anomaly")
            )
        )
    subtotal = round(sum(known_cost.values()), 6) if known_cost else None
    if not usage_complete and "measured_subtotal_usd" in pilot:
        subtotal = pilot["measured_subtotal_usd"]
    subscription_design = pilot.get("design_billing_mode") == "subscription"
    design_cost = _num_or_none(pilot.get("design_cost_usd"))
    followup_cost = _num_or_none(pilot.get("followup_cost_usd"))
    return {
        "arm": pilot.get("arm"),
        "work_item": pilot.get("work_item"),
        "status": row.get("status"),
        "stop_stage": pilot.get("stop_stage"),
        "stop_reason": pilot.get("stop_reason"),
        "infra_failure": bool(pilot.get("infra_failure")),
        "accepted_build": bool(accepted_build),
        "hidden_green": hidden_green,
        "pins": pilot.get("pins") if isinstance(pilot.get("pins"), dict) else {},
        "runtime_roles": {
            role: list({tuple(sorted(row.items())): row for row in rows}.values())
            if isinstance(rows, list)
            else rows
            for role, rows in _as_dict(pilot.get("runtime_roles")).items()
        },
        "traceability": traceability,
        "uncovered_criteria": uncovered,
        "actionable_findings": findings,
        "handbacks": handbacks,
        "elapsed_seconds": elapsed_total,
        "design_elapsed_seconds": design_elapsed,
        "followup_elapsed_seconds": followup_elapsed,
        "design_cost_usd": None
        if subscription_design
        else (design_cost if design_cost is not None else known_cost.get("design")),
        "design_billing_mode": pilot.get("design_billing_mode"),
        "followup_cost_usd": followup_cost
        if followup_cost is not None
        else known_cost.get("followup"),
        "observed_cost_by_producer_usd": known_cost,
        **{
            field: pilot[field]
            for field in ("workitem_status", "usage_incomplete", "measured_subtotal_usd")
            if field in pilot
        },
        **{
            field: x_stage[field]
            for field in ("unavailable_reads", "missing_reads", "late_evidence")
            if field in x_stage
        },
        "missing_usage_producers": missing_usage,
        "unrun_producers": unrun_usage,
        "observed_subtotal_usd": subtotal,
        "observed_subtotal_reconciled": x_stage.get("cost_reconciled")
        if isinstance(x_stage, dict)
        else None,
        "usage_complete": usage_complete,
        "terminal_events_present": te_present,
        "missing_terminal_events": missing_te,
        "within_ceiling_claimable": usage_complete and te_present and not subscription_design,
        **({"ceiling_omitted_reason": "subscription_design"} if subscription_design else {}),
    }


def _check_pins(current_pins: dict[str, Any], pilot_pins: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    if any(not current_pins.get(k) or not pilot_pins.get(k) for k in REQUIRED_PINS):
        reasons.append("missing_pins")
    if any(
        current_pins.get(k) and pilot_pins.get(k) and current_pins.get(k) != pilot_pins.get(k)
        for k in REQUIRED_PINS
    ):
        reasons.append("pin_mismatch")
    return reasons


def _check_shared_roles(current_roles: dict[str, Any], pilot_roles: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    shared_roles = (set(current_roles) | set(pilot_roles)) - {"design", "designer", "followup"}
    if not shared_roles:
        return ["unknown_shared_role_runtime"]
    for role in sorted(shared_roles):
        current = _role_identities(current_roles.get(role))
        pilot = _role_identities(pilot_roles.get(role))
        if not current or not pilot or any(status == "unknown" for status, _, _ in current | pilot):
            reasons.append("unknown_shared_role_runtime")
        elif len(current) > 1 or len(pilot) > 1:
            reasons.append("conflicting_shared_role_runtime")
        elif current != pilot:
            reasons.append("shared_role_runtime_mismatch")
    return list(dict.fromkeys(reasons))


def _summarize_pair(project: str, arms: dict[str, dict[str, Any]]) -> dict[str, Any]:
    current = arms.get("current")
    pilot = arms.get("pilot")
    reasons: list[str] = []
    if not current or not pilot:
        reasons.append("missing_arm")
    else:
        if current["infra_failure"] or pilot["infra_failure"]:
            reasons.append("infra_failure")
        reasons.extend(_check_pins(current["pins"], pilot["pins"]))
        reasons.extend(_check_shared_roles(current["runtime_roles"], pilot["runtime_roles"]))
    reasons = list(dict.fromkeys(reasons))
    comparable = not reasons

    subscription_design = any(arm["design_billing_mode"] == "subscription" for arm in arms.values())
    if subscription_design:
        for arm in arms.values():
            arm.update(within_ceiling_claimable=False, ceiling_omitted_reason="subscription_design")
    telemetry_complete = bool(
        not subscription_design
        and current
        and pilot
        and current["usage_complete"]
        and pilot["usage_complete"]
        and current["terminal_events_present"]
        and pilot["terminal_events_present"]
        and comparable
        and current["observed_subtotal_usd"] is not None
        and pilot["observed_subtotal_usd"] is not None
    )
    cost_comparison = (
        {
            "current_usd": current["observed_subtotal_usd"],
            "pilot_usd": pilot["observed_subtotal_usd"],
            "delta_usd": round(
                pilot["observed_subtotal_usd"] - current["observed_subtotal_usd"], 6
            ),
        }
        if telemetry_complete and current and pilot
        else None
    )
    omitted_reason = (
        None
        if telemetry_complete
        else "missing_arm"
        if not (current and pilot)
        else "incomparable_pair"
        if not comparable
        else "subscription_design"
        if subscription_design
        else "incomplete_telemetry"
    )
    return {
        "project": project,
        "comparable": comparable,
        "incomparability_reasons": reasons,
        "arms": arms,
        "accepted_builds": {arm: int(bool(data["accepted_build"])) for arm, data in arms.items()},
        "hidden_failures": {arm: int(data["hidden_green"] is False) for arm, data in arms.items()},
        "uncovered_criteria": {arm: data["uncovered_criteria"] for arm, data in arms.items()},
        "actionable_findings": {arm: data["actionable_findings"] for arm, data in arms.items()},
        "handbacks": {arm: data["handbacks"] for arm, data in arms.items()},
        "elapsed_seconds": {arm: data["elapsed_seconds"] for arm, data in arms.items()},
        "design_overhead": {
            "elapsed_seconds": pilot["design_elapsed_seconds"] if pilot else None,
            "cost_usd": pilot["design_cost_usd"] if pilot else None,
        },
        "followup_overhead": {
            "elapsed_seconds": pilot["followup_elapsed_seconds"] if pilot else None,
            "cost_usd": pilot["followup_cost_usd"] if pilot else None,
        },
        "all_in_cost_comparison": cost_comparison,
        "cost_comparison_omitted_reason": omitted_reason,
        "within_ceiling_claimable": telemetry_complete,
    }


def pilot_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize paired current-vs-pilot campaign records with strict comparability checks.

    Expected input record shape (each item in ``rows``):
      - ``project``: fixture/project identifier (e.g. ``"P1"``, ``"P5"``)
      - ``status``: journey status (e.g. ``"passed"``, ``"failed"``, ``"stopped"``)
      - ``hidden_green``: optional bool for the independent hidden oracle outcome
      - ``stage_results``: optional stage map (e.g. ``stage_results.X.cost_reconciled``)
      - ``pilot``: nested dict containing:
          - ``arm``: ``"current"`` or ``"pilot"``
          - ``work_item``: exact work-item / correlation key
          - ``pins``: dict with ``harness_revision``, ``designer_revision``, ``base_tree``,
            ``spec_digest``, ``artifacts_digest``, ``profile_digest``
          - ``runtime_roles``: role -> list of scoped runtime observations with a source
            (readback, relay, or confirmed stop)
          - ``traceability``: list of RFC-0015 rows (``ac_id``, ``tests``,
            ``val_level``, ``status``, ``reason``)
          - ``usage``: mapping of producer -> ``{"status": "known"|"missing"|"unrun",
            "cost_usd": float | None}``
          - ``terminal_event``: bool or mapping of producer -> bool (missing stays visible)
          - ``elapsed_seconds``: total float or ``{"total", "design", "followup"}``
          - ``handbacks``: int or list
          - ``actionable_findings``: list of finding dicts or strings
    """
    sanitized = [safe_fields(row, PILOT_RECORD_FIELDS) for row in rows]
    grouped: dict[str, dict[str, dict[str, Any]]] = {}
    for row in sanitized:
        project = str(row.get("project") or "unknown")
        arm_data = _summarize_arm(row)
        arm = str(arm_data.get("arm") or "unknown")
        arms = grouped.setdefault(project, {})
        if arm not in {"current", "pilot"} or arm in arms:
            raise ValueError(f"invalid or duplicate pilot arm for {project}")
        arms[arm] = arm_data

    pairs = {project: _summarize_pair(project, arms) for project, arms in sorted(grouped.items())}
    comparable_count = sum(1 for pair in pairs.values() if pair["comparable"])
    return {
        "journeys": len(sanitized),
        "pairs": pairs,
        "comparable_pairs": comparable_count,
        "inconclusive_pairs": len(pairs) - comparable_count,
    }


def main(path: Path) -> str:
    files = (
        sorted(path.glob("*.meta.json")) + sorted(path.glob("*.jsonl")) if path.is_dir() else [path]
    )
    records = [row for file in files for row in load_file(file)]
    return json.dumps(summarize(records), indent=2)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("records", type=Path)
    print(main(parser.parse_args().records))  # noqa: T201
