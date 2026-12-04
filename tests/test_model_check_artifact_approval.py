"""Check the approval model through its normal runner."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_approval_model_completes() -> None:
    result = subprocess.run(  # noqa: S603 - fixed local model runner
        [sys.executable, "-I", str(ROOT / "scripts/model_check_artifact_approval.py")],
        cwd=ROOT,
        capture_output=True,
        check=False,
        timeout=40,
    )
    assert result.returncode == 0, result.stdout
    report = json.loads(result.stdout)
    assert report["exhaustive"] is True
    assert report["progress"] == "passed"
