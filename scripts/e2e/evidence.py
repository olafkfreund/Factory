"""Persist only known evidence fields, with credential redaction."""

import math
import re
from typing import Any, cast

SECRET = re.compile(
    r"(?i)(?:\b(?:Bearer|token)\s+|\b(?:acw_|cfk_|ghp_|gho_|ghs_|ghu_|ghr_|github_pat_))[A-Za-z0-9_\-.]+"
)
STAGE_FIELDS = {
    "status",
    "reason",
    "registered",
    "branch_protection",
    "projects",
    "cards",
    "ingested",
    "approved",
    "emitted",
    "from_plan",
    "task_id",
    "cost_usd",
    "needs_you",
    "review_findings",
    "terminal",
    "green",
    "code_diff",
    "plan_files_only",
    "review_recorded",
    "reviewer_model",
    "coder_model",
    "runtime_models",
    "merged_by_service",
    "checks_green",
    "triple_linked",
    "merged_head",
    "checked_head",
    "verdict_sha",
    "merge_sha",
    "hidden_suite_sha",
    "signals",
    "source_suite_verified",
    "hidden_green",
    "events_ordered",
    "registry_filtered",
    "cost_reconciled",
    "correlation_key",
    "reviewed_head",
    "qa_reviewed_sha",
    "writeback_verified",
    "tf_receipts",
    "missing_receipts",
    "receipt_scope_errors",
    "usage_mismatches",
    "unavailable_reads",
    "missing_reads",
    "late_evidence",
    "work_item_expected_tokens",
    "work_item_expected_cost_usd",
    "work_item_observed_tokens",
    "work_item_observed_cost_usd",
    "no_card_anomaly",
    "probes",
    "work_item",
    "criterion_ids",
    "stop_stage",
    "question_task",
    "question_id",
    "question_answered",
    "answer_delivered",
    "squashed",
    "question_variant",
    "expected_stop",
}
PROBE_FIELDS = {"status", "reason", "code", "field", "before", "after"}
PROBE_KEYS = set("abcdefghijklm")
RECEIPT_FIELDS = {
    "spec_id",
    "source_sha",
    "event_id",
    "source_tokens",
    "source_cost_usd",
    "receipt_tokens",
    "receipt_cost_usd",
}
PIN_FIELDS = {
    "harness_revision",
    "designer_revision",
    "base_tree",
    "spec_digest",
    "artifacts_digest",
    "profile_digest",
    "design_base_sha",
    "bundle_digest",
    "merge_sha",
    "tested_sha",
}
RUNTIME_ROLE_FIELDS = {"status", "provider", "model"}
RUNTIME_SERVICE_ROLES = {
    "pfactory": ("planning", "plan_review"),
    "aifactory": ("coding", "code_review"),
    "tfactory": ("verification",),
}
RUNTIME_DIAGNOSTIC = "malformed_runtime"
_PROVIDER = re.compile(r"[A-Za-z0-9_-]{1,32}")
_MODEL = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_SCOPE_ID = re.compile(r"[A-Za-z0-9_./:#=-]{1,256}")
_RUNTIME_SCOPE = {"repo_node_id", "project_id", "task_id", "correlation_key", "source_sha"}
_RUNTIME_SOURCES = ("readback", "relay", "confirmed_stop")
TRACEABILITY_FIELDS = {"ac_id", "ac_text", "tests", "val_level", "status", "reason"}
USAGE_PRODUCER_FIELDS = {
    "status",
    "cost_usd",
    "tokens",
    "input_tokens",
    "output_tokens",
    "reconciled",
    "overhead",
}
FINDING_FIELDS = {"criterion_id", "stage", "reason", "summary", "confirmed_by", "kind"}
CONTRADICTION_FIELDS = {"criterion_ids", "stage", "reason", "confirmed"}
ELAPSED_FIELDS = {"total", "design", "followup"}
PILOT_FIELDS = {
    "arm",
    "work_item",
    "pins",
    "runtime_roles",
    "traceability",
    "usage",
    "terminal_event",
    "elapsed_seconds",
    "design_elapsed_seconds",
    "followup_elapsed_seconds",
    "design_cost_usd",
    "design_billing_mode",
    "followup_cost_usd",
    "handbacks",
    "actionable_findings",
    "stop_stage",
    "stop_reason",
    "contradiction",
    "hidden_green",
    "accepted_build",
    "infra_failure",
    "workitem_status",
    "usage_incomplete",
    "measured_subtotal_usd",
}


def redact(value: object) -> object:
    if isinstance(value, str):
        return SECRET.sub("[REDACTED]", value)
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    return value


def _safe_mapping(
    value: object, allowed: set[str], *, allow_scalar: bool = False
) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    out: dict[str, Any] = {}
    for key, item in value.items():
        if isinstance(item, dict):
            out[str(key)] = {k: item[k] for k in allowed if k in item}
        elif allow_scalar and isinstance(item, (str, bool)):
            out[str(key)] = item
    return out


def _runtime_identity(row: dict[str, Any]) -> dict[str, str] | None:
    if row == {"status": "unrun"}:
        return {"status": "unrun"}
    if row.keys() != RUNTIME_ROLE_FIELDS or row["status"] != "executed":
        return None
    provider, model = row["provider"], row["model"]
    if (
        isinstance(provider, str)
        and _PROVIDER.fullmatch(provider)
        and isinstance(model, str)
        and _MODEL.fullmatch(model)
        and not (SECRET.search(provider) or SECRET.search(model))
    ):
        return {"status": "executed", "provider": provider, "model": model}
    return None


def runtime_entries(value: object, service: str) -> list[tuple[str, dict[str, str]]] | None:
    """Validate a producer's complete runtime list before retaining any of it."""
    if not isinstance(value, list) or len(value) > 32:  # noqa: PLR2004 - wire limit
        return None
    entries = []
    for row in value:
        if not isinstance(row, dict) or row.get("role") not in RUNTIME_SERVICE_ROLES[service]:
            return None
        identity = _runtime_identity({key: item for key, item in row.items() if key != "role"})
        if identity is None:
            return None
        entries.append((row["role"], identity))
    return entries


def _safe_runtime_roles(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    roles: dict[str, Any] = {}
    for role, rows in value.items():
        if not isinstance(role, str) or not _PROVIDER.fullmatch(role) or SECRET.search(role):
            continue
        if not isinstance(rows, list):
            # Historical report rows used one identity per role.
            if rows in ("unknown", "unrun"):
                roles[role] = rows
            elif isinstance(rows, dict):
                roles[role] = _runtime_identity(rows) or {"diagnostic": RUNTIME_DIAGNOSTIC}
            elif isinstance(rows, str) and "/" in rows:
                provider, model = rows.split("/", 1)
                roles[role] = _runtime_identity(
                    {"status": "executed", "provider": provider, "model": model}
                ) or {"diagnostic": RUNTIME_DIAGNOSTIC}
            continue
        cleaned = []
        for row in rows:
            if not isinstance(row, dict) or row.get("source") not in _RUNTIME_SOURCES:
                cleaned.append({"diagnostic": RUNTIME_DIAGNOSTIC})
                continue
            scope = {
                field: item
                for field in _RUNTIME_SCOPE
                if isinstance(item := row.get(field), str)
                and _SCOPE_ID.fullmatch(item)
                and not SECRET.search(item)
            }
            identity = _runtime_identity({k: row[k] for k in RUNTIME_ROLE_FIELDS if k in row})
            stopped = row["source"] == "confirmed_stop"
            required = {"repo_node_id"} if stopped else {"repo_node_id", "task_id"}
            if not stopped and role.startswith("verification_"):
                required.update(("correlation_key", "source_sha"))
            if row["source"] == "relay":
                required.add("correlation_key")
            if (
                "diagnostic" in row
                or identity is None
                or scope.keys() != (row.keys() & _RUNTIME_SCOPE)
                or not required <= scope.keys()
                or (stopped and identity["status"] != "unrun")
            ):
                identity = {"diagnostic": RUNTIME_DIAGNOSTIC}
            cleaned.append({**scope, "source": row["source"], **identity})
        roles[role] = cleaned
    return roles


def _safe_pilot_usage(selected: dict[str, Any]) -> None:
    billing_mode = selected.pop("design_billing_mode", None)
    if billing_mode in ("metered", "subscription"):
        selected["design_billing_mode"] = billing_mode
    if "usage" in selected:
        selected["usage"] = _safe_mapping(selected["usage"], USAGE_PRODUCER_FIELDS)
        design = selected["usage"].get("design")
        if isinstance(design, dict) and billing_mode in ("metered", "subscription"):
            design["billing_mode"] = billing_mode
            if billing_mode == "subscription":
                design.pop("cost_usd", None)
    if billing_mode == "subscription":
        selected.pop("design_cost_usd", None)


def _safe_pilot(pilot: dict[str, Any]) -> dict[str, Any]:
    """Filter pilot metadata to allowlisted fields, excluding raw test source."""
    selected = {key: pilot[key] for key in PILOT_FIELDS if key in pilot}
    status = selected.get("workitem_status")
    if status not in ("not_requested", "available", "missing", "unavailable", "error"):
        selected.pop("workitem_status", None)
    if type(selected.get("usage_incomplete")) is not bool:
        selected.pop("usage_incomplete", None)
    amount = selected.get("measured_subtotal_usd")
    if (
        not isinstance(amount, int | float)
        or isinstance(amount, bool)
        or not 0 <= amount < math.inf
    ):
        selected.pop("measured_subtotal_usd", None)
    if isinstance(selected.get("pins"), dict):
        selected["pins"] = {k: selected["pins"][k] for k in PIN_FIELDS if k in selected["pins"]}
    if "runtime_roles" in selected:
        selected["runtime_roles"] = _safe_runtime_roles(selected["runtime_roles"])
    _safe_pilot_usage(selected)
    if isinstance(selected.get("terminal_event"), dict):
        selected["terminal_event"] = _safe_mapping(
            selected["terminal_event"], {"present", "status", "reason"}, allow_scalar=True
        )
    if isinstance(selected.get("elapsed_seconds"), dict):
        selected["elapsed_seconds"] = {
            k: selected["elapsed_seconds"][k]
            for k in ELAPSED_FIELDS
            if k in selected["elapsed_seconds"]
        }
    if isinstance(selected.get("traceability"), list):
        selected["traceability"] = [
            {k: item[k] for k in TRACEABILITY_FIELDS if k in item}
            for item in selected["traceability"]
            if isinstance(item, dict)
        ]
    if isinstance(selected.get("actionable_findings"), list):
        selected["actionable_findings"] = [
            {k: item[k] for k in FINDING_FIELDS if k in item} if isinstance(item, dict) else item
            for item in selected["actionable_findings"]
            if isinstance(item, (dict, str))
        ]
    if isinstance(selected.get("contradiction"), dict):
        selected["contradiction"] = {
            k: selected["contradiction"][k]
            for k in CONTRADICTION_FIELDS
            if k in selected["contradiction"]
        }
    return selected


def safe_fields(row: dict[str, Any], allowed: set[str]) -> dict[str, Any]:
    selected = {key: row[key] for key in allowed if key in row}
    for field in ("missing_reads", "unavailable_reads"):
        if field in selected:
            reads = selected[field]
            selected[field] = (
                [
                    name
                    for name in reads
                    if name in ("work_item", "timeline", "anomalies", "token_totals")
                ]
                if isinstance(reads, list)
                else []
            )
    if "late_evidence" in selected and type(selected["late_evidence"]) is not bool:
        selected.pop("late_evidence")
    if "stage_results" in selected:
        selected["stage_results"] = {
            stage: safe_fields(result, STAGE_FIELDS)
            for stage, result in selected["stage_results"].items()
            if stage in {"S1", "S2", "S3", "S4", "S5", "X"} and isinstance(result, dict)
        }
    if "probes" in selected:
        selected["probes"] = {
            probe: safe_fields(result, PROBE_FIELDS)
            for probe, result in selected["probes"].items()
            if probe in PROBE_KEYS and isinstance(result, dict)
        }
    if "tf_receipts" in selected:
        selected["tf_receipts"] = {
            role: safe_fields(receipt, RECEIPT_FIELDS)
            for role, receipt in selected["tf_receipts"].items()
            if role in {"pre_merge", "post_merge"} and isinstance(receipt, dict)
        }
    if isinstance(selected.get("pilot"), dict):
        selected["pilot"] = _safe_pilot(selected["pilot"])
    return cast(dict[str, Any], redact(selected))
