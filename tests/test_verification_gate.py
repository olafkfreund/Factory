"""The verdict sentence names every level that did not pass (#4082)."""

# scripts/ is put on sys.path by tests/conftest.py.
import pytest
import verification_gate


def _claim(*levels: tuple[str, str]) -> str:
    block = verification_gate.normalize_verification(
        {
            "target_level": "VAL-2",
            "achieved_level": "VAL-2",
            "levels": [
                {"level": level, "status": status, "reason": "why"} for level, status in levels
            ],
        }
    )
    return str(block["claim"])


@pytest.mark.parametrize("status", ["not_run", "skipped"])
def test_every_level_that_did_not_pass_is_named(status: str) -> None:
    claim = _claim(
        ("VAL-0", "passed"), ("VAL-1", status), ("VAL-2", "passed"), ("VAL-3", "not_run")
    )
    assert claim == (f"Verified to VAL-2. NOT verified: VAL-1 {status} (why); VAL-3 not_run (why).")


def test_a_failed_lowest_level_reads_not_verified() -> None:
    claim = _claim(("VAL-0", "failed"), ("VAL-2", "passed"))
    assert claim == "NOT VERIFIED beyond static at best — VAL-0 failed (why)"


def test_self_tests() -> None:
    verification_gate._test()
