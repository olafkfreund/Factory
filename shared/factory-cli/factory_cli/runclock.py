"""Run clock, fill gate, watchdog tick and token budget cap for unattended runs.

Every operation reads one JSON run-state file, answers and exits: there is no
daemon and no scheduler here. See the README section "Run clock and watchdog".
"""

from __future__ import annotations

import fcntl
import json
import os
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

STATUSES = ("running", "idle", "errored", "finished")
MARKS = STATUSES[:3]
RESUME_MESSAGE = (
    "Automatic watchdog tick for the run with state file {path}. This is not a "
    "request from the owner and grants no new permission. If you are working, "
    "ignore it. Otherwise read the state file and resume the run where it stopped."
)


class RunClockError(ValueError):
    """Bad input, or a missing or invalid run-state file."""


def _when(value: Any, name: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise RunClockError(f"{name} is not an ISO 8601 time") from None
    if parsed.tzinfo is None:
        raise RunClockError(f"{name} has no UTC offset")
    return parsed


def _is_time(value: Any) -> bool:
    try:
        _when(value, "")
    except RunClockError:
        return False
    return isinstance(value, str)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


_RULES: dict[str, Callable[[Any], bool]] = {
    "started_at": _is_time,
    "deadline": _is_time,
    "wrap_up_fraction": lambda v: (_is_int(v) or isinstance(v, float)) and 0 < v <= 1,
    "fill": lambda v: isinstance(v, bool),
    "status": lambda v: isinstance(v, str) and v in STATUSES,
    "token_budget": lambda v: v is None or (_is_int(v) and v >= 0),
    "tokens_spent": lambda v: _is_int(v) and v >= 0,
    "early_stop_reason": lambda v: isinstance(v, str) and not _has_control(v),
}


def _has_control(text: str) -> bool:
    """True for a character the MCP serializer drops, which would break CLI/MCP parity."""
    # Same ranges as transport._CONTROL_RE (C0, DEL and C1).
    return any(ord(char) < ord(" ") or "\x7f" <= char <= "\x9f" for char in text)


def validate(state: Any) -> dict[str, Any]:
    """Return *state* when it is a complete, valid run state; nothing is defaulted."""
    if not isinstance(state, dict):
        raise RunClockError("run state is not a JSON object")
    for name, valid in _RULES.items():
        if name not in state:
            raise RunClockError(f"run state lacks {name}")
        if not valid(state[name]):
            raise RunClockError(f"run state has an invalid {name}")
    if _when(state["deadline"], "deadline") <= _when(state["started_at"], "started_at"):
        raise RunClockError("deadline must be later than started_at")
    return state


def load(path: Path) -> dict[str, Any]:
    try:
        state = json.loads(path.read_bytes())
    except FileNotFoundError:
        raise RunClockError(f"run state file not found: {path}") from None
    except ValueError:
        raise RunClockError(f"run state file is not valid JSON: {path}") from None
    return validate(state)


def save(path: Path, state: dict[str, Any], *, new: bool = False) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write((json.dumps(state, indent=2) + "\n").encode())
            out.close()
            if new:
                # link() fails when the path exists, so a file another program
                # created after the caller's check is never overwritten.
                try:
                    os.link(temp, path)
                except FileExistsError:
                    raise RunClockError(f"run state file already exists: {path}") from None
            else:
                temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


@contextmanager
def _locked(path: Path, *, new: bool = False) -> Iterator[None]:
    if not new:
        load(path)  # fail before leaving a lock file beside a missing or damaged state file
    # The lock is a separate file because replace() swaps the state file's inode;
    # O_NOFOLLOW so a symbolic link cannot point the lock at another run's file.
    lock = os.open(f"{path}.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield
    finally:
        os.close(lock)


def phase(state: dict[str, Any], now: datetime) -> str:
    started = _when(state["started_at"], "started_at")
    deadline = _when(state["deadline"], "deadline")
    if now >= deadline:
        return "expired"
    if now >= started + (deadline - started) * state["wrap_up_fraction"]:
        return "wrap-up"
    return "work"


def finish_refusal(state: dict[str, Any], now: datetime) -> str | None:
    if state["fill"] and phase(state, now) == "work" and not state["early_stop_reason"].strip():
        return (
            "fill is on and the run is still in its work phase: "
            "keep working, or finish with a reason for stopping early"
        )
    return None


def tick_action(state: dict[str, Any], now: datetime) -> str:
    if state["status"] == "finished" or phase(state, now) == "expired":
        return "disarm"
    return "resume" if state["status"] in ("idle", "errored") else "noop"


def may_start_worker(state: dict[str, Any]) -> bool:
    budget = state["token_budget"]
    return budget is None or state["tokens_spent"] < budget


def _view(state: dict[str, Any], now: datetime) -> dict[str, Any]:
    left = (_when(state["deadline"], "deadline") - now).total_seconds()
    return {
        **{name: state[name] for name in _RULES},
        "phase": phase(state, now),
        "seconds_left": max(0, int(left)),
        "may_start_worker": may_start_worker(state),
    }


def _start(path: Path, now: datetime, options: dict[str, Any]) -> tuple[dict[str, Any], int]:
    deadline, minutes = options["deadline"], options["minutes"]
    if (deadline is None) == (minutes is None):
        raise RunClockError("give exactly one of deadline and minutes")
    if minutes is None:
        end = _when(deadline, "deadline")
    elif _is_int(minutes) and minutes >= 1:
        end = now + timedelta(minutes=minutes)
    else:
        raise RunClockError("minutes must be a whole number of 1 or more")
    if end <= now:
        raise RunClockError("deadline must be later than now")
    state = validate(
        {
            "started_at": now.astimezone(UTC).isoformat(),
            "deadline": end.astimezone(UTC).isoformat(),
            "wrap_up_fraction": options["wrap_up_fraction"],
            "fill": options["fill"],
            "status": "running",
            "token_budget": options["token_budget"],
            "tokens_spent": 0,
            "early_stop_reason": "",
        }
    )
    if not path.parent.is_dir():
        raise RunClockError(f"directory not found: {path.parent}")
    with _locked(path, new=True):
        if path.is_symlink() or path.exists():
            raise RunClockError(f"run state file already exists: {path}")
        save(path, state, new=True)
    return _view(state, now), 0


def _status(path: Path, now: datetime, _options: dict[str, Any]) -> tuple[dict[str, Any], int]:
    return _view(load(path), now), 0


def _mark(path: Path, now: datetime, options: dict[str, Any]) -> tuple[dict[str, Any], int]:
    if options["status"] not in MARKS:
        raise RunClockError(f"status must be one of: {', '.join(MARKS)}")
    with _locked(path):
        state = load(path)
        if state["status"] == "finished":
            raise RunClockError("the run is finished")
        state["status"] = options["status"]
        save(path, state)
    return _view(state, now), 0


def _tick(path: Path, now: datetime, _options: dict[str, Any]) -> tuple[dict[str, Any], int]:
    state = load(path)
    action = tick_action(state, now)
    reason = state["status"]
    if action == "disarm" and reason != "finished":
        reason = "expired"
    result = {
        "action": action,
        "reason": reason,
        "phase": phase(state, now),
        "status": state["status"],
        "may_start_worker": may_start_worker(state),
        "state_file": str(path),
    }
    if action == "resume":
        result["message"] = RESUME_MESSAGE.format(path=path)
    return result, 0


def _finish(path: Path, now: datetime, options: dict[str, Any]) -> tuple[dict[str, Any], int]:
    reason = options["reason"]
    if not isinstance(reason, str):
        raise RunClockError("reason must be text")
    if _has_control(reason):
        raise RunClockError("reason must not contain control characters")
    with _locked(path):
        state = load(path)
        if state["status"] == "finished":
            return {**_view(state, now), "finished": True}, 0
        if reason.strip():
            state["early_stop_reason"] = reason
        refusal = finish_refusal(state, now)
        if refusal:
            return {"finished": False, "refused": refusal, "phase": "work"}, 1
        state["status"] = "finished"
        save(path, state)
    return {**_view(state, now), "finished": True}, 0


def _spend(path: Path, _now: datetime, options: dict[str, Any]) -> tuple[dict[str, Any], int]:
    tokens = options["tokens"]
    if not _is_int(tokens) or tokens < 1:
        raise RunClockError("tokens must be a whole number of 1 or more")
    with _locked(path):
        state = load(path)
        state["tokens_spent"] += tokens
        save(path, state)
    result = {name: state[name] for name in ("tokens_spent", "token_budget")}
    return {**result, "may_start_worker": may_start_worker(state)}, 0


_OPERATIONS = {
    "start": _start,
    "status": _status,
    "mark": _mark,
    "tick": _tick,
    "finish": _finish,
    "spend": _spend,
}


def operate(  # noqa: PLR0913 - mirrors the run commands
    operation: str,
    state_file: Path,
    now: datetime,
    *,
    deadline: str | None = None,
    minutes: int | None = None,
    fill: bool = False,
    token_budget: int | None = None,
    wrap_up_fraction: float = 0.8,
    status: str = "",
    reason: str = "",
    tokens: int = 0,
) -> tuple[dict[str, Any], int]:
    """Run one run-clock operation for the CLI or MCP; returns (JSON object, exit code)."""
    options = {
        "deadline": deadline,
        "minutes": minutes,
        "fill": fill,
        "token_budget": token_budget,
        "wrap_up_fraction": wrap_up_fraction,
        "status": status,
        "reason": reason,
        "tokens": tokens,
    }
    try:
        path = Path(state_file).absolute()
        if path.name.endswith(".lock"):
            raise RunClockError("a run state file name must not end in .lock")
        if _has_control(str(path)):
            raise RunClockError("a run state path must not contain control characters")
        if operation != "start" and path.is_symlink():
            # load() would follow the link but save() would replace the link itself.
            raise RunClockError(f"a run state file must not be a symbolic link: {path}")
        if now.tzinfo is None:
            raise RunClockError("now has no UTC offset")
        if operation not in _OPERATIONS:
            raise RunClockError(f"unknown run operation: {operation}")
        return _OPERATIONS[operation](path, now, options)
    # ValueError covers RunClockError and a number too large to write as JSON.
    except (ValueError, OSError, OverflowError, RecursionError) as exc:
        return {"error": str(exc)}, 2
