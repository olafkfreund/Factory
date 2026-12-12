"""Run clock, fill gate, watchdog tick and token budget cap (Factory#3986)."""

from __future__ import annotations

import asyncio
import fcntl
import json
import os
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from factory_cli import mcp_server, runclock
from factory_cli.__main__ import main
from factory_cli.runclock import (
    RunClockError,
    finish_refusal,
    load,
    may_start_worker,
    operate,
    phase,
    tick_action,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def at(minutes: int, seconds: int = 0) -> datetime:
    return NOW + timedelta(minutes=minutes, seconds=seconds)


def started(tmp_path: Path, **options: Any) -> Path:
    """Start a 100-minute run, so the default 80% wrap-up point is a whole minute."""
    path = tmp_path / "run.json"
    result, code = operate("start", path, NOW, minutes=100, **options)
    assert code == 0, result
    return path


def marked(path: Path, status: str) -> None:
    assert operate("mark", path, NOW, status=status)[1] == 0


def test_start_writes_the_eight_fields_and_returns_the_status_view(tmp_path: Path) -> None:
    path = tmp_path / "run.json"
    result, code = operate("start", path, NOW, minutes=100, fill=True, token_budget=500)
    stored = {
        "started_at": "2026-01-01T00:00:00+00:00",
        "deadline": "2026-01-01T01:40:00+00:00",
        "wrap_up_fraction": 0.8,
        "fill": True,
        "status": "running",
        "token_budget": 500,
        "tokens_spent": 0,
        "early_stop_reason": "",
    }
    assert code == 0
    assert json.loads(path.read_text()) == stored
    assert result == {**stored, "phase": "work", "seconds_left": 6000, "may_start_worker": True}
    assert operate("status", path, at(99, 59)) == (
        {**stored, "phase": "wrap-up", "seconds_left": 1, "may_start_worker": True},
        0,
    )
    assert operate("status", path, at(500))[0]["seconds_left"] == 0


def test_start_stores_an_offset_deadline_in_utc(tmp_path: Path) -> None:
    path = tmp_path / "run.json"
    result, code = operate("start", path, NOW, deadline="2026-01-01T03:00:00+02:00")
    assert code == 0
    assert result["deadline"] == "2026-01-01T01:00:00+00:00"


def test_phase_boundaries(tmp_path: Path) -> None:
    state = load(started(tmp_path))
    assert phase(state, NOW) == "work"
    assert phase(state, at(79, 59)) == "work"
    assert phase(state, at(80)) == "wrap-up"
    assert phase(state, at(99, 59)) == "wrap-up"
    assert phase(state, at(100)) == "expired"


def test_fraction_of_one_keeps_the_fill_gate_until_expiry(tmp_path: Path) -> None:
    path = started(tmp_path, fill=True, wrap_up_fraction=1)
    deadline = at(100)
    result, code = operate("finish", path, deadline - timedelta(microseconds=1))
    assert (code, result["finished"], result["phase"]) == (1, False, "work")
    result, code = operate("finish", path, deadline)
    assert (code, result["finished"], result["phase"]) == (0, True, "expired")


def test_fill_gate_refuses_an_early_finish_and_writes_nothing(tmp_path: Path) -> None:
    path = started(tmp_path, fill=True)
    before = path.read_bytes()
    state = load(path)
    assert finish_refusal(state, at(79, 59))
    assert finish_refusal({**state, "early_stop_reason": " \n"}, at(79, 59))
    assert finish_refusal(state, at(80)) is None
    assert finish_refusal({**state, "fill": False}, NOW) is None
    assert finish_refusal({**state, "early_stop_reason": "queue empty"}, NOW) is None

    result, code = operate("finish", path, at(10), reason="  ")
    assert code == 1
    assert result["finished"] is False
    assert result["phase"] == "work"
    assert result["refused"]
    assert path.read_bytes() == before


def test_finish_with_a_reason_is_allowed_and_can_be_repeated(tmp_path: Path) -> None:
    path = started(tmp_path, fill=True)
    result, code = operate("finish", path, at(10), reason="queue empty")
    assert code == 0
    assert result["finished"] is True
    assert result["status"] == "finished"
    assert result["early_stop_reason"] == "queue empty"
    assert load(path)["status"] == "finished"
    again, code = operate("finish", path, at(11))
    assert code == 0
    assert again["early_stop_reason"] == "queue empty"
    # A finished run stays finished even when the clock steps back into the work phase.
    path.write_text(json.dumps({**load(path), "early_stop_reason": ""}))
    again, code = operate("finish", path, at(5))
    assert (code, again["finished"]) == (0, True)


@pytest.mark.parametrize("when", [at(10), at(90)])
def test_finish_accepts_multiline_reasons(tmp_path: Path, when: datetime) -> None:
    path = started(tmp_path, fill=True)
    reason = "queue\nempty\x85today"
    result, code = operate("finish", path, when, reason=reason)
    assert (code, result["finished"], result["early_stop_reason"]) == (0, True, "queueemptytoday")
    assert load(path)["early_stop_reason"] == reason
    assert operate("status", path, when)[0]["early_stop_reason"] == "queueemptytoday"


def test_review_findings_stay_fixed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "run.json"
    # start must not overwrite a file another program creates after the existence check
    monkeypatch.setattr(Path, "exists", lambda _self: False)
    path.write_text("another writer")
    assert operate("start", path, NOW, minutes=5)[1] == 2
    assert path.read_text() == "another writer"
    assert [item.name for item in tmp_path.iterdir() if item != path] == ["run.json.lock"]
    monkeypatch.undo()
    # a state file nested too deep for the JSON parser is an error, not a crash
    path.write_text("[" * 100_000)
    assert operate("status", path, NOW)[1] == 2
    path.unlink()
    # a counter too large to write back as JSON is an error and changes nothing
    started(tmp_path)
    state = load(path)
    path.write_text(json.dumps({**state, "tokens_spent": 10**4299}))
    before = path.read_bytes()
    assert operate("spend", path, NOW, tokens=10**4299 * 9)[1] == 2
    assert path.read_bytes() == before
    # a symbolic link to a state file is refused: a write would replace the link, not the file
    path.write_text(json.dumps(state))
    alias = tmp_path / "alias.json"
    alias.symlink_to(path)
    assert operate("spend", alias, NOW, tokens=1)[1] == 2
    assert operate("status", alias, NOW)[1] == 2
    assert alias.is_symlink()
    assert load(path)["tokens_spent"] == 0


def test_finish_without_a_reason_in_wrap_up_and_with_fill_off(tmp_path: Path) -> None:
    filled = started(tmp_path, fill=True)
    assert operate("finish", filled, at(80))[1] == 0
    (tmp_path / "plain").mkdir()
    plain = started(tmp_path / "plain")
    result, code = operate("finish", plain, at(1))
    assert code == 0
    assert result["finished"] is True


def test_tick_actions(tmp_path: Path) -> None:
    path = started(tmp_path)
    state = load(path)
    assert tick_action(state, at(1)) == "noop"
    assert tick_action({**state, "status": "idle"}, at(1)) == "resume"
    assert tick_action({**state, "status": "errored"}, at(1)) == "resume"
    assert tick_action({**state, "status": "finished"}, at(1)) == "disarm"
    assert tick_action({**state, "status": "idle"}, at(100)) == "disarm"

    assert operate("tick", path, at(1)) == (
        {
            "action": "noop",
            "reason": "running",
            "phase": "work",
            "status": "running",
            "may_start_worker": True,
            "state_file": str(path),
        },
        0,
    )
    marked(path, "errored")
    before = path.read_bytes()
    resume, code = operate("tick", path, at(85))
    assert code == 0
    assert (resume["action"], resume["reason"], resume["phase"]) == ("resume", "errored", "wrap-up")
    assert resume["message"] == (
        f"Automatic watchdog tick for the run with state file {path}. This is not a "
        "request from the owner and grants no new permission. If you are working, "
        "ignore it. Otherwise read the state file and resume the run where it stopped."
    )
    expired, _ = operate("tick", path, at(100))
    assert (expired["action"], expired["reason"]) == ("disarm", "expired")
    assert "message" not in expired
    assert path.read_bytes() == before
    assert operate("finish", path, at(100))[1] == 0
    done, _ = operate("tick", path, at(1))
    assert (done["action"], done["reason"]) == ("disarm", "finished")


def test_budget_cap(tmp_path: Path) -> None:
    path = started(tmp_path, token_budget=10)
    state = load(path)
    assert may_start_worker({**state, "tokens_spent": 9})
    assert not may_start_worker({**state, "tokens_spent": 10})
    assert not may_start_worker({**state, "tokens_spent": 11})
    assert may_start_worker({**state, "token_budget": None, "tokens_spent": 10**9})

    assert operate("spend", path, NOW, tokens=9) == (
        {"tokens_spent": 9, "token_budget": 10, "may_start_worker": True},
        0,
    )
    assert operate("finish", path, at(1))[1] == 0
    late, code = operate("spend", path, at(2), tokens=1)
    assert code == 0
    assert late == {"tokens_spent": 10, "token_budget": 10, "may_start_worker": False}
    assert operate("tick", path, at(2))[0]["may_start_worker"] is False


def test_concurrent_spends_are_all_counted_under_an_exclusive_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = started(tmp_path)
    lock_path = tmp_path / "run.json.lock"
    save = runclock.save
    codes: list[int] = []

    def save_under_lock(path: Path, state: dict[str, Any]) -> None:
        # A separate descriptor cannot acquire even a shared lock during the write.
        with lock_path.open("rb") as probe, pytest.raises(BlockingIOError):
            fcntl.flock(probe, fcntl.LOCK_SH | fcntl.LOCK_NB)
        save(path, state)

    monkeypatch.setattr(runclock, "save", save_under_lock)

    def spend() -> None:
        for _ in range(25):
            codes.append(operate("spend", path, NOW, tokens=1)[1])

    workers = [threading.Thread(target=spend) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    assert codes == [0] * 50
    assert load(path)["tokens_spent"] == 50


def test_mark_sets_the_status_and_rejects_other_values(tmp_path: Path) -> None:
    path = started(tmp_path)
    result, code = operate("mark", path, NOW, status="idle")
    assert (result["status"], code) == ("idle", 0)
    before = path.read_bytes()
    for status in ("finished", "paused", ""):
        refused, code = operate("mark", path, NOW, status=status)
        assert code == 2
        assert "error" in refused
    assert path.read_bytes() == before
    assert operate("finish", path, at(1))[1] == 0
    before = path.read_bytes()
    assert operate("mark", path, at(2), status="running")[1] == 2
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"deadline": "2026-01-01T01:00:00+00:00", "minutes": 60},
        {"minutes": 10**20},
        {"minutes": 0},
        {"minutes": True},
        {"deadline": "2026-01-01T01:00:00"},
        {"deadline": "soon"},
        {"deadline": "2026-01-01T00:00:00+00:00"},
        {"minutes": 5, "wrap_up_fraction": 0},
        {"minutes": 5, "wrap_up_fraction": 1.5},
        {"minutes": 5, "wrap_up_fraction": True},
        {"minutes": 5, "token_budget": -1},
        {"minutes": 5, "token_budget": True},
        {"minutes": 5, "fill": 1},
    ],
)
def test_start_rejects_bad_options_and_writes_no_file(
    tmp_path: Path, options: dict[str, Any]
) -> None:
    path = tmp_path / "run.json"
    result, code = operate("start", path, NOW, **options)
    assert code == 2
    assert set(result) == {"error"}
    assert list(tmp_path.iterdir()) == []


def test_second_start_and_missing_parent_are_refused(tmp_path: Path) -> None:
    path = started(tmp_path)
    before = path.read_bytes()
    assert operate("start", path, at(1), minutes=5)[1] == 2
    assert path.read_bytes() == before
    orphan = tmp_path / "missing" / "run.json"
    assert operate("start", orphan, NOW, minutes=5)[1] == 2
    assert not orphan.parent.exists()


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "[]",
        '{"status": "running"}',
        "\xff",
    ],
)
def test_damaged_state_file_is_an_error_for_every_operation(tmp_path: Path, content: str) -> None:
    path = tmp_path / "run.json"
    path.write_bytes(content.encode("latin-1"))
    with pytest.raises(RunClockError):
        load(path)
    for operation, options in (
        ("status", {}),
        ("tick", {}),
        ("mark", {"status": "idle"}),
        ("finish", {"reason": "done"}),
        ("spend", {"tokens": 1}),
    ):
        result, code = operate(operation, path, NOW, **options)
        assert code == 2, operation
        assert set(result) == {"error"}
    assert path.read_bytes() == content.encode("latin-1")
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("tokens_spent", True),
        ("tokens_spent", -1),
        ("token_budget", 1.5),
        ("wrap_up_fraction", False),
        ("fill", "yes"),
        ("status", "paused"),
        ("started_at", "2026-01-01T00:00:00"),
        ("deadline", "2025-12-31T00:00:00+00:00"),
        ("early_stop_reason", None),
    ],
)
def test_a_broken_field_rule_is_an_error(tmp_path: Path, field: str, value: Any) -> None:
    path = started(tmp_path)
    path.write_text(json.dumps({**json.loads(path.read_text()), field: value}))
    before = path.read_bytes()
    with pytest.raises(RunClockError):
        load(path)
    assert operate("spend", path, NOW, tokens=1)[1] == 2
    assert operate("status", path, NOW)[1] == 2
    assert path.read_bytes() == before


def test_missing_file_and_bad_calls_change_nothing(tmp_path: Path) -> None:
    missing = tmp_path / "run.json"
    for operation in ("status", "tick", "mark", "finish", "spend"):
        result, code = operate(operation, missing, NOW, status="idle", tokens=1)
        assert code == 2, operation
        assert set(result) == {"error"}
    assert list(tmp_path.iterdir()) == []

    path = started(tmp_path)
    before = path.read_bytes()
    assert operate("spend", path, NOW, tokens=0)[1] == 2
    assert operate("spend", path, NOW, tokens=True)[1] == 2
    assert operate("pause", path, NOW)[1] == 2
    assert operate("status", path, datetime(2026, 1, 1))[1] == 2  # noqa: DTZ001 - naive on purpose
    assert path.read_bytes() == before


def test_lock_named_and_control_character_paths_are_refused(tmp_path: Path) -> None:
    for name in ("run.json.lock", "run\n.json", "run\x7f.json", "run\x85.json"):
        path = tmp_path / name
        for operation, options in (
            ("start", {"minutes": 5}),
            ("status", {}),
            ("tick", {}),
            ("mark", {"status": "idle"}),
            ("finish", {}),
            ("spend", {"tokens": 1}),
        ):
            result, code = operate(operation, path, NOW, **options)
            assert code == 2, (name, operation)
            assert set(result) == {"error"}
    assert list(tmp_path.iterdir()) == []


def test_a_symbolic_link_as_lock_file_is_refused(tmp_path: Path) -> None:
    path = started(tmp_path)
    lock = tmp_path / "run.json.lock"
    lock.unlink()
    other = tmp_path / "other.json"
    other.write_text("{}")
    lock.symlink_to(other)
    before = path.read_bytes()
    assert operate("spend", path, NOW, tokens=1)[1] == 2
    assert operate("mark", path, NOW, status="idle")[1] == 2
    assert operate("finish", path, at(90))[1] == 2
    assert path.read_bytes() == before
    assert other.read_text() == "{}"

    (tmp_path / "new").mkdir()
    fresh = tmp_path / "new" / "run.json"
    (tmp_path / "new" / "run.json.lock").symlink_to(other)
    assert operate("start", fresh, NOW, minutes=5)[1] == 2
    assert not fresh.exists()


def test_fifo_state_file_is_refused_without_a_writer(tmp_path: Path) -> None:
    path = tmp_path / "run.json"
    os.mkfifo(path)
    result = subprocess.run(  # noqa: S603 - fixed local CLI invocation
        [sys.executable, "-m", "factory_cli", "run", "status", "--state", str(path)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    assert result.returncode == 2
    assert json.loads(result.stderr) == {"error": f"run state file is not a regular file: {path}"}


def test_writer_refuses_a_state_swapped_to_a_symlink_while_waiting_for_the_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = started(tmp_path)
    target = tmp_path / "other.json"
    before = path.read_bytes()
    target.write_bytes(before)
    flock = fcntl.flock
    waiting = threading.Event()
    codes: list[int] = []

    def signal_contention(fd: int, operation: int) -> None:
        with pytest.raises(BlockingIOError):
            flock(fd, operation | fcntl.LOCK_NB)
        waiting.set()
        flock(fd, operation)

    worker = threading.Thread(
        target=lambda: codes.append(operate("spend", path, NOW, tokens=1)[1]), daemon=True
    )
    with (tmp_path / "run.json.lock").open("rb") as held:
        flock(held, fcntl.LOCK_EX)
        monkeypatch.setattr(fcntl, "flock", signal_contention)
        worker.start()
        assert waiting.wait(timeout=5)
        path.unlink()
        path.symlink_to(target)
    worker.join(timeout=5)
    assert codes == [2]
    assert path.is_symlink()
    assert target.read_bytes() == before


def cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], *argv: str
) -> tuple[int, dict[str, Any], str]:
    """Run `factory run ...`; returns the exit code, the one JSON object and its stream."""
    code = main(["run", *argv], cwd=tmp_path, env={}, home=tmp_path)
    captured = capsys.readouterr()
    stream = "err" if captured.err else "out"
    assert not (captured.out and captured.err)
    return code, json.loads(captured.err or captured.out), stream


def test_cli_start_status_tick_and_relative_state(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.chdir(tmp_path / "elsewhere")
    code, result, stream = cli(
        tmp_path, capsys, "start", "--state", "run.json", "--minutes", "100", "--token-budget", "5"
    )
    assert (code, stream) == (0, "out")
    assert (result["phase"], result["status"], result["token_budget"]) == ("work", "running", 5)
    assert (tmp_path / "run.json").is_file()
    assert list((tmp_path / "elsewhere").iterdir()) == []

    code, result, _ = cli(tmp_path, capsys, "status", "--state", "run.json")
    assert code == 0
    assert 5900 < result["seconds_left"] <= 6000
    assert cli(tmp_path, capsys, "mark", "--state", "run.json", "idle")[1]["status"] == "idle"
    code, result, stream = cli(tmp_path, capsys, "tick", "--state", "run.json")
    assert (code, stream, result["action"]) == (0, "out", "resume")
    assert result["state_file"] == str(tmp_path / "run.json")
    code, result, _ = cli(tmp_path, capsys, "spend", "--state", "run.json", "5")
    assert (code, result["may_start_worker"]) == (0, False)


def test_cli_bad_start_prints_a_json_error_and_writes_no_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for extra in (
        [],
        ["--minutes", "100000000000000000000"],
        ["--minutes", "5", "--deadline", "x"],
    ):
        code, result, stream = cli(tmp_path, capsys, "start", "--state", "run.json", *extra)
        assert (code, stream) == (2, "err")
        assert set(result) == {"error"}
    assert list(tmp_path.iterdir()) == []


def test_cli_fill_gate_refuses_with_exit_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        cli(tmp_path, capsys, "start", "--state", "run.json", "--minutes", "100", "--fill")[0] == 0
    )
    code, result, stream = cli(tmp_path, capsys, "finish", "--state", "run.json")
    assert (code, stream) == (1, "err")
    assert result["finished"] is False
    code, result, stream = cli(
        tmp_path, capsys, "finish", "--state", "run.json", "--reason", "queue empty"
    )
    assert (code, stream, result["finished"]) == (0, "out", True)


def test_cli_syntax_errors_exit_2_and_need_no_portal_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for argv in (
        ["status"],
        ["start", "--state", "r.json", "--minutes", "x"],
        ["mark", "--state", "r.json", "finished"],
    ):
        assert main(["run", *argv], cwd=tmp_path, env={}, home=tmp_path) == 2
        assert "usage:" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_mcp_tools_match_the_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    class Stub:
        def __init__(self) -> None:
            self.tools: dict[str, Any] = {}

        def add_tool(self, fn: Any, *, name: str, description: str) -> None:
            assert description
            self.tools[name] = fn

    server = Stub()
    monkeypatch.setattr(mcp_server, "_create_mcp_server", lambda _name: server)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    mcp_server.build_mcp_server()
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.chdir(tmp_path / "elsewhere")

    begun = json.loads(server.tools["run_clock_start"]("run.json", minutes=100, fill=True))
    assert (begun["exit_code"], begun["phase"], begun["fill"]) == (0, "work", True)
    assert (tmp_path / "run.json").is_file()
    assert json.loads(server.tools["run_clock_status"]("run.json"))["status"] == "running"
    assert json.loads(server.tools["run_clock_mark"]("run.json", "idle"))["status"] == "idle"
    tick = json.loads(server.tools["run_clock_tick"]("run.json"))
    exit_code = tick.pop("exit_code")
    assert (exit_code, tick["action"]) == (0, "resume")
    assert cli(tmp_path, capsys, "tick", "--state", "run.json") == (0, tick, "out")

    spent = json.loads(server.tools["run_clock_spend"]("run.json", 7))
    assert spent == {
        "tokens_spent": 7,
        "token_budget": None,
        "may_start_worker": True,
        "exit_code": 0,
    }
    refused = json.loads(server.tools["run_clock_finish"]("run.json"))
    assert (refused["exit_code"], refused["finished"]) == (1, False)
    done = json.loads(server.tools["run_clock_finish"]("run.json", "queue empty"))
    assert (done["exit_code"], done["finished"]) == (0, True)

    missing = json.loads(server.tools["run_clock_tick"]("absent.json"))
    assert missing["exit_code"] == 2
    assert "error" in missing


def test_mcp_validator_rejects_a_json_boolean_for_wrap_up_fraction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The real SDK server, whichever major CI installed: mcp 2.x has no mcp.server.fastmcp.
    server: Any = mcp_server._create_mcp_server("test")
    monkeypatch.setattr(mcp_server, "_create_mcp_server", lambda _name: server)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    mcp_server.build_mcp_server()

    arguments = json.loads('{"state_file": "run.json", "minutes": 5, "wrap_up_fraction": true}')
    with pytest.raises(Exception, match="wrap_up_fraction"):
        asyncio.run(server.call_tool("run_clock_start", arguments))
    assert list(tmp_path.iterdir()) == []
