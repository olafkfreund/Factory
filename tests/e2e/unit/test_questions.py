"""Question journey checks use the planned API and MCP payload shapes."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from scripts.e2e import run
from scripts.e2e.cost import Budget
from scripts.e2e.evidence import STAGE_FIELDS, safe_fields
from scripts.e2e.github import GitHub
from scripts.e2e.journey import Journey, validate
from scripts.e2e.run import main, selected, wip_squashed
from scripts.e2e.services import Services
from scripts.e2e.stages import LiveOperations, Operations, build
from scripts.e2e.surfaces import mcp

CONTRACT = json.loads((Path(__file__).parent / "fixtures/questions_api.json").read_text())


@pytest.fixture(autouse=True)
def no_stage_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("scripts.e2e.stages.time.sleep", lambda _seconds: None)


def test_question_route_uses_task_scoped_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    client = Services({})
    calls: list[tuple[object, ...]] = []

    def request(*args: object) -> object:
        calls.append(args)
        if args[1] == "GET":
            return CONTRACT["list"]["response"]["body"]
        return {"dry_run": False, "results": [], "counts": {}}

    monkeypatch.setattr(client, "_request", request)
    assert client.questions("042-export-csv")[0]["id"] == "q-3f9a1c7e20b4"
    assert client.merger_tick()["dry_run"] is False
    assert calls == [
        ("aifactory", "GET", "/api/tasks/042-export-csv/questions"),
        ("aifactory", "POST", "/api/maintenance/merger/run?dry_run=false"),
    ]


@pytest.mark.parametrize(
    "response",
    [
        [],
        {},
        {"items": []},
        {"questions": None},
        {"questions": [], "extra": 1},
        pytest.param({"questions": [], "review_reason": None}, id="missing-task-id"),
        pytest.param(
            {"questions": [], "review_reason": None, "task_id": "other-task"}, id="wrong-task-id"
        ),
    ],
)
def test_question_route_rejects_other_shapes(
    monkeypatch: pytest.MonkeyPatch, response: object
) -> None:
    client = Services({})
    monkeypatch.setattr(client, "_request", lambda *_args: response)
    with pytest.raises(RuntimeError, match="unknown shape"):
        client.questions("042-export-csv")


def test_question_variant_creates_quick_coder_task(monkeypatch: pytest.MonkeyPatch) -> None:
    client = Services({})
    calls: list[tuple[object, ...]] = []

    def request(*args: object) -> dict[str, str]:
        calls.append(args)
        return {"id": "a1:spec"}

    monkeypatch.setattr(client, "_request", request)
    assert (
        client.create_question_task("a1", "Question", "Contradictory criteria")["id"] == "a1:spec"
    )
    assert client.start_task("a1:spec")["id"] == "a1:spec"
    assert calls == [
        (
            "aifactory",
            "POST",
            "/api/projects/a1/tasks",
            {
                "title": "Question",
                "description": "Contradictory criteria",
                "metadata": {"mode": "quick", "requireReviewBeforeCoding": False},
            },
        ),
        (
            "aifactory",
            "POST",
            "/api/tasks/a1%3Aspec/start",
            {"mode": "quick", "auto_handover_tfactory": True},
        ),
    ]


def test_wip_lookup_uses_task_branch(monkeypatch: pytest.MonkeyPatch) -> None:
    github = GitHub()
    paths: list[str] = []

    def request(_method: str, path: str) -> dict[str, Any]:
        paths.append(path)
        return {"commit": {"message": "wip: paused for question q1"}}

    monkeypatch.setattr(github, "request", request)
    assert github.branch_commit("olafkfreund/e2e", "aifactory/spec")["commit"]["message"]
    assert paths == ["/repos/olafkfreund/e2e/commits/aifactory%2Fspec"]


def test_default_branch_commit_scan_is_owner_guarded(monkeypatch: pytest.MonkeyPatch) -> None:
    github = GitHub()
    paths: list[str] = []

    def request(_method: str, path: str) -> list[Any]:
        paths.append(path)
        return []

    monkeypatch.setattr(github, "request", request)
    assert github.default_branch_commits("olafkfreund/e2e") == []
    assert paths == ["/repos/olafkfreund/e2e/commits?sha=main&per_page=100&page=1"]
    with pytest.raises(ValueError, match="unsafe owner"):
        github.default_branch_commits("someone/e2e")


def test_mcp_answer_uses_aifactory_tool_without_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = tmp_path / "key"
    key.write_text("unused-test-key")
    seen: list[dict[str, Any]] = []
    result = CONTRACT["mcp"]["answer_question"]["result"]

    def fake_run(_argv: list[str], **kwargs: Any) -> Any:
        seen.append(json.loads(kwargs["input"]))
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps({"error": False, "content": [json.dumps(result)]}),
        )

    monkeypatch.setattr(mcp, "resolve_uv", lambda: "/bin/uv")
    assert (
        mcp.answer_question(
            CONTRACT["mcp"]["answer_question"]["arguments"]["task_id"],
            CONTRACT["mcp"]["answer_question"]["arguments"]["qid"],
            CONTRACT["mcp"]["answer_question"]["arguments"]["answer"],
            cwd=tmp_path,
            key_files={"aifactory": key},
            run=fake_run,
        )
        == result
    )
    assert seen[0]["arguments"] == CONTRACT["mcp"]["answer_question"]["arguments"]
    assert seen[0]["url"].endswith("/api/mcp-remote/sse")
    assert "unused-test-key" not in json.dumps(seen)


def test_mcp_approval_refusal_uses_contract_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = tmp_path / "key"
    key.write_text("unused-test-key")
    refusal = CONTRACT["mcp"]["answer_question"]["refusal_approval"]
    monkeypatch.setattr(mcp, "resolve_uv", lambda: "/bin/uv")

    def fake_run(_argv: list[str], **_kwargs: Any) -> Any:
        return SimpleNamespace(
            returncode=0, stdout=json.dumps({"error": False, "content": [json.dumps(refusal)]})
        )

    with pytest.raises(RuntimeError, match="rejected"):
        mcp.answer_question(
            "042-export-csv",
            "q-c4d81f3360ae",
            "yes",
            cwd=tmp_path,
            key_files={"aifactory": key},
            run=fake_run,
        )


class _Guard:
    class _Registry:
        def append(self, *_args: object, **_kwargs: object) -> None:
            pass

    registry = _Registry()

    def create_repo(self, _name: str, create: Any, _topics: Any) -> dict[str, str]:
        return cast(dict[str, str], create())

    def create_resource(self, _kind: str, _service: str, _repo: str, create: Any) -> Any:
        return create()

    def mutate(self, _service: str, _kind: str, _identity: str, action: Any) -> Any:
        return action()


class _Operations:
    def __init__(
        self, project: str, needs_approval: bool | None = False, wrong_log: bool = False
    ) -> None:
        self.project = project
        self.needs_approval = needs_approval
        self.wrong_log = wrong_log
        self.answered = False
        self.answered_qid = ""
        self.answer = ""
        self.ticks = 0

    def create_repo(self, name: str) -> dict[str, str]:
        return {"node_id": "R1", "full_name": f"olafkfreund/{name}"}

    def onboard(self, service: str, *_args: object) -> dict[str, str]:
        return {"id": f"{service}-1"}

    def create_issue(self, *_args: object) -> dict[str, int]:
        return {"number": 1}

    def create_card(self, *_args: object) -> dict[str, str]:
        return {"key": "card"}

    def register_cf_repository(self, *_args: object) -> dict[str, int]:
        return {"id": 1}

    def submit(self, *_args: object) -> dict[str, str]:
        return {"session_id": "s1", "task_id": "aifactory-1:spec", "correlation_key": "c1"}

    def create_question_task(self, *_args: object) -> dict[str, str]:
        return {"id": "aifactory-1:spec"}

    def start_task(self, _task_id: str) -> dict[str, bool]:
        return {"started": True}

    def read_resource(self, *_args: object) -> dict[str, str]:
        return {"id": "ok"}

    def task(self, _identity: str) -> dict[str, str]:
        return {"status": "completed" if self.answered else "needs_input"}

    def questions(self, _task_id: str) -> list[dict[str, Any]]:
        question = CONTRACT["list"]["response"]["body"]["questions"][
            1 if self.project == "P1" else 0
        ].copy()
        question["task_id"] = "aifactory-1:spec"
        question["status"] = "open"
        if self.project == "P5":
            question["question"] = (
                "The additive total is 11.75, but the criterion says 11.76. Which wins?"
            )
        if self.needs_approval is None:
            question.pop("needs_approval")
        else:
            question["needs_approval"] = self.needs_approval
        return [question]

    def answer_question(self, _task_id: str, qid: str, answer: str) -> dict[str, Any]:
        assert answer.startswith("e2e-answer-") and len(answer) == 23
        self.answer = answer
        self.answered = True
        self.answered_qid = qid
        result: dict[str, Any] = CONTRACT["mcp"]["answer_question"]["result"].copy()
        result["question"] = {**result["question"], "id": qid, "answer": answer}
        return result

    def task_logs(self, _task_id: str) -> dict[str, str]:
        return {
            "inbox_drain": "Question answered: "
            + ("e2e-answer-badbadbadbad" if self.wrong_log else self.answer)
        }

    def merger_tick(self) -> dict[str, Any]:
        self.ticks += 1
        return {"dry_run": False, "results": [], "counts": {}}

    def pull_requests(self, _full_name: str) -> list[dict[str, Any]]:
        return []

    def tf_task_ids(self, _project_id: str) -> set[str]:
        return set()

    def branch_commit(self, _full_name: str, _branch: str) -> dict[str, Any]:
        return {"commit": {"message": f"wip: paused for question {self.questions('')[0]['id']}"}}

    def __getattr__(self, _name: str) -> Any:
        return lambda *_args: None


_QUESTIONS = _Operations.questions


def _stage3(
    project: str, needs_approval: bool | None = False, wrong_log: bool = False
) -> tuple[dict[str, Any], _Operations]:
    operations = _Operations(project, needs_approval, wrong_log)
    stages = build(
        Journey(project, "cli", "Claude", 1, ask_human=True),
        cast(Any, _Guard()),
        cast(Operations, operations),
        "fixture",
    )
    for stage in ("S1", "S2"):
        stages[stage](1e12, lambda *_args: None)
    return stages["S3"](1e12, lambda *_args: None), operations


@pytest.mark.parametrize("contradiction_survives", [True, False])
def test_p5_pause_survives_write_merger_tick(
    monkeypatch: pytest.MonkeyPatch, contradiction_survives: bool
) -> None:
    contradiction_id = CONTRACT["list"]["response"]["body"]["questions"][0]["id"]
    unrelated_id = CONTRACT["list"]["response"]["body"]["questions"][1]["id"]

    def questions(self: _Operations, task_id: str) -> list[dict[str, Any]]:
        (contradiction,) = _QUESTIONS(self, task_id)
        unrelated = {
            **contradiction,
            "id": unrelated_id,
            "question": "What should the file be called?",
        }
        if self.ticks and not contradiction_survives:
            return [unrelated]
        return [unrelated, contradiction]

    def branch_commit(_self: _Operations, _full_name: str, _branch: str) -> dict[str, Any]:
        qid = contradiction_id if contradiction_survives else unrelated_id
        return {"commit": {"message": f"wip: paused for question {qid}"}}

    monkeypatch.setattr(_Operations, "questions", questions)
    monkeypatch.setattr(_Operations, "branch_commit", branch_commit)
    if not contradiction_survives:
        with pytest.raises(AssertionError, match="merger tick changed the paused question"):
            _stage3("P5")
        return
    result, operations = _stage3("P5")
    assert result["status"] == "needs_input"
    assert result["expected_stop"] is True
    assert result["question_id"] == contradiction_id
    assert operations.ticks == 1


def test_p1_answers_and_proves_exact_inbox_delivery(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        _Operations,
        "questions",
        lambda self, task_id: (
            CONTRACT["list_empty"]["response"]["body"]["questions"]
            if self.answered
            else _QUESTIONS(self, task_id)
        ),
    )
    result, operations = _stage3("P1")
    assert result["status"] == "completed"
    assert result["answer"] == operations.answer
    assert operations.answered
    assert result["question_id"] == operations.answered_qid
    assert operations.answer in str(operations.task_logs(""))


def test_p1_rejects_log_with_different_answer() -> None:
    with pytest.raises(AssertionError, match="exact answer absent"):
        _stage3("P1", wrong_log=True)


def test_harness_never_answers_approval_question() -> None:
    with pytest.raises(AssertionError, match="human portal"):
        _stage3("P1", needs_approval=True)
    with pytest.raises(AssertionError, match="human portal"):
        _stage3("P1", needs_approval=None)


def test_live_answer_guard_reads_question(monkeypatch: pytest.MonkeyPatch) -> None:
    operations = LiveOperations.__new__(LiveOperations)
    approval = CONTRACT["list"]["response"]["body"]["questions"][3].copy()
    monkeypatch.setattr(operations, "questions", lambda _task_id: [approval])
    with pytest.raises(AssertionError, match="human portal"):
        operations.answer_question(approval["task_id"], approval["id"], "yes")
    approval.pop("needs_approval")
    with pytest.raises(AssertionError, match="human portal"):
        operations.answer_question(approval["task_id"], approval["id"], "yes")


def test_answer_resume_wait_respects_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("scripts.e2e.stages.time.monotonic", lambda: 1e12)
    monkeypatch.setattr(_Operations, "task", lambda _self, _task_id: {"status": "needs_input"})
    with pytest.raises(TimeoutError, match="resume deadline"):
        _stage3("P1")


def _live_task(execution: dict[str, Any]) -> dict[str, Any]:
    operations = LiveOperations.__new__(LiveOperations)
    operations.journey = Journey("P5", "cli", "Claude", 1, ask_human=True)
    operations.services = cast(
        Any,
        SimpleNamespace(
            read_resource=lambda *_args: {"status": "human_review", "reviewReason": "needs_input"},
            task_status=lambda _identity: execution,
        ),
    )
    return operations.task("a1:spec")


def test_live_task_reports_confirmed_pause_as_needs_input() -> None:
    assert _live_task({"is_running": False, "queued": False})["status"] == "needs_input"


def test_live_task_without_execution_status_is_not_a_pause() -> None:
    # A missing status must neither authorise the merger sweep nor count as completed.
    assert _live_task({})["status"] == "human_review"


def _extra_questions(self: _Operations, count: int) -> list[dict[str, Any]]:
    first = _QUESTIONS(self, "")
    return first + [{**first[0], "id": f"q-extra-{n}"} for n in range(count)]


def test_p5_rejects_run_budget_overrun_after_sweep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        _Operations, "questions", lambda self, _task_id: _extra_questions(self, 3 * self.ticks)
    )
    with pytest.raises(AssertionError, match="run budget"):
        _stage3("P5")


def test_p1_rejects_second_question_at_completion(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        _Operations, "questions", lambda self, _task_id: _extra_questions(self, self.answered)
    )
    with pytest.raises(AssertionError, match="more than its one question"):
        _stage3("P1")


def test_p1_rejects_expired_second_question_at_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    open_question, expired, *_ = CONTRACT["list"]["response"]["body"]["questions"]
    empty = CONTRACT["list_empty"]["response"]["body"]["questions"]

    def questions(self: _Operations, task_id: str) -> list[dict[str, Any]]:
        if self.answered:
            return cast(list[dict[str, Any]], empty)
        return [
            {**open_question, "task_id": task_id, "choices": None},
            {**expired, "task_id": task_id},
        ]

    monkeypatch.setattr(_Operations, "questions", questions)
    with pytest.raises(AssertionError, match="more than its one question"):
        _stage3("P1")


def test_p1_rejects_mcp_acknowledgement_for_another_question(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answer_question = _Operations.answer_question
    wrong_id = CONTRACT["mcp"]["answer_question"]["result"]["question"]["id"]

    def mismatched_answer(self: _Operations, task_id: str, qid: str, answer: str) -> dict[str, Any]:
        assert qid != wrong_id
        result = answer_question(self, task_id, qid, answer)
        result["question"]["id"] = wrong_id
        return result

    monkeypatch.setattr(_Operations, "answer_question", mismatched_answer)
    with pytest.raises(AssertionError, match="MCP answer response did not confirm exact answer"):
        _stage3("P1")


def test_live_tf_task_ids_use_project_scoped_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    operations = LiveOperations.__new__(LiveOperations)
    operations.services = Services({})
    rows = [{"project_id": "t1", "spec_id": "spec-1"}]
    monkeypatch.setattr(operations.services, "_request", lambda *_args: {"tasks": rows})
    assert operations.tf_task_ids("t1") == {"spec-1"}
    with pytest.raises(RuntimeError, match="scoped task listing"):
        operations.tf_task_ids("t2")


_S1 = {
    "registered": True,
    "branch_protection": True,
    "projects": {"aifactory": 1, "pfactory": 1, "tfactory": 1},
    "cards": 1,
}
_S2 = {"task_id": "a1:spec", "question_task": True}
# An ordinary finished build: valid S3 evidence, but not a stop for a question.
_BUILT = {
    "task_id": "a1:spec",
    "terminal": True,
    "green": True,
    "code_diff": True,
    "plan_files_only": True,
    "review_recorded": True,
    "reviewer_model": "a",
    "coder_model": "b",
    "runtime_models": True,
}


def _run_journey(project: str, observed: dict[str, dict[str, Any]]) -> dict[str, Any]:
    def stop(_task: str) -> dict[str, Any]:
        raise AssertionError("a finished ask-human journey must not stop its task")

    # Only the listed stages exist: reaching a later one raises KeyError.
    stages = {name: (lambda _deadline, _poll, row=row: row) for name, row in observed.items()}
    return Journey(project, "cli", "Claude", 1, ask_human=True).run(
        cast(Any, stages),
        Budget(cast(Any, None)),
        "lane",
        readback=lambda _stage, result: result,
        remote=(stop, stop),
    )


def test_p5_question_journey_ends_as_expected_stop_after_s3() -> None:
    paused = {"task_id": "a1:spec", "status": "needs_input", "question_id": "q1"}
    result = _run_journey("P5", {"S1": _S1, "S2": _S2, "S3": {**paused, "expected_stop": True}})
    assert result["expected_stop"] is True and result["ask_human"] is True
    assert list(result["stage_results"]) == ["S1", "S2", "S3"]
    with pytest.raises(AssertionError, match="did not stop for a question"):
        _run_journey("P5", {"S1": _S1, "S2": _S2, "S3": _BUILT})


def test_p1_question_journey_ends_after_merge() -> None:
    answered = {"task_id": "a1:spec", "status": "completed", "terminal": True}
    merged = {"merged_by_service": True, "checks_green": True}
    stages: dict[str, dict[str, Any]] = {
        "S1": _S1,
        "S2": _S2,
        "S3": {**answered, "answer_delivered": True, "question_answered": True},
        "S4": {**merged, "squashed": True, "question_variant": True},
    }
    result = _run_journey("P1", stages)
    not_run = {"status": "not_run", "reason": "ask-human variant ends after merge"}
    assert result["stage_results"]["S5"] == result["stage_results"]["X"] == not_run
    assert result["ask_human"] is True and "expected_stop" not in result
    with pytest.raises(AssertionError, match="not squashed"):
        _run_journey("P1", {**stages, "S4": {**merged, "triple_linked": True}})


@pytest.mark.parametrize(
    "journey",
    [
        Journey("P1", "cli", "Claude", 1, ablation=True, ask_human=True),
        Journey("P1", "cli", "Claude", 1, arm="pilot", ask_human=True),
        Journey("P2", "cli", "Claude", 1, ask_human=True),
    ],
)
def test_question_variant_excludes_arm_ablation_and_other_projects(journey: Journey) -> None:
    with pytest.raises(ValueError, match="invalid journey"):
        journey.run({}, Budget(cast(Any, None)), "lane", readback=lambda _stage, result: result)


_WIP = {"commit": {"message": "wip: paused for question q1"}}
_SHA = "a" * 40


def test_wip_squashed_requires_no_pause_commit() -> None:
    merge = {"commit": {"message": "feat: add the feed (#1)"}}
    assert wip_squashed([merge]) is True
    assert wip_squashed([merge, _WIP]) is False


def _live_row(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, journey_run: Any) -> dict[str, Any]:
    def github_request(_self: object, _method: str, path: str) -> object:
        if "/pulls" in path:
            pull = {"number": 1, "merged": True, "merge_commit_sha": _SHA}
            return (
                [pull] if path.endswith("state=all") else {**pull, "merged_by": {"login": "x[bot]"}}
            )
        if path.endswith("/check-runs"):
            return {"check_runs": [{"name": "tests", "conclusion": "success", "head_sha": _SHA}]}
        assert "/commits?sha=main" in path, path
        return [_WIP]

    monkeypatch.setattr("socket.socket.connect", lambda *_: pytest.fail("network call"))
    monkeypatch.setattr(
        run, "LiveOperations", lambda *_: SimpleNamespace(probes={}, hidden_skip_reason=None)
    )
    monkeypatch.setattr(run, "build", lambda *_: {})
    monkeypatch.setattr(Services, "_request", lambda *_args: {})
    monkeypatch.setattr(GitHub, "request", github_request)
    monkeypatch.setattr(Journey, "run", journey_run)
    [row] = run.run_live([Journey("P1", "cli", "Claude", 1, ask_human=True)], "campaign", tmp_path)
    return row


def test_s4_readback_reports_unsquashed_pause_commit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    row = _live_row(
        monkeypatch,
        tmp_path,
        lambda _self, *_args, readback, **_kwargs: {"stage_results": {"S4": readback("S4", {})}},
    )
    observed = row["stage_results"]["S4"]
    assert observed["merged_by_service"] and observed["checks_green"]
    assert observed["question_variant"] is True and observed["squashed"] is False
    with pytest.raises(AssertionError, match="merge evidence incomplete"):
        validate("S4", {}, "P1", observed)


def test_failed_question_journey_row_keeps_ask_human(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fail(_self: object, *_args: object, **_kwargs: object) -> dict[str, Any]:
        raise AssertionError("P1 never delivered its factual answer")

    row = _live_row(monkeypatch, tmp_path, fail)
    assert row["status"] == "failed" and row["ask_human"] is True


def test_evidence_keeps_question_flags_and_drops_answer_text() -> None:
    stage = {"answer_delivered": True, "squashed": True, "question_id": "q1", "answer": "e2e-x"}
    assert safe_fields(stage, STAGE_FIELDS) == {
        "answer_delivered": True,
        "squashed": True,
        "question_id": "q1",
    }


def test_question_variants_are_opt_in() -> None:
    ordinary, factual, paused = selected(
        ["P1:cli:1", "P1:cli:1:ask-human", "P5:cli:1:ask-human"], None
    )
    assert not ordinary.ask_human
    assert factual.ask_human and paused.ask_human


def test_p5_question_variant_requires_its_own_campaign(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit, match="2"):
        main(
            [
                "--journey",
                "P5:cli:1:ask-human",
                "--journey",
                "P1:cli:1",
                "--evidence-root",
                str(tmp_path),
            ]
        )
    assert "only that journey" in capsys.readouterr().err
