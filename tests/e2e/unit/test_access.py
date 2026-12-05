"""Offline checks for the project-access oracles (#3905)."""

from scripts.e2e import access


def test_hidden_is_404_not_403() -> None:
    assert access.hidden_status_ok(404)
    assert not access.hidden_status_ok(403)
    assert not access.hidden_status_ok(200)


def test_leaks_finds_nested_ids_and_keys() -> None:
    frame = {"data": [{"project": {"slug": "proj-h"}}, {"x": "task for H-123 queued"}]}
    assert access.leaks(frame, ["proj-h", "H-123", "other"]) == ["H-123", "proj-h"]
    assert access.leaks({"slug": "proj-v"}, ["proj-h"]) == []


def test_revocation_window_and_reconnect() -> None:
    ok = [(0, True), (30, True), (50, False), (90, False)]
    assert access.revoked_in_time(ok, 10)
    assert not access.revoked_in_time([(0, True), (80, False)], 10)  # too slow
    assert not access.revoked_in_time([(0, True), (30, False), (60, True)], 10)  # reappears
    assert not access.revoked_in_time([(0, True), (30, True)], 10)  # never gone
    assert not access.revoked_in_time([(20, False)], 10)  # never seen visible


def test_missing_cases_requires_every_negative_case() -> None:
    done = dict.fromkeys(access.NEGATIVE_CASES, True)
    assert access.missing_cases(done) == []
    done["inactive_subject"] = False
    del done["hidden_vs_unbound"]
    assert access.missing_cases(done) == ["inactive_subject", "hidden_vs_unbound"]
