"""Regression cases for complete search and its progress witnesses."""

from __future__ import annotations

import pytest
from factory_cli import model_checker
from factory_cli.model_checker import Action, Model, Progress, Transition, explore
from factory_cli.model_report import Limits


def test_shortest_trace_uses_breadth_first_discovery() -> None:
    forward = {0: 1, 1: 2, 2: 3}
    actions: tuple[Action[int], ...] = (
        Action(
            "walk",
            (None,),
            lambda s, _: s in forward,
            lambda s, _: Transition(forward.get(s, s), s in forward),
        ),
        Action(
            "jump",
            (None,),
            lambda s, _: s == 0,
            lambda s, _: Transition(3 if s == 0 else s, s == 0),
        ),
    )
    result = explore(Model((0, 1), actions, invariants=(("small", lambda s: s < 3),)))
    assert result.failure == "invariant: small"
    assert [step.action for step in result.prefix] == ["jump"]


def test_progress_uses_full_graph_enabledness_for_weak_fairness() -> None:
    actions: tuple[Action[int], ...] = (
        Action("wait", (None,), lambda _s, _: True, lambda s, _: Transition(s, True)),
        Action(
            "finish",
            (None,),
            lambda s, _: s == 0,
            lambda s, _: Transition(1 if s == 0 else s, s == 0),
            group="complete",
        ),
    )
    progress: Progress[int] = Progress("done", lambda s: s == 0, lambda s: s == 1, ("complete",))
    fair_result = explore(Model((0,), actions, progress=(progress,)))
    assert fair_result.exhaustive and fair_result.failure is None
    unfair_result = explore(
        Model((0,), actions, progress=(Progress("done", progress.trigger, progress.goal),))
    )
    assert unfair_result.failure == "progress: done"
    assert [step.action for step in unfair_result.cycle] == ["wait"]


def test_model_stops_at_bound_without_claiming_progress() -> None:
    step: Action[int] = Action(
        "increment", (None,), lambda _s, _: True, lambda s, _: Transition(s + 1, True)
    )
    result = explore(Model((0,), (step,)), Limits(states=2, transitions=8, depth=3, seconds=5))
    assert result.exhaustive is False and result.progress == "undecided"
    assert result.limit == "states" and result.failure is None


def test_liveness_uses_shortest_prefix_across_triggers() -> None:
    moves = {0: 1, 1: 2, 2: 3, 3: 6, 4: 5}
    advance: Action[int] = Action(
        "advance",
        (None,),
        lambda s, _: s in moves,
        lambda s, _: Transition(moves.get(s, s), s in moves),
    )
    branch: Action[int] = Action(
        "branch", (None,), lambda s, _: s == 0, lambda s, _: Transition(4 if s == 0 else s, s == 0)
    )
    model = Model(
        (0,),
        (advance, branch),
        terminal=lambda s: s in (5, 6),
        progress=(Progress("finish", lambda s: s in (1, 5, 6), lambda _s: False),),
    )
    result = explore(model)
    assert result.failure == "progress: finish"
    assert [step.after for step in result.prefix] == [4, 5]
    assert result.cycle[0].action == "terminal stutter"


def test_fair_cycle_replays_group_witnesses() -> None:
    action: Action[int] = Action(
        "advance",
        (None,),
        lambda _s, _: True,
        lambda s, _: Transition(1 - s, True),
        group="advance",
    )
    model = Model(
        (0,),
        (action,),
        progress=(Progress("finish", lambda _s: True, lambda _s: False, ("advance",)),),
    )
    result = explore(model)
    assert result.progress == "failed" and result.exhaustive
    assert [(edge.before, edge.after) for edge in result.cycle] == [(0, 1), (1, 0)]
    assert result == explore(model)
    satisfied: Progress[int] = Progress(
        "already finished", lambda _s: True, lambda _s: True, ("advance",)
    )
    assert explore(Model((0,), (action,), progress=(satisfied,))).progress == "passed"


def test_expected_refusal_cannot_change_state() -> None:
    action: Action[int] = Action(
        "denied", (None,), lambda _s, _: False, lambda s, _: Transition(s + 1, False)
    )
    result = explore(Model((0,), (action,)))
    assert result.failure == "refusal changed state: denied"
    assert result.prefix[0].action == "denied"


def test_depth_frontier_cannot_hide_new_states() -> None:
    step: Action[int] = Action(
        "increment", (None,), lambda _s, _: True, lambda s, _: Transition(s + 1, True)
    )
    result = explore(Model((0,), (step,)), Limits(depth=1))
    assert result.limit == "depth" and result.progress == "undecided"
    result = explore(Model((0,), (step,)), Limits(transitions=1))
    assert result.limit == "transitions" and result.attempts == 1


def test_invalid_predicate_and_unexpected_deadlock_fail() -> None:
    from typing import cast  # noqa: PLC0415

    refused: Action[int] = Action(
        "possibly refused",
        (None,),
        lambda _s, _: cast("bool", None),
        lambda s, _: Transition(s, False),
    )
    assert (
        explore(Model((0,), (refused,))).failure
        == "invalid predicate: precondition: possibly refused"
    )
    assert explore(Model((0,), ())).failure == "deadlock"
    assert explore(Model((0,), (), terminal=lambda _s: True)).exhaustive


def test_deadline_in_progress_analysis_does_not_make_a_proof(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [0.0]
    monkeypatch.setattr(model_checker, "monotonic", lambda: clock[0])
    wait: Action[int] = Action(
        "wait", (None,), lambda _s, _: True, lambda s, _: Transition(s, True)
    )

    def goal(_state: int) -> bool:
        clock[0] = 2.0
        return False

    result = explore(
        Model((0,), (wait,), progress=(Progress("finish", lambda _s: True, goal),)),
        Limits(seconds=1),
    )
    assert result.states == 1 and result.attempts == 1
    assert not result.exhaustive and result.limit == "seconds" and result.progress == "undecided"


def test_parallel_revisit_edges_keep_each_fairness_group() -> None:
    actions: tuple[Action[int], ...] = tuple(
        Action(group, (None,), lambda _s, _: True, lambda s, _: Transition(s, True), group=group)
        for group in ("first", "second")
    )
    progress: Progress[int] = Progress(
        "finish", lambda _s: True, lambda _s: False, ("first", "second")
    )
    result = explore(Model((0,), actions, progress=(progress,)))
    assert result.failure == "progress: finish"
    assert {step.group for step in result.cycle} == {"first", "second"}


def test_depth_cutoff_still_checks_other_frontier_attempts() -> None:
    def fail(_s: int, _param: object) -> Transition[int]:
        raise ValueError("fixture adapter error")

    actions: tuple[Action[int], ...] = (
        Action(
            "start or deepen", (None,), lambda _s, _: True, lambda s, _: Transition(s + 1, True)
        ),
        Action(
            "inspect",
            (None,),
            lambda _s, _: False,
            lambda s, p: Transition(s, False) if s == 0 else fail(s, p),
        ),
    )
    result = explore(Model((0,), actions), Limits(depth=1))
    assert not result.exhaustive and result.limit == "depth"
    assert result.failure == "adapter raised ValueError"
    assert [step.action for step in result.prefix] == ["start or deepen", "inspect"]


def test_boolean_and_integer_states_cannot_silently_alias() -> None:
    action: Action[int | bool] = Action(
        "different type", (None,), lambda _s, _: True, lambda _s, _: Transition(True, True)
    )
    result = explore(Model((1,), (action,)))
    assert result.failure == "ambiguous canonical state equality" and not result.exhaustive
