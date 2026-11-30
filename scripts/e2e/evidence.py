"""Persist only known evidence fields, with credential redaction."""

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
    "work_item_expected_tokens",
    "work_item_expected_cost_usd",
    "work_item_observed_tokens",
    "work_item_observed_cost_usd",
    "no_card_anomaly",
    "probes",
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


def redact(value: object) -> object:
    if isinstance(value, str):
        return SECRET.sub("[REDACTED]", value)
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    return value


def safe_fields(row: dict[str, Any], allowed: set[str]) -> dict[str, Any]:
    selected = {key: row[key] for key in allowed if key in row}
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
    return cast(dict[str, Any], redact(selected))
