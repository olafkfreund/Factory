"""Run a registered finite model from a committed, trusted checkout."""

from __future__ import annotations

import json
import subprocess
from dataclasses import asdict
from pathlib import Path
from typing import Any

from factory_cli.model_report import (
    BY_DESCRIPTOR,
    REPORT_VERSION,
    Limits,
    limit_args,
    validate_report,
)
from factory_cli.verification import (
    LEDGER,
    OUTPUT_LIMIT,
    TIMEOUT,
    Tree,
    VerificationError,
    checkout,
    contains,
    covered_hash,
    covers,
    git_bytes,
    ledger,
    model_definition,
    run_check,
)


def operate_model(cwd: Path, model_file: str, limits: Limits) -> tuple[dict[str, Any], int]:
    model = BY_DESCRIPTOR.get(model_file)
    if model is None:
        return {"error": "provide a registered model descriptor path"}, 2
    try:
        root = checkout(cwd)
        commit = git_bytes(root, "rev-parse", "HEAD").decode().strip()
        committed, working = Tree(root, commit), Tree(root)
        row = ledger(committed).get(model.property_id)
        if row is None:
            raise VerificationError(
                "commit the registered model's ledger property before running it"
            )
        engine_commit = model_definition(committed, row, model)
        paths = covers(row)
        if (
            ledger(working).get(model.property_id) != row
            or any(
                committed.entries.get(path) != working.entries.get(path)
                for path in committed.entries.keys() | working.entries.keys()
                if path == LEDGER or contains(paths, path)
            )
            or covered_hash(committed, row) != covered_hash(working, row)
        ):
            raise VerificationError("commit registered model inputs before running it")
        command = {**row, "command": json.dumps([*model.argv, *limit_args(limits)])}
        try:
            code, report, errors = run_check(committed, command, capture=True, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            return {
                "model": model.model,
                "commit": commit,
                "version": REPORT_VERSION,
                "limits": asdict(limits),
                "assurance": "bounded",
                "exhaustive": False,
                "progress": "undecided",
                "states": 0,
                "attempts": 0,
                "failure": None,
                "limit": "seconds",
                "prefix": [],
                "cycle": [],
            }, 1
        if errors or len(report) > OUTPUT_LIMIT:
            raise VerificationError("registered model runner returned an invalid report")
        parsed = validate_report(report, model, limits, code, engine_commit)
        return {**parsed, "commit": commit}, code
    except VerificationError as exc:
        return {"error": str(exc)}, 2
    except (TypeError, ValueError, OSError, RuntimeError):
        return {"error": "unable to read or run the registered model"}, 2
