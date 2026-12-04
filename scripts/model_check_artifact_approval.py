"""Explore content-bound artifact approval in an isolated synthetic fixture."""

from __future__ import annotations

import sys
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from check_artifact_approvals import Artifact, Finding
    from factory_cli.model_checker import Action, Model, Parameter, Transition
    from factory_cli.model_report import Limits

ROOT = Path(__file__).resolve().parents[1]
SLUG = "2026-01-01-1-model"
STAGES = ("intent", "spec", "plan")


State = tuple[bool, tuple[str, ...]]


def initial_documents() -> tuple[str, ...]:
    return tuple(
        "---\nstatus: draft\n"
        + (f"{STAGES[index - 1]}: {STAGES[index - 1]}/{SLUG}.md\n" if index else "")
        + "---\n\nbody version 0\n"
        for index in range(len(STAGES))
    )


def approval_model(root: Path) -> Model[State]:  # noqa: PLR0915 - actions share a private fixture
    from check_artifact_approvals import (  # noqa: PLC0415
        approval_stamp,
        approval_status_refusal,
        check_one,
        digest,
        parse_text,
    )
    from factory_cli.model_checker import Action, Model, Progress, Transition  # noqa: PLC0415

    paths = tuple(root / stage / f"{SLUG}.md" for stage in STAGES)

    @lru_cache(maxsize=128)
    def parsed_text(index: int, text: str) -> Artifact:
        return parse_text(paths[index], text)

    @lru_cache(maxsize=8192)
    def observed(
        documents: tuple[str, ...],
    ) -> tuple[tuple[Artifact, ...], tuple[list[Finding], ...]]:
        parsed = tuple(parsed_text(index, text) for index, text in enumerate(documents))
        findings = tuple(
            check_one(root, item, linked=(parsed[index - 1] if index else None, []))
            for index, item in enumerate(parsed)
        )
        return parsed, findings

    @lru_cache(maxsize=8192)
    def expected_valid(documents: tuple[str, ...]) -> tuple[bool, ...]:
        parsed, _ = observed(documents)
        valid: list[bool] = []
        for index, artifact in enumerate(parsed):
            meta = artifact.meta
            matches = meta.get("status") == "approved" and meta.get("approved_digest") == digest(
                artifact
            )
            if index:
                ancestor = parsed[index - 1]
                matches = (
                    matches
                    and valid[index - 1]
                    and meta.get(f"{ancestor.stage}_digest") == ancestor.meta.get("approved_digest")
                )
            valid.append(matches)
        return tuple(valid)

    def validity(state: State) -> bool:
        parsed, findings = observed(state[1])
        actual: list[bool] = []
        for index, (artifact, check) in enumerate(zip(parsed, findings, strict=True)):
            actual.append(
                not check
                and artifact.meta.get("status") == "approved"
                and (not index or actual[-1])
            )
        return tuple(actual) == expected_valid(state[1])

    @lru_cache(maxsize=16384)
    def do_approve(documents: tuple[str, ...], stage: int, backfill: bool) -> Transition[State]:
        parsed, findings = observed(documents)
        if approval_status_refusal(parsed[stage], backfill) is not None:
            return Transition((False, documents), False)
        predecessor = parsed[stage - 1] if stage else None
        upstream = [finding for group in reversed(findings[:stage]) for finding in group]
        refusal, text = approval_stamp(parsed[stage], predecessor, upstream)
        if refusal is not None or text is None:
            return Transition((False, documents), False)
        updated = (*documents[:stage], text, *documents[stage + 1 :])
        return Transition((False, updated), True)

    def approval_action(index: int) -> Action[State]:
        def pre(state: State, param: Parameter) -> bool:
            documents = state[1]
            parsed, _ = observed(documents)
            available = parsed[index].meta.get("status") == "draft" or param == "backfill"
            return available and (index == 0 or expected_valid(documents)[index - 1])

        def apply(state: State, param: Parameter) -> Transition[State]:
            changed = do_approve(state[1], index, param == "backfill")
            return Transition((state[0], changed.state[1]), changed.accepted)

        def post(before: State, _param: Parameter, after: State) -> bool:
            return expected_valid(after[1])[index] and all(
                first == second
                for position, (first, second) in enumerate(zip(before[1], after[1], strict=True))
                if position != index
            )

        return Action(
            f"approve {STAGES[index]}", ("approve", "backfill"), pre, apply, post, STAGES[index]
        )

    def edit(state: State, param: Parameter) -> Transition[State]:
        if state[0]:
            return Transition(state, False)
        documents = list(state[1])
        if param == "deviation":
            note = "\n## Deviations\n\nModel record.\n"
            existing = documents[-1]
            documents[-1] = (
                existing.removesuffix(note) if existing.endswith(note) else existing + note
            )
        else:
            index = STAGES.index(str(param))
            existing = documents[index]
            before = "body version 0" if "body version 0" in existing else "body version 1"
            after = "body version 1" if before.endswith("0") else "body version 0"
            documents[index] = existing.replace(before, after, 1)
        return Transition((False, tuple(documents)), True)

    edit_action = Action("edit", (*STAGES, "deviation"), lambda s, _: not s[0], edit)
    freeze = Action(
        "freeze bodies",
        (None,),
        lambda s, _: not s[0],
        lambda s, _: Transition((True, s[1]), not s[0]),
    )
    wait: Action[State] = Action(
        "wait", (None,), lambda _s, _: True, lambda s, _: Transition(s, True)
    )
    return Model(
        ((False, initial_documents()),),
        (edit_action, freeze, wait, *(approval_action(index) for index in range(len(STAGES)))),
        invariants=(("approval validity matches the versioned bodies", validity),),
        progress=(
            Progress(
                "stable bodies can reach a valid plan",
                lambda s: s[0],
                lambda s: expected_valid(s[1])[-1],
                STAGES,
            ),
        ),
    )


def run(limits: Limits) -> dict[str, Any]:
    from factory_cli.model_checker import explore  # noqa: PLC0415

    with TemporaryDirectory(prefix="factory-approval-model-") as directory:
        return asdict(explore(approval_model(Path(directory)), limits))


def main() -> int:
    sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "shared/factory-cli")]
    from factory_cli.model_report import runner_main  # noqa: PLC0415

    return runner_main("artifact-approval", run)


if __name__ == "__main__":
    raise SystemExit(main())
