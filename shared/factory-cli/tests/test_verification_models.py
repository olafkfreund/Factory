"""The model entry point and ledger require the same evidence."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import pytest
from factory_cli.__main__ import main
from factory_cli.model_report import DEFAULT_LIMITS, MODELS, validate_report


def test_model_cli_is_bound_to_registered_descriptors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["verify", "model-check", "../model.json"], cwd=tmp_path)
    assert code == 2
    assert "registered model descriptor" in capsys.readouterr().err


def test_report_rejects_false_exhaustive_pass() -> None:
    model = MODELS[0]
    report = {
        "version": 1,
        "model": model.model,
        "limits": asdict(DEFAULT_LIMITS),
        "exhaustive": True,
        "assurance": "exhaustive",
        "states": 1,
        "attempts": 1,
        "progress": "passed",
        "failure": None,
        "limit": None,
        "prefix": [],
        "cycle": [],
    }
    assert validate_report(json.dumps(report).encode(), model, DEFAULT_LIMITS, 0, None) == report
    changes: tuple[dict[str, object], ...] = (
        {"model": "another-model"},
        {"limits": {}},
        {"failure": "unexpected state"},
        {"progress": "undecided"},
        {"exhaustive": 1},
    )
    for change in changes:
        with pytest.raises(ValueError):
            validate_report(
                json.dumps({**report, **change}).encode(), model, DEFAULT_LIMITS, 0, None
            )
