"""Bounded breadth-first checking of finite, deterministic transition models."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Hashable, Iterator
from dataclasses import dataclass, field
from heapq import heappop, heappush
from itertools import count
from time import monotonic
from typing import Generic, TypeAlias, TypeVar

from factory_cli.model_report import DEFAULT_LIMITS, Limits

State = TypeVar("State", bound=Hashable)
Parameter: TypeAlias = "str | int | bool | None | tuple[Parameter, ...]"
Predicate: TypeAlias = Callable[[State], bool]


@dataclass(frozen=True)
class Transition(Generic[State]):
    state: State
    accepted: bool


@dataclass(frozen=True)
class Action(Generic[State]):
    name: str
    parameters: tuple[Parameter, ...]
    pre: Callable[[State, Parameter], bool]
    apply: Callable[[State, Parameter], Transition[State]]
    post: Callable[[State, Parameter, State], bool] = lambda _before, _param, _after: True
    group: str | None = None


@dataclass(frozen=True)
class Progress(Generic[State]):
    name: str
    trigger: Predicate[State]
    goal: Predicate[State]
    fairness: tuple[str, ...] = ()


@dataclass(frozen=True)
class Model(Generic[State]):
    initial: tuple[State, ...]
    actions: tuple[Action[State], ...]
    invariants: tuple[tuple[str, Predicate[State]], ...] = ()
    terminal: Predicate[State] = lambda _state: False
    progress: tuple[Progress[State], ...] = ()


@dataclass(frozen=True)
class Step(Generic[State]):
    before: State
    action: str
    parameter: Parameter
    after: State
    group: str | None = None


@dataclass
class Result(Generic[State]):
    states: int = 0
    attempts: int = 0
    exhaustive: bool = False
    progress: str = "undecided"
    failure: str | None = None
    limit: str | None = None
    prefix: list[Step[State]] = field(default_factory=list)
    cycle: list[Step[State]] = field(default_factory=list)


class ModelError(ValueError):
    """A model predicate, adapter or property did not hold."""


class ModelLimitError(RuntimeError):
    """The exploration or progress analysis reached a resource bound."""


def canonical(value: object) -> bool:
    if type(value) is tuple:
        return all(canonical(item) for item in value)
    return value is None or type(value) in (str, int, bool)


def same_state(first: object, second: object) -> bool:
    if type(first) is tuple and type(second) is tuple:
        return len(first) == len(second) and all(
            same_state(a, b) for a, b in zip(first, second, strict=True)
        )
    return type(first) is type(second) and first == second


def predicate(value: bool, name: str) -> bool:
    if type(value) is not bool:
        raise ModelError(f"invalid predicate: {name}")
    return value


def check_time(deadline: float) -> None:
    if monotonic() >= deadline:
        raise ModelLimitError("seconds")


def invariant(model: Model[State], state: State) -> None:
    for name, check in model.invariants:
        label = f"invariant: {name}"
        if not predicate(check(state), label):
            raise ModelError(label)


def trace(parents: dict[State, Step[State] | None], state: State) -> list[Step[State]]:
    steps = []
    while (edge := parents[state]) is not None:
        steps.append(edge)
        state = edge.before
    steps.reverse()
    return steps


def attempt(action: Action[State], state: State, param: Parameter) -> Transition[State]:
    expected = predicate(action.pre(state, param), f"precondition: {action.name}")
    change = action.apply(state, param)
    if (
        not isinstance(change, Transition)
        or type(change.accepted) is not bool
        or not canonical(change.state)
    ):
        raise ModelError(f"invalid transition: {action.name}")
    if change.accepted != expected:
        raise ModelError(f"acceptance: {action.name}")
    if not change.accepted and not same_state(change.state, state):
        raise ModelError(f"refusal changed state: {action.name}")
    return change


@dataclass
class Search(Generic[State]):
    model: Model[State]
    limits: Limits
    deadline: float
    result: Result[State] = field(default_factory=Result)
    graph: dict[State, list[Step[State]]] = field(default_factory=dict)
    parents: dict[State, Step[State] | None] = field(default_factory=dict)
    representatives: dict[State, State] = field(default_factory=dict)
    queue: deque[tuple[State, int]] = field(default_factory=deque)
    pending: Step[State] | None = None
    focus: tuple[State] | None = None

    def discover(self, state: State, depth: int, edge: Step[State] | None) -> None:
        if not canonical(state):
            raise ModelError("invalid initial state")
        if state in self.graph:
            if not same_state(state, self.representatives[state]):
                raise ModelError("ambiguous canonical state equality")
            return
        if depth > self.limits.depth:
            self.result.limit = "depth"
            return
        if len(self.graph) == self.limits.states:
            raise ModelLimitError("states")
        self.graph[state] = []
        self.representatives[state] = state
        self.parents[state] = edge
        self.result.states += 1
        self.focus = (state,)
        self.pending = None
        invariant(self.model, state)
        self.queue.append((state, depth))

    def expand(self, state: State, depth: int) -> None:
        edges = self.graph[state]
        self.focus = (state,)
        self.pending = None
        for action in self.model.actions:
            for param in action.parameters:
                check_time(self.deadline)
                if self.result.attempts == self.limits.transitions:
                    raise ModelLimitError("transitions")
                self.result.attempts += 1
                self.pending = Step(state, action.name, param, state, action.group)
                change = attempt(action, state, param)
                if not change.accepted:
                    self.pending = None
                    continue
                edge = Step(state, action.name, param, change.state, action.group)
                self.pending = edge
                if not predicate(
                    action.post(state, param, change.state), f"postcondition: {action.name}"
                ):
                    raise ModelError(f"postcondition: {action.name}")
                edges.append(edge)
                self.discover(change.state, depth + 1, edge)
                self.focus = (state,)
                self.pending = None
        if not edges:
            if not predicate(self.model.terminal(state), "terminal"):
                raise ModelError("deadlock")
            edges.append(Step(state, "terminal stutter", None, state))

    def failure_trace(self) -> list[Step[State]]:
        if self.focus is None:
            return []
        prefix = trace(self.parents, self.focus[0])
        if self.pending is not None:
            prefix.append(self.pending)
        return prefix


def components(  # noqa: PLR0912 - two iterative DFS passes
    graph: dict[State, list[Step[State]]], allowed: set[State], deadline: float
) -> Iterator[set[State]]:
    """Iterative Kosaraju traversal, with no recursion limit tied to graph size."""
    reverse: dict[State, list[State]] = {state: [] for state in graph if state in allowed}
    for state in reverse:
        check_time(deadline)
        for edge in graph[state]:
            if edge.after in allowed:
                reverse[edge.after].append(state)
    seen: set[State] = set()
    order: list[State] = []
    for root in reverse:
        if root in seen:
            continue
        seen.add(root)
        pending: list[tuple[State, Iterator[Step[State]]]] = [(root, iter(graph[root]))]
        while pending:
            check_time(deadline)
            state, edges = pending[-1]
            following = next(edges, None)
            if following is None:
                pending.pop()
                order.append(state)
            elif following.after in allowed and following.after not in seen:
                seen.add(following.after)
                pending.append((following.after, iter(graph[following.after])))
    seen.clear()
    for root in reversed(order):
        if root in seen:
            continue
        members = {root}
        todo = [root]
        seen.add(root)
        while todo:
            check_time(deadline)
            state = todo.pop()
            for previous in reverse[state]:
                if previous not in seen:
                    seen.add(previous)
                    members.add(previous)
                    todo.append(previous)
        yield members


def fair_members(
    graph: dict[State, list[Step[State]]],
    allowed: set[State],
    fairness: tuple[str, ...],
    deadline: float,
) -> dict[State, tuple[set[State], list[tuple[State, Step[State] | None]]]]:
    accepted = {}
    rank = {state: index for index, state in enumerate(graph)}
    for members in components(graph, allowed, deadline):
        # The reverse DFS gives an unordered set. Order witnesses by the original BFS discovery.
        ordered = sorted(members, key=rank.__getitem__)
        witnesses: list[tuple[State, Step[State] | None]] = []
        for state in ordered:
            edge = next((edge for edge in graph[state] if edge.after in members), None)
            if edge is not None:
                witnesses.append((state, edge))
                break
        if not witnesses:
            continue
        for group in fairness:
            check_time(deadline)
            for state in ordered:
                matching = [edge for edge in graph[state] if edge.group == group]
                inside = next((edge for edge in matching if edge.after in members), None)
                if not matching or inside is not None:
                    witnesses.append((state, inside))
                    break
            else:
                break
        else:
            for state in members:
                accepted[state] = (members, witnesses)
    return accepted


def route(
    graph: dict[State, list[Step[State]]],
    members: set[State],
    start: State,
    end: State,
    deadline: float,
) -> list[Step[State]]:
    queue = deque([start])
    parents: dict[State, Step[State] | None] = {start: None}
    while queue:
        check_time(deadline)
        state = queue.popleft()
        if state == end:
            return trace(parents, state)
        for edge in graph[state]:
            if edge.after in members and edge.after not in parents:
                parents[edge.after] = edge
                queue.append(edge.after)
    raise ModelError("invalid cycle witness")


def progress_prefix(
    search: Search[State], triggers: set[State], allowed: set[State], targets: set[State]
) -> tuple[State, list[Step[State]]] | None:
    # Heap order implements the two-phase BFS with zero-cost trigger edges.
    serial = count()
    queue: list[tuple[int, int, tuple[State, bool]]] = []
    distance: dict[tuple[State, bool], int] = {}
    parents: dict[tuple[State, bool], tuple[tuple[State, bool], Step[State] | None]] = {}

    def enqueue(node: tuple[State, bool], depth: int) -> bool:
        old = distance.get(node)
        if old is not None and depth >= old:
            return False
        distance[node] = depth
        heappush(queue, (depth, next(serial), node))
        return True

    for state in search.model.initial:
        enqueue((state, False), 0)
    while queue:
        check_time(search.deadline)
        depth, _, node = heappop(queue)
        if depth != distance[node]:
            continue
        state, active = node
        if active and state in targets:
            prefix = []
            while node in parents:
                node, step = parents[node]
                if step is not None:
                    prefix.append(step)
            return state, list(reversed(prefix))
        if not active and state in triggers and enqueue((state, True), depth):
            parents[(state, True)] = (node, None)
        for edge in search.graph[state]:
            successor = (edge.after, active)
            if (not active or edge.after in allowed) and enqueue(successor, depth + 1):
                parents[successor] = (node, edge)
    return None


def check_progress(search: Search[State], obligation: Progress[State]) -> None:
    graph, deadline = search.graph, search.deadline
    allowed, triggers = set(), set()
    for state in graph:
        check_time(deadline)
        search.focus = (state,)
        trigger = predicate(obligation.trigger(state), f"trigger: {obligation.name}")
        if not predicate(obligation.goal(state), f"goal: {obligation.name}"):
            allowed.add(state)
            if trigger:
                triggers.add(state)
    if not triggers:
        return
    fair = fair_members(graph, allowed, obligation.fairness, deadline)
    if not fair:
        return
    found = progress_prefix(search, triggers, allowed, set(fair))
    if found is None:
        return
    state, prefix = found
    members, witnesses = fair[state]
    cycle, cursor = [], state
    for target, edge in dict.fromkeys(witnesses):
        cycle.extend(route(graph, members, cursor, target, deadline))
        if edge is not None:
            cycle.append(edge)
        cursor = edge.after if edge is not None else target
    cycle.extend(route(graph, members, cursor, state, deadline))
    search.result.failure = f"progress: {obligation.name}"
    search.result.prefix = prefix
    search.result.cycle = cycle
    search.result.progress = "failed"


def explore(model: Model[State], limits: Limits = DEFAULT_LIMITS) -> Result[State]:
    search = Search(model, limits, monotonic() + limits.seconds)
    result = search.result
    try:
        if not model.initial:
            raise ModelError("missing initial state")
        for initial in model.initial:
            check_time(search.deadline)
            search.discover(initial, 0, None)
        while search.queue:
            check_time(search.deadline)
            state, depth = search.queue.popleft()
            search.expand(state, depth)
        if result.limit is not None:
            return result
        for obligation in model.progress:
            check_progress(search, obligation)
            if result.failure:
                break
        check_time(search.deadline)
        result.exhaustive = True
        if result.failure is None:
            result.progress = "passed"
    except ModelLimitError as exc:
        result.limit = str(exc)
    except ModelError as exc:
        result.failure = str(exc)
        result.prefix = search.failure_trace()
    except Exception as exc:  # noqa: BLE001 - model adapters may fail unexpectedly
        result.failure = f"adapter raised {type(exc).__name__}"
        result.prefix = search.failure_trace()
    return result
