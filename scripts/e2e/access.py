"""Offline oracles for the project-access E2E (#3905, spec D7). No network here."""

from collections.abc import Iterable, Sequence
from typing import Any

HTTP_NOT_FOUND = 404
REVOCATION_SECONDS = 60

# Every negative case from spec D7; the live run must report one result for each.
NEGATIVE_CASES = (
    "reserved_scope_api_key",
    "personal_vs_ownerless_key",
    "cross_org_delegation",
    "inactive_subject",
    "spoofed_principal_headers",
    "editor_dedicated_credential",
    "duplicate_repo_names",
    "hidden_vs_unbound",
    "poll_backfill_race",
    "upstream_503_proxies",
)


def hidden_status_ok(status: int) -> bool:
    """A project the user cannot see is a 404, never a 403 (which would confirm it exists)."""
    return status == HTTP_NOT_FOUND


def leaks(payload: Any, hidden: Iterable[str]) -> list[str]:
    """Hidden ids or slugs found anywhere in a list, search, count or stream frame."""
    needles = {h for h in hidden if h}
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                walk(key)
                walk(value)
        elif isinstance(node, list | tuple):
            for item in node:
                walk(item)
        elif isinstance(node, str):
            found.update(n for n in needles if n in node)

    walk(payload)
    return sorted(found)


def revoked_in_time(samples: Sequence[tuple[float, bool]], revoked_at: float) -> bool:
    """Visibility samples as (time, visible): gone within 60 s of revocation, and it stays gone.
    The journey appends post-reconnect samples to the same list."""
    if not any(visible for t, visible in samples if t < revoked_at):
        return False  # never seen visible before revocation: nothing was revoked
    after = [(t, visible) for t, visible in samples if t >= revoked_at]
    gone = [t for t, visible in after if not visible]
    if not gone or min(gone) - revoked_at > REVOCATION_SECONDS:
        return False
    return not any(visible for t, visible in after if t >= min(gone))


def missing_cases(results: dict[str, bool]) -> list[str]:
    """Negative cases not run or not passing."""
    return [case for case in NEGATIVE_CASES if results.get(case) is not True]
