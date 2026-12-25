"""A portal that accepts the request but starts nothing is not reported as ok (#3865).

The reply bodies are the shapes of AIFactory `approve-plan`/`recover`, TFactory
`recover` and the CFactory card tools, served by a local mock.
"""

from __future__ import annotations

import http.server
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from factory_cli.__main__ import main
from factory_cli.config import RuntimeContext
from factory_cli.mcp_server import handle_factory_action, handle_factory_card
from factory_cli.submit import EXIT_OK, EXIT_REJECTED, EXIT_UNKNOWN
from test_factory_cli import CANARY_KEY, _fake_http_server, _read_req_json, _send_json

_CODES = {"ok": EXIT_OK, "unknown": EXIT_UNKNOWN, "rejected": EXIT_REJECTED}
Run = Callable[[Any, list[str], Callable[[RuntimeContext], str]], tuple[int, str]]


@pytest.fixture(params=["cli", "mcp"])
def run(request: pytest.FixtureRequest, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Run:
    """One case, through the command line and through the MCP tool."""

    def _run(body: Any, argv: list[str], tool: Callable[[RuntimeContext], str]) -> tuple[int, str]:
        def _handler(req: http.server.BaseHTTPRequestHandler) -> None:
            _read_req_json(req)
            if req.path == "/mcp":
                content = {"content": [{"text": json.dumps(body)}]}
                _send_json(req, 200, {"jsonrpc": "2.0", "id": 1, "result": content})
            else:
                _send_json(req, 200, body)

        with _fake_http_server(_handler) as url:
            portals = ("AIFACTORY", "TFACTORY", "CFACTORY")
            env = {f"{p}_API_URL": url for p in portals}
            env.update({f"{p}_MCP_KEY": CANARY_KEY for p in portals})
            env["CFACTORY_API_KEY"] = CANARY_KEY
            if request.param == "cli":
                code = main(argv, env=env, home=tmp_path)
                out = capsys.readouterr()
                return code, out.out + out.err
            payload = json.loads(tool(RuntimeContext(env=env, home=tmp_path)))
            return _CODES[payload["outcome"]], json.dumps(payload)

    return _run


def _act(run: Run, body: Any, action: str, target: str) -> tuple[int, str]:
    return run(body, [action, target], lambda ctx: handle_factory_action(action, target, ctx=ctx))


def _approve(**over: Any) -> dict[str, Any]:
    return {"success": True, "message": "Plan approved", "autoRestarted": False, **over}


def _recover(restarted: bool, status: str, **over: Any) -> dict[str, Any]:
    data = {"autoRestarted": restarted, "newStatus": status, **over}
    return {"success": True, "data": data}


@pytest.mark.parametrize(
    ("action", "target", "body", "expected"),
    [
        ("approve", "af:p1:t1", _approve(), EXIT_UNKNOWN),
        ("approve", "af:p1:t1", _approve(autoRestarted=True), EXIT_OK),
        ("approve", "af:p1:t1", _approve(delegated=True), EXIT_OK),
        ("approve", "af:p1:t1", _approve(status="queued"), EXIT_OK),
        ("retry", "tf:p1/s1", _recover(False, "pending"), EXIT_UNKNOWN),
        ("retry", "tf:p1/s1", _recover(True, "in_progress"), EXIT_OK),
        ("retry", "af:p1:t1", _recover(False, "queued"), EXIT_OK),
        ("approve", "af:p1:t1", _approve(delegated=True, copilotAssigned=False), EXIT_UNKNOWN),
        (
            "retry",
            "af:p1:t1",
            _recover(True, "human_review", reviewReason="errors"),
            EXIT_UNKNOWN,
        ),
    ],
)
def test_task_actions_report_what_started(
    run: Run, action: str, target: str, body: dict[str, Any], expected: int
) -> None:
    assert _act(run, body, action, target)[0] == expected


@pytest.mark.parametrize(
    ("action", "body", "reason"),
    [
        ("approve", _approve(message="Plan approved. No runtime"), "No runtime"),
        ("retry", _recover(False, "backlog", autoRestartError="No runtime"), "No runtime"),
        ("retry", _recover(True, "human_review", reviewReason="errors"), "errors"),
    ],
)
def test_task_action_names_the_portal_reason(
    run: Run, action: str, body: dict[str, Any], reason: str
) -> None:
    code, text = _act(run, body, action, "af:p1:t1")
    assert code == EXIT_UNKNOWN
    assert reason in text
    assert ("Do not approve again" in text) == (action == "approve")


_SUPERSEDED = "superseded: the stage changed while it was being dispatched"


def _stage(status_code: int, reason: str = "") -> dict[str, Any]:
    reason = reason or f"dispatch failed: HTTP {status_code}"
    stage = {"dispatched": False, "ok": False, "status_code": status_code, "reason": reason}
    return {"stage": stage, "card": {"status": "blocked"}, "dispatch_receipt": None}


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (_stage(409), EXIT_REJECTED),
        (_stage(503), EXIT_UNKNOWN),
        (_stage(0), EXIT_UNKNOWN),
        (
            _stage(0, "dispatch failed: HTTP 0 (TFactory did not re-run the earlier task)"),
            EXIT_UNKNOWN,
        ),
        (_stage(0, _SUPERSEDED), EXIT_UNKNOWN),
        (_stage(0, "superseded: the stage is being stopped"), EXIT_REJECTED),
        ({"stage": {"dispatched": True}, "card": {"status": "in_progress"}}, EXIT_OK),
        ({"stage": {"dispatched": False, "ok": True}, "card": {"status": "done"}}, EXIT_OK),
    ],
)
def test_card_run_reports_a_failed_dispatch(run: Run, body: dict[str, Any], expected: int) -> None:
    code, text = run(
        body,
        ["card", "run", "FCT-1"],
        lambda ctx: handle_factory_card("run", card_key="FCT-1", ctx=ctx),
    )
    assert code == expected
    if expected != EXIT_OK:
        assert body["stage"]["reason"] in text


@pytest.mark.parametrize("action", ["create", "move"])
@pytest.mark.parametrize(
    ("wanted", "got", "expected"),
    [
        ("ready", "blocked", EXIT_UNKNOWN),
        ("ready", "ready", EXIT_OK),
        ("blocked", "blocked", EXIT_OK),
    ],
)
def test_card_sent_to_ready_but_blocked_is_not_ok(
    run: Run, action: str, wanted: str, got: str, expected: int
) -> None:
    argv = (
        ["card", "create", "Example", "--status", wanted]
        if action == "create"
        else ["card", "move", "FCT-1", wanted]
    )
    code, text = run(
        {"card_key": "FCT-1", "status": got},
        argv,
        lambda ctx: handle_factory_card(
            action, card_key="FCT-1", title="Example", status=wanted, ctx=ctx
        ),
    )
    assert code == expected
    assert "FCT-1" in text
