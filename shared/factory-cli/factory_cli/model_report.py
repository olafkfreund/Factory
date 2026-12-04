"""Versioned model check contract shared by local dispatch and the evidence validator."""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Callable, Hashable
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any, TypeVar

if TYPE_CHECKING:
    from factory_cli.model_checker import Result

State = TypeVar("State", bound=Hashable)
DESCRIPTOR_VERSION = 1
REPORT_VERSION = 1
FAILURE = 1
INVALID = 2
MAX_LIMITS = {"states": 20_000, "transitions": 250_000, "depth": 64, "seconds": 30}


@dataclass(frozen=True)
class Limits:
    states: int = MAX_LIMITS["states"]
    transitions: int = MAX_LIMITS["transitions"]
    depth: int = MAX_LIMITS["depth"]
    seconds: int = MAX_LIMITS["seconds"]

    def __post_init__(self) -> None:
        for name, value in asdict(self).items():
            maximum = MAX_LIMITS[name]
            if type(value) is not int or not 1 <= value <= maximum:
                raise ValueError(f"{name} must be an integer from 1 to {maximum}")


DEFAULT_LIMITS = Limits()


@dataclass(frozen=True)
class RegisteredModel:
    model: str
    runner: str

    @property
    def descriptor(self) -> str:
        return f"scripts/models/{self.model}.json"

    @property
    def property_id(self) -> str:
        return f"model-{self.model}"

    @property
    def required_coverage(self) -> tuple[str, ...]:
        common = (self.descriptor, self.runner)
        if self.model == "artifact-approval":
            return (
                *common,
                "scripts/check_artifact_approvals.py",
                "scripts/selftest_report.py",
                "shared/factory-cli/factory_cli/model_checker.py",
                "shared/factory-cli/factory_cli/model_report.py",
            )
        return (
            *common,
            "scripts/models/requirements-model-check.txt",
            "apps/backend/cfactory/card_intake.py",
            "apps/backend/cfactory/cards.py",
            "apps/backend/cfactory/models.py",
            "apps/backend/cfactory/status_taxonomy.py",
            "apps/backend/cfactory/_contracts/factory_contracts",
        )

    @property
    def argv(self) -> list[str]:
        return ["python3", "-I", self.runner]


MODELS = (
    RegisteredModel("artifact-approval", "scripts/model_check_artifact_approval.py"),
    RegisteredModel("cfactory-card-lifecycle", "scripts/model_check_cfactory_card.py"),
)
BY_DESCRIPTOR = {model.descriptor: model for model in MODELS}
BY_ID = {model.property_id: model for model in MODELS}


def add_limit_options(parser: argparse.ArgumentParser) -> None:
    for name, limit in MAX_LIMITS.items():
        parser.add_argument(f"--{name}", type=int, default=limit)


def selected_limits(args: argparse.Namespace) -> Limits:
    return Limits(**{name: getattr(args, name) for name in MAX_LIMITS})


def limit_args(limits: Limits) -> list[str]:
    return [item for name, value in asdict(limits).items() for item in (f"--{name}", str(value))]


def read_descriptor(model: RegisteredModel, raw: bytes) -> dict[str, Any]:
    descriptor = json.loads(raw)
    if (
        not isinstance(descriptor, dict)
        or type(descriptor.get("version")) is not int
        or descriptor["version"] != DESCRIPTOR_VERSION
        or descriptor.get("model") != model.model
    ):
        raise ValueError("invalid registered model descriptor")
    if model.model == "artifact-approval" and descriptor.keys() != {"version", "model"}:
        raise ValueError("unexpected fields in artifact approval descriptor")
    if model.model == "cfactory-card-lifecycle" and not (
        descriptor.keys() == {"version", "model", "engine_commit", "engine_sha256"}
        and isinstance(descriptor["engine_commit"], str)
        and re.fullmatch(r"[0-9a-f]{40}", descriptor["engine_commit"])
        and isinstance(descriptor["engine_sha256"], dict)
        and descriptor["engine_sha256"].keys() == {"model_checker.py", "model_report.py"}
        and all(
            isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
            for value in descriptor["engine_sha256"].values()
        )
    ):
        raise ValueError("invalid committed CFactory engine pin")
    return descriptor


def validate_report(
    raw: bytes, model: RegisteredModel, limits: Limits, exit_code: int, engine_commit: str | None
) -> dict[str, Any]:
    report = json.loads(raw)
    if not isinstance(report, dict) or report.get("model") != model.model:
        raise ValueError("model report identity does not match the registered runner")
    reported_limits = report.get("limits")
    complete = report.get("exhaustive")
    failure = report.get("failure")
    cutoff = report.get("limit")
    progress = report.get("progress")
    if not (
        type(report.get("version")) is int
        and report["version"] == REPORT_VERSION
        and isinstance(reported_limits, dict)
        and reported_limits == asdict(limits)
        and all(type(value) is int for value in reported_limits.values())
        and type(complete) is bool
        and report.get("assurance") == ("exhaustive" if complete else "bounded")
        and (failure is None or (isinstance(failure, str) and bool(failure.strip())))
        and (cutoff is None or (isinstance(cutoff, str) and cutoff in MAX_LIMITS))
        and (not complete or cutoff is None)
        and (complete or failure is not None or cutoff is not None)
        and progress in ("passed", "failed", "undecided")
        and (progress == "passed") == (complete and failure is None)
        and (progress != "failed" or (failure is not None and bool(report.get("cycle"))))
        and isinstance(report.get("prefix"), list)
        and isinstance(report.get("cycle"), list)
        and type(report.get("states")) is int
        and (1 if complete else 0) <= report["states"] <= limits.states
        and type(report.get("attempts")) is int
        and 0 <= report["attempts"] <= limits.transitions
        and exit_code == (0 if complete and failure is None else FAILURE)
        and (engine_commit is None or report.get("engine_commit") == engine_commit)
    ):
        raise ValueError("invalid model report for the requested bounds and outcome")
    return report


def runner_main(
    model: str,
    run: Callable[[Limits], Result[State]],
    metadata: dict[str, object] | None = None,
) -> int:
    parser = argparse.ArgumentParser()
    add_limit_options(parser)
    args = parser.parse_args()
    try:
        limits = selected_limits(args)
    except ValueError as exc:
        parser.error(str(exc))
    result = run(limits)
    report = {
        **(metadata or {}),
        **asdict(result),
        "version": REPORT_VERSION,
        "model": model,
        "limits": asdict(limits),
        "assurance": "exhaustive" if result.exhaustive else "bounded",
    }
    print(json.dumps(report, separators=(",", ":")))  # noqa: T201 - model report protocol
    return 0 if result.exhaustive and result.failure is None else FAILURE
