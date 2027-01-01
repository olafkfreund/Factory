"""Offline checks for the step 2b adapters and entry point."""

import base64
import hashlib
import json
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from contextlib import nullcontext
from email.message import Message
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from urllib.error import HTTPError, URLError

import pytest

from scripts.e2e import acceptance, github, run, services, stages
from scripts.e2e.config import HOSTS
from scripts.e2e.cost import Budget, PilotObservation, Resource
from scripts.e2e.guard import Guard
from scripts.e2e.journey import Journey, validate
from scripts.e2e.registry import Registry
from scripts.e2e.report import pilot_summary
from scripts.e2e.surfaces import mcp


def _registry_with_repo(root: Path) -> Registry:
    registry = Registry("campaign", root)
    registry.append(
        "repo", "R1", "R1", service="github", repo_id=1, full_name="olafkfreund/e2e-20261124-P1-1"
    )
    return registry


def test_mvr_dry_run_never_opens_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[object] = []

    def forbidden(*args: object, **kwargs: object) -> None:
        calls.append((args, kwargs))
        raise AssertionError("network call")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    assert run.main(["--slice", "mvr", "--evidence-root", str(tmp_path)]) == 0
    assert calls == []
    output = capsys.readouterr().out
    assert output.count(": S1") == 5
    meta = next(tmp_path.glob("*/run.meta.json"))
    assert len(json.loads(meta.read_text())["journeys"]) == 5


def test_live_writes_results_from_injected_runner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(socket.socket, "connect", lambda *_: pytest.fail("network call"))
    seen: list[Journey] = []

    def fake_live(
        runs: list[Journey], _campaign: str, _root: Path, _cap: float
    ) -> list[dict[str, Any]]:
        seen.extend(runs)
        return [
            {"status": "failed", "probes": {"c": {"status": "skipped", "reason": "no safe seam"}}}
        ]

    monkeypatch.setattr(run, "run_live", fake_live)
    assert run.main(["--slice", "mvr", "--live", "--evidence-root", str(tmp_path)]) == 1
    assert len(seen) == 5
    meta = next(tmp_path.glob("*/run.meta.json"))
    assert json.loads(meta.read_text())["journeys"][0]["probes"]["c"]["status"] == "skipped"


def test_service_reads_key_at_each_call_without_printing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    key = tmp_path / ".token"
    key.write_text("secret-one")
    seen: list[str] = []

    class FakeHttpClient:
        def __init__(self, **kwargs: Any) -> None:
            self.auth = kwargs["auth"]
            assert kwargs["base_url"] == HOSTS["aifactory"]
            assert kwargs["follow_redirects"] is False

        def request(self, _method: str, _path: str, _body: object) -> Any:
            seen.append(self.auth()["Authorization"])
            body: object = [] if _path == "/api/mcp-stdio/projects" else {"id": "task-1"}
            return SimpleNamespace(status=200, json=body)

    monkeypatch.setattr(services, "HttpClient", FakeHttpClient)
    client = services.Services({"aifactory": key})
    assert client.read_resource("aifactory", "task", "task-1") == {
        "id": "task-1",
        "repo_node_id": None,
        "org": "default",
    }
    key.write_text("secret-two")
    assert client.read_resource("aifactory", "task", "task-1") == {
        "id": "task-1",
        "repo_node_id": None,
        "org": "default",
    }
    assert seen == ["Bearer secret-one"] * 2 + ["Bearer secret-two"] * 2
    captured = capsys.readouterr()
    assert "secret-" not in captured.out + captured.err


@pytest.mark.parametrize("paired", [False, True])
@pytest.mark.parametrize(
    ("service", "method", "statuses"),
    [
        ("cfactory", "GET", [502, 503, 200]),
        ("cfactory", "GET", [502] * 3),
        ("cfactory", "GET", [503] * 3),
        ("cfactory", "GET", [504] * 3),
        ("cfactory", "GET", [0] * 3),
        ("cfactory", "GET", [500] * 3),
        ("cfactory", "GET", [401]),
        ("cfactory", "GET", [404]),
        ("aifactory", "GET", [502]),
        ("cfactory", "POST", [502]),
    ],
)
def test_cfactory_retries_only_transient_reads(  # noqa: PLR0913
    tmp_path, monkeypatch, service, method, statuses, paired
):
    key = tmp_path / "key"
    key.write_text("test-token")
    sleeps: list[float] = []
    requests = []
    codes = iter(statuses)

    def open_request(request, **_kwargs):
        requests.append(request.get_method())
        code = next(codes)
        if code == 0:
            raise URLError("network unreachable")
        if code == 200:
            response = SimpleNamespace(status=200, read=lambda: b'{"items":[]}')
            return nullcontext(response)
        raise HTTPError(request.full_url, code, "upstream read", Message(), BytesIO())

    factory_http = services.HttpClient
    monkeypatch.setattr(
        services, "HttpClient", lambda **kw: factory_http(**kw, _sleep=sleeps.append)
    )
    monkeypatch.setattr(
        factory_http, "_no_redirect_opener", lambda _: SimpleNamespace(open=open_request)
    )
    client = services.Services({service: key})
    status = statuses[-1]
    path = "/api/workitems"
    if status == 200:
        assert client._request(service, method, path, paired=paired) == {"items": []}
    elif status == 404:
        assert client._request(service, method, path, paired=paired) is None
    else:
        error = (
            services.CFactoryReadUnavailableError
            if paired and (service, method) == ("cfactory", "GET") and status in {0, 502, 503, 504}
            else RuntimeError
        )
        with pytest.raises(error, match=f"{service} HTTP {status}") as exc:
            client._request(service, method, path, paired=paired)
        assert type(exc.value) is error
    attempts = len(statuses)
    assert requests == [method] * attempts
    assert sleeps == list(range(1, attempts))


@pytest.mark.parametrize(
    ("payload", "error"),
    [
        (b"null", "unknown shape"),
        (b"malformed", "unknown shape"),
        (b"{", "unknown shape"),
        (b'{"correlation_key":"wrong","timeline":[]}', "correlation key mismatch"),
        (b'{"correlation_key":"key","timeline":[42]}', "unknown shape"),
    ],
)
def test_paired_workitem_rejects_malformed_or_unscoped_http_response(
    tmp_path, monkeypatch, payload, error
):
    key = tmp_path / "key"
    key.write_text("test-token")
    response = SimpleNamespace(status=200, read=lambda: payload)
    monkeypatch.setattr(
        services.HttpClient,
        "_no_redirect_opener",
        lambda _: SimpleNamespace(open=lambda *_args, **_kwargs: nullcontext(response)),
    )
    client = services.Services({"cfactory": key})
    with pytest.raises(RuntimeError, match=error) as exc:
        client.workitem("key", paired=True)
    assert type(exc.value) is RuntimeError


def test_unknown_mutation_route_never_sends_request(monkeypatch: pytest.MonkeyPatch) -> None:
    client = services.Services({})
    monkeypatch.setattr(client, "_request", lambda *_: pytest.fail("unguarded request"))
    with pytest.raises(NotImplementedError, match="delete route"):
        client.delete("pfactory", "task", "task-1")


def test_service_ownership_fields_and_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = _registry_with_repo(tmp_path)
    client = services.Services({}, registry)
    responses: dict[tuple[str, str], object] = {
        ("aifactory", "/api/mcp-stdio/projects"): [
            {"id": "a1", "repoIdentity": "github.com/olafkfreund/e2e-20261124-p1-1"}
        ],
        ("pfactory", "/api/mcp-stdio/projects"): [{"id": "p1", "repo": None}],
        ("tfactory", "/api/mcp-stdio/projects"): [
            {"id": "t1", "repoLabel": "olafkfreund/e2e-20261124-P1-1"}
        ],
        ("pfactory", "/api/mcp-stdio/plan/sessions/s1"): {
            "session_id": "s1",
            "repo": "olafkfreund/e2e-20261124-P1-1",
            "org_id": "o1",
        },
        ("aifactory", "/api/mcp-stdio/tasks/a1%3Aspec"): {"id": "a1:spec"},
        ("tfactory", "/api/tfactory/tasks/spec?project_id=t1"): {
            "task_id": "spec",
            "project_id": "t1",
        },
        ("tfactory", "/api/tfactory/tasks/orphan?project_id=t9"): {
            "task_id": "orphan",
            "project_id": "t9",
        },
        ("tfactory", "/api/tfactory/tasks/other?project_id=t1"): {
            "task_id": "other",
            "project_id": "t2",
        },
        ("cfactory", "/api/cards/C-1"): {
            "card_key": "C-1",
            "tenant_id": "default",
            "repository_id": 7,
        },
        ("cfactory", "/api/tenants/default/git-repositories"): {
            "repositories": [{"id": 7, "project": "olafkfreund/e2e-20261124-P1-1"}]
        },
    }

    def fake_request(service: str, method: str, path: str, _body: object = None) -> Any:
        assert method == "GET"
        return responses[service, path]

    monkeypatch.setattr(client, "_request", fake_request)
    for service, kind, identity, field, expected in (
        ("aifactory", "project", "a1", "repo_node_id", "R1"),
        ("pfactory", "project", "p1", "org", "default"),
        ("tfactory", "project", "t1", "repo_node_id", "R1"),
        ("pfactory", "session", "s1", "org", "o1"),
        ("aifactory", "task", "a1:spec", "repo_node_id", "R1"),
        ("tfactory", "spec", "t1:spec", "repo_node_id", "R1"),
        ("cfactory", "card", "C-1", "repo_node_id", "R1"),
    ):
        resource = client.read_resource(service, kind, identity)
        assert resource is not None and resource[field] == expected
    # #3937: a TF spec echoing another project is not ours.
    assert client.read_resource("tfactory", "spec", "t1:other") is None
    orphan = client.read_resource("tfactory", "spec", "t9:orphan")
    assert orphan is not None and orphan["repo_node_id"] is None


@pytest.mark.parametrize(  # type: ignore[untyped-decorator, unused-ignore]
    "case",
    [
        ("DELETE", "aifactory", "project", "a1", "/api/projects/a1", None),
        ("DELETE", "pfactory", "project", "p1", "/api/projects/p1", None),
        ("DELETE", "tfactory", "project", "t1", "/api/projects/t1", None),
        ("DELETE", "cfactory", "card", "C-1", "/api/cards/C-1", None),
        ("DELETE", "cfactory", "repository", "7", "/api/tenants/default/git-repositories/7", None),
        (
            "POST",
            "tfactory",
            "spec",
            "t1:s1",
            "/api/mcp-stdio/projects/t1/tasks/archive",
            {"taskIds": ["t1:s1"]},
        ),
        (
            "POST",
            "aifactory",
            "task",
            "a1:s1",
            "/api/mcp-stdio/projects/a1/tasks/archive",
            {"taskIds": ["a1:s1"]},
        ),
    ],
)
def test_cleanup_routes(
    monkeypatch: pytest.MonkeyPatch,
    case: tuple[str, str, str, str, str, object],
) -> None:
    method, service, kind, identity, path, body = case
    client = services.Services({})
    seen: list[object] = []
    monkeypatch.setattr(client, "_request", lambda *args: seen.append(args))
    client.delete(service, kind, identity)
    expected = (service, method, path, body) if body is not None else (service, method, path)
    assert seen == [expected]


def test_github_create_and_push_keep_token_out_of_argv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = tmp_path / "token"
    token.write_text("test-secret")
    client = github.GitHub(token)
    requested: list[object] = []

    def fake_request(*args: object) -> dict[str, str]:
        requested.append(args)
        return {"name": "repo"}

    monkeypatch.setattr(client, "request", fake_request)
    assert client.create_repo("repo") == {"name": "repo"}
    assert requested == [
        ("POST", "/user/repos", {"name": "repo", "private": False, "auto_init": False})
    ]
    starter = tmp_path / "starter"
    triple = tmp_path / "triple"
    starter.mkdir()
    triple.mkdir()
    (starter / "a.txt").write_text("a")
    for stage in ("intent", "spec", "plan"):
        folder = triple / stage
        folder.mkdir()
        (folder / "test.md").write_text("---\nstatus: approved\n---\n")
    (triple / "execution.json").write_text("{}")
    calls: list[tuple[list[str], dict[str, str]]] = []

    def fake_run(argv: list[str], **kwargs: Any) -> None:
        calls.append((argv, kwargs["env"]))

    monkeypatch.setattr("scripts.e2e.github.subprocess.run", fake_run)
    client.push_starter(starter, triple, "olafkfreund/repo", tmp_path / "work")
    assert len(calls) == 20  # push, then origin remote and origin/main for factory submit
    assert all("test-secret" not in str(argv) for argv, _ in calls)
    basic = base64.b64encode(b"x-access-token:test-secret").decode()
    assert all(env["GIT_CONFIG_VALUE_0"] == f"Authorization: basic {basic}" for _, env in calls)
    assert all(env["GIT_CONFIG_KEY_1"] == "credential.helper" for _, env in calls)
    assert all(
        env["GIT_CONFIG_VALUE_1"] == "" and env["GIT_TERMINAL_PROMPT"] == "0" for _, env in calls
    )
    assert (tmp_path / "work" / "a.txt").read_text() == "a"
    assert (tmp_path / "work" / "execution.json").read_text() == "{}"
    assert (tmp_path / "work" / "plan" / "test.md").read_text() == ("---\nstatus: approved\n---\n")


def test_mcp_surface_uses_isolated_stdio_transport(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[list[str], dict[str, Any]]] = []

    def fake_run(argv: list[str], **kwargs: Any) -> Any:
        seen.append((argv, kwargs))
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps(
                {
                    "error": False,
                    "content": [json.dumps({"outcome": "ok", "result": {"id": "p1"}})],
                }
            ),
        )

    monkeypatch.setattr("scripts.e2e.surfaces.cli.shutil.which", lambda _: "/bin/uv")
    assert (
        mcp.invoke(
            "factory_project_add", {"portal": "pfactory"}, cwd=tmp_path, key_files={}, run=fake_run
        )["result"]["id"]
        == "p1"
    )
    argv, kwargs = seen[0]
    assert argv[:4] == ["/bin/uv", "run", "--no-project", "--with-editable"]
    assert json.loads(kwargs["input"])["tool"] == "factory_project_add"
    assert kwargs["env"]["HOME"] != str(Path.home())


def test_aif_usage_maps_wire_cost_for_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    client = services.Services({})
    monkeypatch.setattr(
        client,
        "_request",
        lambda *_: {
            "totalTokens": 42,
            "totalCostUsd": 1.25,
        },
    )
    assert client.usage("a1:s1")["cost_usd"] == 1.25
    assert client.usage("a1:s1")["total_tokens"] == 42


def test_status_readback_and_session_close_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    client = services.Services({})
    calls: list[tuple[object, ...]] = []

    def fake_request(*args: object) -> Any:
        calls.append(args)
        path = str(args[2])
        if path.endswith("/status"):
            return {"is_running": False, "queued": False}
        if path.endswith("/tasks?project_id=a1"):
            return {"tasks": [{"id": "a1:s1"}]}
        if path.endswith("/verdicts.json?project_id=t1"):
            return {"verdicts": []}
        if path.endswith("/api/tokens"):
            return {"by_work_item": []}
        if path.endswith("/api/anomalies"):
            return {"anomalies": []}
        return {"source_sha": "a" * 40}

    monkeypatch.setattr(client, "_request", fake_request)
    assert client.task_ids("a1") == {"a1:s1"}
    assert client.stop_status("a1:s1") == {"status": "stopped"}
    verdict = client.verdict("t1:s1")
    assert verdict is not None and verdict["verdict_sha"] == "a" * 40
    assert client.qa_report("a1:s1") is not None
    assert client.timeline("card") is not None
    assert client.workitem("card") is not None
    assert client.tokens() == {"by_work_item": []}
    assert client.anomalies() == []
    client.stop("a1:s1")
    client.close_session("s1")
    paths = {str(call[2]) for call in calls}
    assert {
        "/api/mcp-stdio/tasks?project_id=a1",
        "/api/mcp-stdio/tasks/a1%3As1/status",
        "/api/tfactory/tasks/s1?project_id=t1",
        "/api/tfactory/tasks/s1/verdicts.json?project_id=t1",
        "/api/mcp-stdio/tasks/a1%3As1/qa-report",
        "/api/workitems/card/timeline",
        "/api/workitems/card",
        "/api/tokens",
        "/api/anomalies",
        "/api/tasks/a1%3As1/stop",
        "/api/plan/sessions/s1/discard",
    } <= paths


def test_emitted_pf_session_is_retained_without_discard(monkeypatch: pytest.MonkeyPatch) -> None:
    client = services.Services({})
    monkeypatch.setattr(
        client,
        "read_resource",
        lambda *_: {"id": "s1", "status": "emitted", "org": "default"},
    )
    monkeypatch.setattr(client, "_request", lambda *_: pytest.fail("emitted session discarded"))
    assert client.close_session("s1") == {"retained": True}


def test_enable_pr_endgame_turns_on_auto_pr_and_merge(monkeypatch: pytest.MonkeyPatch) -> None:
    client = services.Services({})
    calls: list[tuple[object, ...]] = []

    def fake_request(*args: object) -> dict[str, Any]:
        calls.append(args)
        return {}

    monkeypatch.setattr(client, "_request", fake_request)
    client.enable_pr_endgame("a1")
    assert calls == [
        ("aifactory", "PATCH", "/api/projects/a1/settings", {"autoPr": True, "autoMerge": True})
    ]


def test_cf_repository_and_card_creation_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = _registry_with_repo(tmp_path)
    client = services.Services({}, registry)
    calls: list[tuple[object, ...]] = []

    def fake_request(service: str, method: str, path: str, body: object = None) -> Any:
        calls.append((service, method, path, body))
        if path.endswith("/git-connections"):
            return {"connections": [{"id": 2, "provider": "github", "status": "verified"}]}
        if path.endswith("/repositories") and method == "POST":
            return {"id": 7}
        if path.endswith("/git-repositories"):
            return {"repositories": [{"id": 7, "project": "olafkfreund/e2e-20261124-P1-1"}]}
        if path == "/api/cards":
            return {"card_key": "C-1"}
        if path == "/api/cards/C-1":
            return {"card_key": "C-1", "repository_id": 7, "tenant_id": "default"}
        return None

    monkeypatch.setattr(client, "_request", fake_request)
    repo = client.register_cf_repository("olafkfreund/e2e-20261124-P1-1", "a1")
    assert repo["repo_node_id"] == "R1"
    card = client.create_card("C-1", "olafkfreund/e2e-20261124-P1-1", 1)
    assert card["repo_node_id"] == "R1"
    assert (
        "cfactory",
        "POST",
        "/api/cards",
        {
            "card_key": "C-1",
            "title": "C-1",
            "repository_id": 7,
            "correlation_key": "1",
            "issue_ref": "olafkfreund/e2e-20261124-P1-1#1",
        },
    ) in calls


def test_github_pr_issue_protection_and_delete_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    client = github.GitHub()
    calls: list[tuple[object, ...]] = []

    def fake_request(*args: object) -> Any:
        calls.append(args)
        if str(args[1]).endswith("/pulls?state=all"):
            return [{"number": 3}]
        return {"number": 3}

    monkeypatch.setattr(client, "request", fake_request)
    full = "olafkfreund/e2e-20261124-P1-1"
    client.pull_request(full)
    client.pull_files(full, 3)
    client.check_runs(full, "a" * 40)
    client.protect_main(full)
    client.main_protection(full)
    client.create_issue(full, "test")
    client.delete_repo(full)
    assert ("GET", f"/repos/{full}/pulls/3") in calls
    assert ("DELETE", f"/repos/{full}") in calls
    assert ("POST", f"/repos/{full}/issues", {"title": "test"}) in calls


def test_probe_request_keeps_rejection_status_and_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = tmp_path / "token"
    token.write_text("test-secret")
    seen: list[object] = []

    class FakeHttpClient:
        def __init__(self, **kwargs: Any) -> None:
            seen.append(kwargs["auth"]()["Authorization"])

        def request(self, method: str, path: str, body: object) -> Any:
            seen.append((method, path, body))
            return SimpleNamespace(status=422, json={"detail": "intent blob SHA mismatch"})

    monkeypatch.setattr(services, "HttpClient", FakeHttpClient)
    response = services.Services({"pfactory": token}).probe_request(
        "pfactory", "POST", "/api/mcp-stdio/plan/sessions/ingest-approved", {"x": 1}
    )
    assert response == {
        "status": 422,
        "reason": "intent blob SHA mismatch",
        "body": {"detail": "intent blob SHA mismatch"},
    }
    assert seen[0] == "Bearer test-secret"


class _S1Operations:
    """S1 onboarding fakes shared by the stage-wiring tests (jscpd clone budget)."""

    def create_repo(self, name: str) -> dict[str, Any]:
        return {"node_id": "R1", "full_name": f"olafkfreund/{name}"}

    def set_topics(self, *_: object) -> None:
        return None

    def push_starter(self, *_: object) -> None:
        return None

    def protect_main(self, *_: object) -> None:
        return None

    def create_issue(self, *_: object) -> dict[str, Any]:
        return {"number": 1}

    def create_card(self, *_: object) -> dict[str, Any]:
        return {"key": "c1"}

    def register_cf_repository(self, *_: object) -> dict[str, Any]:
        return {"id": 7}

    def enable_pr_endgame(self, *_: object) -> None:
        return None

    def onboard(self, service: str, *_: object) -> dict[str, Any]:
        return {"id": service + "-1"}

    def read_resource(self, _service: str, kind: str, identity: str) -> dict[str, Any]:
        return {"key" if kind == "card" else "id": identity}


def test_stages_use_guard_for_every_mutation() -> None:
    calls: list[tuple[str, str]] = []
    recorded: list[tuple[tuple[object, ...], dict[str, object]]] = []

    class FakeOperations(_S1Operations):
        def submit(self, *_: object) -> dict[str, Any]:
            return {"session_id": "s1", "task_id": "t1"}

        def probe_c(self, *_: object) -> dict[str, Any]:
            return {"status": 422, "reason": "intent blob SHA mismatch"}

        def probe_e(self, *_: object) -> dict[str, Any]:
            return {"status": 200, "reason": "deduplicated", "before": 1, "after": 1}

    built = stages.build(
        Journey("P1", "cli", "Claude", 1),
        cast(Guard, _fake_guard(calls, recorded)),
        cast(stages.Operations, FakeOperations()),
        "e2e-20261124-P1-1",
    )
    built["S1"](999, lambda *_: None)
    built["S2"](999, lambda *_: None)
    assert calls == [
        ("github", "create"),
        ("github", "repo"),
        ("github", "repo"),
        ("github", "repo"),
        ("aifactory", "project"),
        ("pfactory", "project"),
        ("tfactory", "project"),
        ("aifactory", "project"),
        ("cfactory", "repository"),
        ("cfactory", "card"),
        ("pfactory", "project"),
        ("pfactory", "session"),
        ("aifactory", "task"),
    ]
    assert [row[0][0:2] for row in recorded] == [("session", "s1"), ("task", "t1")]


def _fake_guard(
    calls: list[tuple[str, str]] | None = None,
    recorded: list[tuple[tuple[object, ...], dict[str, object]]] | None = None,
) -> Any:
    seen = calls if calls is not None else []
    rows = recorded if recorded is not None else []

    class FakeGuard:
        def __init__(self) -> None:
            self.registry = SimpleNamespace(
                append=lambda *args, **kwargs: rows.append((args, kwargs)),
                active=lambda: [{"kind": "repo", "id": "R1", "full_name": "olafkfreund/repo"}],
            )

        def create_repo(
            self,
            _name: str,
            create: Callable[[], dict[str, Any]],
            set_topics: Callable[[str, list[str]], object],
        ) -> dict[str, Any]:
            seen.append(("github", "create"))
            repo = create()
            set_topics(repo["full_name"], ["factory-e2e"])
            return repo

        def create_resource(
            self, kind: str, service: str, _repo: str, create: Callable[[], dict[str, Any]]
        ) -> dict[str, Any]:
            seen.append((service, kind))
            return create()

        def mutate(self, service: str, kind: str, _identity: str, action: Any) -> Any:
            seen.append((service, kind))
            return action()

    return FakeGuard()


def test_live_operations_test_passes_correlation_key_per_surface(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "spec").mkdir()
    (tmp_path / "spec" / "2026-11-27-1-demo.md").write_text("---\nstatus: approved\n---\n")
    cli_calls: list[list[str]] = []
    mcp_calls: list[tuple[str, dict[str, object]]] = []

    def fake_cli(command: list[str], **_kwargs: Any) -> dict[str, Any]:
        cli_calls.append(command)
        return {"tf_id": "tf:t1/s1", "tfactory_source_sha": "a" * 40}

    def fake_mcp(tool: str, arguments: dict[str, object], **_kwargs: Any) -> dict[str, Any]:
        mcp_calls.append((tool, arguments))
        return {"tf_id": "tf:t1/s1", "tfactory_source_sha": "a" * 40}

    monkeypatch.setattr(stages, "invoke", fake_mcp)
    fake_github = SimpleNamespace(fetch_commit=lambda *_: None)
    fake_services = SimpleNamespace()

    for surface in ("cli", "mcp"):
        ops = stages.LiveOperations(
            Journey("P1", surface, "Claude", 1),
            cast(Guard, _fake_guard()),
            cast(services.Services, fake_services),
            cast(github.GitHub, fake_github),
            tmp_path,
        )
        ops.projects["tfactory"] = "t1"
        monkeypatch.setattr(ops.cli, "execute", fake_cli)
        ops.test("olafkfreund/repo", "a" * 40, surface, "pf-337-x")
        ops.test("olafkfreund/repo", "a" * 40, surface, None)

    assert cli_calls[0][-2:] == ["--correlation-key", "pf-337-x"]
    assert "--correlation-key" not in cli_calls[1]
    assert mcp_calls[0] == (
        "factory_test",
        {
            "project_id": "t1",
            "criteria": "spec/2026-11-27-1-demo.md",
            "branch": "a" * 40,
            "correlation_key": "pf-337-x",
        },
    )
    assert mcp_calls[1][0] == "factory_test"
    assert "correlation_key" not in mcp_calls[1][1]


@pytest.mark.parametrize(  # type: ignore[untyped-decorator, unused-ignore]
    "submit_key",
    ["pf-337-x", None],
)
def test_s5_passes_state_correlation_key_to_test(submit_key: str | None) -> None:
    seen_keys: list[str | None] = []

    class FakeOperations(_S1Operations):
        def submit(self, *_: object) -> dict[str, Any]:
            out: dict[str, Any] = {"session_id": "s1", "task_id": "a1:pre"}
            if submit_key is not None:
                out["correlation_key"] = submit_key
            return out

        def pull_request(self, *_: object) -> dict[str, Any]:
            return {
                "merged": True,
                "merge_commit_sha": "a" * 40,
                "head": {"repo": {"full_name": "olafkfreund/repo"}, "sha": "b" * 40},
            }

        def checks_green(self, *_: object) -> bool:
            return True

        def test(
            self,
            _full_name: str,
            _sha: str,
            _surface: str,
            correlation_key: str | None = None,
        ) -> dict[str, Any]:
            seen_keys.append(correlation_key)
            return {"spec_id": "tfactory-1:s1", "verdict_sha": "a" * 40}

        def verdict(self, _identity: str) -> dict[str, Any]:
            return {"verdict_sha": "a" * 40}

        def hidden(self, *_: object) -> bool:
            return True

    built = stages.build(
        Journey("P1", "cli", "Claude", 1),
        cast(Guard, _fake_guard()),
        cast(stages.Operations, FakeOperations()),
        "repo",
    )
    built["S1"](999, lambda *_: None)
    built["S2"](999, lambda *_: None)
    built["S4"](999, lambda *_: None)
    built["S5"](999, lambda *_: None)
    assert seen_keys == [submit_key]
    proof = built["X"](999, lambda *_: None)
    assert proof["repo_node_id"] == "R1"
    assert proof["tfactory_project"] == "tfactory-1"
    assert proof["task_id"] == "a1:pre"
    assert proof["post_merge_spec"] == "tfactory-1:s1"
    assert proof["reviewed_head"] == "b" * 40
    assert proof["merge_sha"] == "a" * 40
    assert proof["deadline"] == 999
    assert proof.get("correlation_key") == submit_key


@pytest.mark.parametrize(  # type: ignore[untyped-decorator, unused-ignore]
    "surface",
    ["cli", "mcp"],
)
def test_submit_to_test_handoff_preserves_correlation_key_per_surface(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, surface: str
) -> None:
    (tmp_path / "plan").mkdir()
    (tmp_path / "spec").mkdir()
    (tmp_path / "plan" / "2026-11-27-1-demo.md").write_text("---\nstatus: approved\n---\n")
    (tmp_path / "spec" / "2026-11-27-1-demo.md").write_text("---\nstatus: approved\n---\n")

    cli_calls: list[list[str]] = []
    mcp_calls: list[tuple[str, dict[str, object]]] = []

    def handle_surface(kind: str) -> dict[str, Any]:
        if kind == "project_add":
            return {"result": {"id": "proj-1"}}
        if kind == "submit":
            return {
                "session_id": "pf:s1",
                "aifactory_task_id": "af:t1",
                "correlation_key": "pf-337-x",
                "outcome": "ok",
            }
        return {"tf_id": "tf:t1/s1", "tfactory_source_sha": "a" * 40}

    def fake_cli(command: list[str], **_kwargs: Any) -> dict[str, Any]:
        cli_calls.append(command)
        if command[:2] == ["project", "add"]:
            return handle_surface("project_add")
        if command[0] == "submit":
            return handle_surface("submit")
        return handle_surface("test")

    def fake_mcp(tool: str, arguments: dict[str, object], **_kwargs: Any) -> dict[str, Any]:
        mcp_calls.append((tool, arguments))
        if tool == "factory_project_add":
            return handle_surface("project_add")
        if tool == "factory_submit":
            return handle_surface("submit")
        return handle_surface("test")

    fake_github = SimpleNamespace(
        create_repo=lambda name: {"node_id": "R1", "full_name": f"olafkfreund/{name}"},
        set_topics=lambda *_: None,
        push_starter=lambda *_: None,
        protect_main=lambda *_: None,
        create_issue=lambda *_: {"number": 1},
        pull_request=lambda *_: {"merged": True, "merge_commit_sha": "a" * 40},
        fetch_commit=lambda *_: None,
    )
    fake_services = SimpleNamespace(
        read_resource=lambda _service, kind, identity: {
            "key" if kind == "card" else "id": identity
        },
        enable_pr_endgame=lambda *_: None,
        register_cf_repository=lambda *_: {"id": 7},
        create_card=lambda *_: {"key": "c1"},
        verdict=lambda *_: {"verdict_sha": "a" * 40},
    )

    monkeypatch.setattr(stages, "invoke", fake_mcp)
    ops = stages.LiveOperations(
        Journey("P1", surface, "Claude", 1),
        cast(Guard, _fake_guard()),
        cast(services.Services, fake_services),
        cast(github.GitHub, fake_github),
        tmp_path,
    )
    monkeypatch.setattr(ops.cli, "execute", fake_cli)
    monkeypatch.setattr(ops, "hidden", lambda *_: True)

    built = stages.build(
        Journey("P1", surface, "Claude", 1),
        cast(Guard, _fake_guard()),
        cast(stages.Operations, ops),
        "repo",
    )
    built["S1"](999, lambda *_: None)
    built["S2"](999, lambda *_: None)
    built["S5"](999, lambda *_: None)

    if surface == "cli":
        test_argv = next(cmd for cmd in cli_calls if cmd[0] == "test")
        assert test_argv[-2:] == ["--correlation-key", "pf-337-x"]
    else:
        _, test_args = next(call for call in mcp_calls if call[0] == "factory_test")
        assert test_args["correlation_key"] == "pf-337-x"


@pytest.fixture(scope="module")
def s5_workspace(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str, str, str]:
    workspace = tmp_path_factory.mktemp("s5-workspace")
    executable = shutil.which("git")
    assert executable is not None

    def git(*args: str) -> str:
        return subprocess.check_output(  # noqa: S603
            [executable, "-c", "core.hooksPath=/dev/null", *args], cwd=workspace, text=True
        ).strip()

    git("init", "-q", "--object-format=sha1")
    git("config", "user.name", "Factory E2E")
    git("config", "user.email", "e2e@example.test")
    git("commit", "-qm", "Before suite", "--allow-empty", "--no-gpg-sign")
    missing_suite_sha = git("rev-parse", "HEAD")
    path = workspace / "tests/test_wordfreq.py"
    path.parent.mkdir()
    original = b"def test_example():\n    assert True\n"
    path.write_bytes(original)
    git("add", str(path))
    git("commit", "-qm", "Add suite", "--no-gpg-sign")
    merge_sha = git("rev-parse", "HEAD")
    git("replace", merge_sha, missing_suite_sha)
    path.write_bytes(b"modified worktree file\n")
    return workspace, merge_sha, hashlib.sha256(original).hexdigest(), missing_suite_sha


@pytest.fixture
def s5_readback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, s5_workspace: tuple[Path, str, str, str]
) -> Callable[..., dict[str, Any]]:
    workspace, merge_sha, _, _ = s5_workspace
    monkeypatch.setattr(socket.socket, "connect", lambda *_: pytest.fail("network call"))
    monkeypatch.setattr(
        run,
        "LiveOperations",
        lambda *_: SimpleNamespace(workspace=workspace, probes={}, hidden_skip_reason=None),
    )
    monkeypatch.setattr(run, "build", lambda *_: {})

    def read(document: object, project: str = "P1", revision: str = merge_sha) -> dict[str, Any]:
        verdict_requests: list[str] = []

        def request(_self: object, service: str, method: str, path: str) -> object:
            assert method == "GET"
            if path.startswith("/api/tfactory/tasks/"):
                assert service == "tfactory"
                verdict_requests.append(path)
                if path == "/api/tfactory/tasks/spec?project_id=project":
                    return {"source_sha": revision}
                assert path == "/api/tfactory/tasks/spec/verdicts.json?project_id=project"
                return document
            return {}

        monkeypatch.setattr(services.Services, "_request", request)
        monkeypatch.setattr(
            Journey,
            "run",
            lambda _self, *_args, readback, **_kwargs: {
                "stage_results": {
                    "S5": readback(
                        "S5",
                        {
                            "spec_id": "project:spec",
                            "merge_sha": revision,
                            "hidden_suite_sha": revision,
                            "hidden_green": True,
                        },
                    )
                }
            },
        )
        [result] = run.run_live([Journey(project, "cli", "Claude", 1)], "campaign", tmp_path)
        assert result["status"] == "passed", result
        assert verdict_requests == [
            "/api/tfactory/tasks/spec?project_id=project",
            "/api/tfactory/tasks/spec/verdicts.json?project_id=project",
        ]
        return cast(dict[str, Any], result["stage_results"]["S5"])

    return read


@pytest.fixture
def s5_report(s5_workspace: tuple[Path, str, str, str]) -> dict[str, Any]:
    _, merge_sha, digest, _ = s5_workspace
    signals = {
        "coverage_delta_pct": 1,
        "stability": 1,
        "mutation": 1,
        "ci_parity": 1,
        "confidence": 1,
    }
    return {
        "verdicts": [
            {"signals_summary": signals.copy()},
            {"signals_summary": signals.copy()},
            {
                "verdict": "accept",
                "test_file": "tests/test_wordfreq.py",
                "source_suite": {
                    "path": "tests/test_wordfreq.py",
                    "source_sha": merge_sha,
                    "blob_sha256": digest,
                    "returncode": 0,
                    "failed": 0,
                    "executed": 36,
                    "junit": "findings/pytest/source.xml",
                },
            },
        ]
    }


def test_p1_s5_reads_mixed_verdict_at_local_merge_blob(s5_readback, s5_report, s5_workspace):
    observed = s5_readback(s5_report)
    assert observed["verdict_sha"] == observed["merge_sha"] == s5_workspace[1]
    assert observed["signals"] == 5 and observed["source_suite_verified"] is True
    assert "verdicts" not in observed
    validate("S5", {}, "P1", observed)

    # A matching hash of the modified checkout must still fail.
    path = s5_workspace[0] / "tests/test_wordfreq.py"
    s5_report["verdicts"][-1]["source_suite"]["blob_sha256"] = hashlib.sha256(
        path.read_bytes()
    ).hexdigest()
    assert s5_readback(s5_report)["source_suite_verified"] is False


@pytest.mark.parametrize(
    "document", [[], "bad", {}, {"raw": "null"}, {"verdicts": None}, {"verdicts": {}}]
)
def test_p1_s5_keeps_malformed_verdict_diagnostics(s5_readback, document):
    observed = s5_readback(document)
    assert observed["signals"] == 0 and observed["source_suite_verified"] is False


@pytest.mark.parametrize(
    ("shape", "signals", "suite_verified"),
    [
        ("empty", 0, False),
        ("source_only", 0, True),
        ("missing_suite", 5, False),
        ("duplicate_suite", 5, False),
        ("non_object_row", 0, False),
        ("non_object_signals", 0, True),
    ],
)
def test_p1_s5_verdict_row_shapes(s5_readback, s5_report, shape, signals, suite_verified):
    first, second, suite = s5_report["verdicts"]
    s5_report["verdicts"] = {
        "empty": [],
        "source_only": [suite],
        "missing_suite": [first, second],
        "duplicate_suite": [first, second, suite, suite],
        "non_object_row": [first, second, suite, None],
        "non_object_signals": [first, {"signals_summary": list(first["signals_summary"])}, suite],
    }[shape]
    observed = s5_readback(s5_report)
    assert observed["signals"] == signals and observed["source_suite_verified"] is suite_verified


@pytest.mark.parametrize(
    "signal", ["coverage_delta_pct", "stability", "mutation", "ci_parity", "confidence"]
)
def test_p1_s5_requires_each_signal_on_every_generated_row(s5_readback, s5_report, signal):
    del s5_report["verdicts"][1]["signals_summary"][signal]
    observed = s5_readback(s5_report)
    assert observed["signals"] == 0 and observed["source_suite_verified"] is True


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("verdict", "reject"),
        ("test_file", "tests/other.py"),
        ("source_suite", None),
        ("source_suite", {}),
        ("source_suite", "unknown"),
        ("path", "tests/other.py"),
        ("source_sha", "b" * 40),
        ("blob_sha256", "c" * 64),
        ("returncode", 1),
        ("returncode", 0.0),
        ("returncode", False),
        ("failed", 1),
        ("failed", "0"),
        ("failed", False),
        ("executed", 0),
        ("executed", 36.0),
        ("executed", True),
        ("junit", "/findings/source.xml"),
        ("junit", "other/source.xml"),
        ("junit", "findings/"),
        ("junit", "findings/source.xml/"),
        ("junit", "findings/source"),
        ("junit", "findings//source.xml"),
        ("junit", "findings/./source.xml"),
        ("junit", "findings/../source.xml"),
        ("junit", "findings/sub\\source.xml"),
        ("junit", "findings/source\0.xml"),
    ],
)
def test_p1_s5_rejects_invalid_suite_fields(s5_readback, s5_report, field, value):
    row = s5_report["verdicts"][-1]
    target = row if field in row else row["source_suite"]
    target[field] = value
    observed = s5_readback(s5_report)
    assert observed["signals"] == 5 and observed["source_suite_verified"] is False


@pytest.mark.parametrize(
    "field", ["executed", "returncode", "failed", "blob_sha256", "junit", "path", "source_sha"]
)
def test_p1_s5_rejects_missing_suite_fields(s5_readback, s5_report, field):
    del s5_report["verdicts"][-1]["source_suite"][field]
    assert s5_readback(s5_report)["source_suite_verified"] is False


def test_p1_s5_rejects_missing_git_blob_or_invalid_revision(s5_readback, s5_report, s5_workspace):
    for sha in (s5_workspace[3], "HEAD", "z" * 40):
        s5_report["verdicts"][-1]["source_suite"]["source_sha"] = sha
        assert s5_readback(s5_report, revision=sha)["source_suite_verified"] is False


def test_non_p1_s5_retains_signal_behavior(s5_readback, s5_report):
    signals = list(s5_report["verdicts"][0]["signals_summary"])
    observed = s5_readback({"verdicts": [{"signals_summary": signals}]}, project="P2")
    assert observed["signals"] == 5 and "source_suite_verified" not in observed
    validate(
        "S5",
        {},
        "P2",
        {**observed, "hidden_suite_sha": observed["merge_sha"], "hidden_green": True},
    )


def test_tf_listing_is_project_scoped(monkeypatch: pytest.MonkeyPatch) -> None:
    client = services.Services({})
    rows = [{"project_id": "tf.project", "spec_id": "pre"}]

    def request(service: str, method: str, path: str) -> dict[str, Any]:
        assert (service, method, path) == (
            "tfactory",
            "GET",
            "/api/tfactory/tasks?project_id=tf.project",
        )
        return {"tasks": rows}

    monkeypatch.setattr(client, "_request", request)
    assert client.tf_runs("tf.project") == rows
    rows.append({"project_id": "other", "spec_id": "pre"})
    with pytest.raises(RuntimeError, match="scoped task listing"):
        client.tf_runs("tf.project")


@pytest.mark.parametrize(  # type: ignore[untyped-decorator, unused-ignore]
    ("status", "merge_base", "expected"),
    [("ahead", "a", True), ("ahead", "b", False), ("diverged", "a", False)],
)
def test_source_ancestry_compares_in_registered_repo(
    monkeypatch: pytest.MonkeyPatch, status: str, merge_base: str, expected: bool
) -> None:
    client = github.GitHub()
    repo = "olafkfreund/e2e-20261124-P1-1"
    source, head = "a" * 40, "b" * 40

    def compare(method: str, path: str) -> dict[str, Any]:
        assert (method, path) == ("GET", f"/repos/{repo}/compare/{source}...{head}")
        return {"status": status, "merge_base_commit": {"sha": merge_base * 40}}

    monkeypatch.setattr(client, "request", compare)
    assert client.is_ancestor(repo, source, head) is expected
    assert client.is_ancestor(repo, head, head)
    assert not client.is_ancestor(repo, "refs/heads/main", head)


@pytest.mark.parametrize(  # type: ignore[untyped-decorator, unused-ignore]
    "case",
    [
        "valid",
        "unsafe_owner",
        "unsafe_sha",
        "uppercase_sha",
        "short_sha",
        "nonstring_sha",
        "wrong_sha",
        "malformed",
        "missing_files",
        "empty_files",
        "full_page",
        "overfull_page",
        "404",
        "422",
        "503",
        "request_error",
    ],
)
def test_read_commit_requires_scoped_complete_response(
    monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    client = github.GitHub()
    repo, sha = "olafkfreund/e2e-20261124-P1-1", "a" * 40
    requested_repo = "other/e2e-20261124-P1-1" if case == "unsafe_owner" else repo
    requested_sha = {
        "unsafe_sha": "a" * 39 + "?",
        "uppercase_sha": sha.upper(),
        "short_sha": sha[:-1],
        "nonstring_sha": 123,
    }.get(case, sha)
    commit = {
        "sha": "b" * 40 if case == "wrong_sha" else sha,
        "files": [{"filename": "tests/test_cli.py", "status": "added"}]
        * {"empty_files": 0, "full_page": 100, "overfull_page": 101}.get(case, 1),
    }
    if case == "missing_files":
        del commit["files"]
    calls = []

    def request(method: str, path: str) -> object:
        calls.append((method, path))
        assert (method, path) == ("GET", f"/repos/{repo}/commits/{sha}?per_page=100")
        if case.isdecimal():
            raise HTTPError(path, int(case), "unavailable", Message(), None)
        if case == "request_error":
            raise RuntimeError("GitHub request failed")
        return [] if case == "malformed" else commit

    monkeypatch.setattr(client, "request", request)
    assert client.read_commit(requested_repo, requested_sha) == (
        commit if case == "valid" else None
    )
    assert len(calls) == int(requested_repo == repo and requested_sha == sha)


@pytest.mark.parametrize(  # type: ignore[untyped-decorator, unused-ignore]
    ("case", "missing", "scope_errors", "mismatches"),
    [
        ("both", [], [], []),
        ("source_components", [], [], []),
        ("aif_cost_only", [], [], []),
        ("idless_event", [], [], []),
        ("malformed_event_time", [], [], []),
        ("naive_event_time", [], [], []),
        ("late", [], [], []),
        ("after_deadline", ["post_merge"], [], []),
        ("missing", ["post_merge"], [], []),
        ("usage_free", ["post_merge"], [], []),
        ("foreign_event", ["post_merge"], [], []),
        ("foreign_bare_event", ["post_merge"], [], []),
        ("foreign_spec", ["post_merge"], ["post_merge"], []),
        ("foreign_repo", ["pre_merge"], ["pre_merge"], []),
        ("foreign_key", ["pre_merge"], ["pre_merge"], []),
        ("pre_revision", ["pre_merge"], ["pre_merge"], []),
        ("base_revision", ["pre_merge"], ["pre_merge"], []),
        ("outside_pr", ["pre_merge"], ["pre_merge"], []),
        ("duplicate_pre_merge", ["pre_merge"], ["pre_merge"], []),
        ("post_revision", ["post_merge"], ["post_merge"], []),
        ("same_spec", ["pre_merge", "post_merge"], ["distinct_specs"], []),
        ("same_event", [], ["distinct_events"], []),
        ("unreviewed", ["pre_merge"], ["pre_merge"], []),
        ("source_tokens", [], [], ["post_merge"]),
        ("source_cost", [], [], ["post_merge"]),
        ("unmeasured", [], [], ["post_merge"]),
        ("total_tokens", [], [], ["work_item"]),
        ("total_cost", [], [], ["work_item"]),
        ("aif_cost", [], [], ["aifactory"]),
        ("writeback_both", [], [], []),
        ("writeback_late", [], [], []),
        ("writeback_missing_pre", ["pre_merge"], [], []),
        ("writeback_missing", ["post_merge"], [], []),
        ("writeback_after_deadline", ["post_merge"], [], []),
        ("writeback_source_tokens", [], [], ["post_merge"]),
        ("writeback_post_revision", ["post_merge"], ["post_merge"], []),
        *[
            (
                f"paired_{mode}:{read}",
                ["pre_merge", "post_merge"]
                if mode == "late" or (read == "work_item" and mode in {"exhaust", "absent"})
                else [],
                [],
                [],
            )
            for read in ("work_item", "timeline", "anomalies", "token_totals")
            for mode in ("recover", "exhaust", "late", "absent")
        ],
        ("paired_receipts:missing", ["post_merge"], [], []),
        ("paired_receipts:foreign_key", ["pre_merge"], ["pre_merge"], []),
        ("paired_receipts:total_cost", [], [], ["work_item"]),
        *[
            (f"writeback_{case}", ["pre_merge"], ["pre_merge"], [])
            for case in (
                "unreviewed",
                "unapproved",
                "bad_qa",
                "bad_qa_sha",
                "missing_qa",
                "different_source",
                "base_revision",
                "outside_pr",
                "foreign_key",
                "foreign_repo",
                "wrong_commit",
                "nonterminal",
                "missing_status",
                "bad_status",
                "bad_writer",
                "failed",
                "skipped",
                "dry_run",
                "nonbool_writer",
                "bad_paths",
                "empty_paths",
                "duplicate_paths",
                "unsafe_paths",
                "wrong_parent",
                "extra_parent",
                "bad_parent",
                "empty_files",
                "bad_file",
                "bad_filename",
                "duplicate_files",
                "unmatched_paths",
                "source_edit",
                "workflow_edit",
                "modified",
                "removed",
            )
        ],
    ],
)
def test_p1_x_reconciles_scoped_source_and_event_usage(  # noqa: PLR0912, PLR0915
    monkeypatch: pytest.MonkeyPatch,
    case: str,
    missing: list[str],
    scope_errors: list[str],
    mismatches: list[str],
) -> None:
    repo = "olafkfreund/e2e-20261124-P1-1"
    source, head, merge, base = (char * 40 for char in "abcd")
    paired = case.startswith("paired_")
    mode, _, read = case.removeprefix("paired_").partition(":") if paired else ("", "", "")
    if paired:
        case = read if mode == "receipts" else "both"
    writeback = case.startswith("writeback_")
    case = case.removeprefix("writeback_")
    scope: dict[str, Any] = {
        "full_name": repo,
        "repo_node_id": "R1",
        "tfactory_project": "t1",
        "correlation_key": "pf-1",
        "task_id": "a1:build",
        "reviewed_head": head,
        "reviewed_base": base,
        "merge_sha": merge,
        "post_merge_spec": {
            "foreign_spec": "other:verify",
            "same_spec": "t1:build",
        }.get(case, "t1:verify"),
        "deadline": 3.0,
    }
    tick = 0.0

    def sleep(seconds: float) -> None:
        nonlocal tick
        tick += seconds

    monkeypatch.setattr(run, "time", SimpleNamespace(monotonic=lambda: tick, sleep=sleep))
    pre_usage = {"total_tokens": 10, "cost_usd": 0}
    post_usage = {"total_tokens": 20, "cost_usd": 0.2}
    aif_rollup = {"total_tokens": 40, "cost_usd": 0.4}
    pf_rollup = {"total_tokens": 30, "cost_usd": 0.3}
    paths = ["tests/test_cli.py", "tests/nested/extra_test.py"]
    packed = {
        "status": "running" if case == "nonterminal" else "triaged",
        "git_writer": {
            "commit_sha": merge if case == "wrong_commit" else head,
            "ok": 1 if case == "nonbool_writer" else case != "failed",
            "skipped": case == "skipped",
            "dry_run": case == "dry_run",
            "committed_paths": {
                "bad_paths": paths[0],
                "empty_paths": [],
                "duplicate_paths": [paths[0], paths[0]],
                "unsafe_paths": ["tests/../test_cli.py"],
            }.get(case, paths),
        }
        if case != "bad_writer"
        else ["invalid"],
    }
    if case == "missing_status":
        del packed["status"]

    def detail(service: str, kind: str, identity: str) -> dict[str, Any]:
        assert (service, kind) == ("tfactory", "spec")
        assert identity in {"t1:build", "t1:verify"}
        pre = identity == "t1:build"
        usage = dict(pre_usage if pre else post_usage)
        if not pre:
            if case == "source_tokens":
                usage["total_tokens"] = 21
            if case == "source_cost":
                usage["cost_usd"] = 0.3
            if case == "source_components":
                usage.pop("total_tokens")
                usage.update(input_tokens=12, output_tokens=8)
        return {
            "id": identity,
            "spec_id": identity.split(":")[1],
            "project_id": "t1",
            "repo_node_id": "foreign" if pre and case == "foreign_repo" else "R1",
            "source_sha": (
                {"base_revision": base, "different_source": head}.get(case, source)
                if pre
                else source
                if case == "post_revision"
                else merge
            ),
            "status_json": ["invalid"]
            if pre and case == "bad_status"
            else {
                "usage": None if not pre and case == "unmeasured" else usage,
                **(packed if pre and writeback else {}),
            },
        }

    pre_receipt: dict[str, Any] = {
        "id": "pre-event",
        "correlation_key": "pf-1",
        "service": "tfactory",
        "task_id": "tf:t1/build",
        "status": "triaged",
        "usage": pre_usage,
        "time": "2026-11-28T10:02:00Z",
        "updated_at": "2026-11-28T10:00:00Z",
    }
    post_receipt: dict[str, Any] = {
        **pre_receipt,
        "id": "pre-event" if case == "same_event" else "post-event",
        "task_id": "other:verify" if case == "foreign_event" else "verify",
        "usage": None if case == "usage_free" else post_usage,
        "time": "2026-11-28T10:03:00Z",
    }
    if case == "foreign_bare_event":
        post_receipt["project_id"] = "other"
    if case == "naive_event_time":
        post_receipt["time"] = "2026-11-28T10:03:00"
    calls: list[float] = []

    def workitem(key: str) -> dict[str, Any]:
        nonlocal tick
        assert key == "pf-1"
        calls.append(tick)
        assert tick < scope["deadline"]
        timeline = [] if case == "missing_pre" else [pre_receipt]
        if case == "after_deadline" and tick == 2:
            tick = scope["deadline"]
            timeline.append(post_receipt)
        if case not in {"missing", "after_deadline"} and (case != "late" or tick >= 1):
            timeline.append(post_receipt)
        if case == "idless_event":
            timeline.append({**post_receipt, "id": None, "time": "2026-11-28T10:05:00Z"})
        if case == "malformed_event_time":
            timeline.append({**post_receipt, "id": "invalid-time", "time": "invalid"})
        timeline.extend(
            [
                {
                    **pre_receipt,
                    "id": "older",
                    "time": "2026-11-28T10:01:00Z",
                    "usage": None if case == "missing_pre" else post_usage,
                },
                {**pre_receipt, "id": "worker", "phase": "worker", "time": "2026-11-28T10:04:00Z"},
                {
                    **post_receipt,
                    "id": "active",
                    "status": "running",
                    "time": "2026-11-28T10:04:00Z",
                },
                {**post_receipt, "id": "other-key", "correlation_key": "pf-other"},
            ]
        )
        return {
            "correlation_key": key,
            "timeline": timeline,
            "aifactory": {"usage": aif_rollup},
            "pfactory": {"usage": pf_rollup},
            "tfactory": {"usage": post_usage},
        }

    def list_specs(project: str) -> list[dict[str, str]]:
        assert project == "t1"
        rows = [
            {"spec_id": "unrelated", "project_id": "t1", "correlation_key": "pf-1"},
            {
                "spec_id": "build",
                "project_id": "t1",
                "correlation_key": "pf-other" if case == "foreign_key" else "pf-1",
            },
            {"spec_id": "verify", "project_id": "t1", "correlation_key": "pf-1"},
        ]
        if case == "duplicate_pre_merge":
            rows.append(rows[1])
        return rows

    def token_totals() -> dict[str, Any]:
        return {
            "by_work_item": [
                {"correlation_key": "other", "total_tokens": 100, "cost_usd": 0.9},
                {
                    "correlation_key": "pf-1",
                    "total_tokens": 80 if missing else (101 if case == "total_tokens" else 100),
                    "cost_usd": 0.7 if missing else (1.2 if case == "total_cost" else 0.9),
                },
            ]
        }

    def ancestor(full_name: str, ancestor_sha: str, head_sha: str) -> bool:
        if (ancestor_sha, head_sha) == (base, source):
            return full_name == repo and case != "outside_pr"
        assert not writeback
        assert (full_name, ancestor_sha, head_sha) == (repo, source, head)
        return case != "pre_revision"

    commit_calls = []

    def commit_read(method: str, path: str) -> dict[str, Any]:
        commit_calls.append(path)
        assert (method, path) == ("GET", f"/repos/{repo}/commits/{head}?per_page=100")
        files = [{"filename": name, "status": "added"} for name in reversed(paths)]
        files[0]["filename"] = {
            "duplicate_files": paths[0],
            "unmatched_paths": "tests/test_unrelated.py",
            "source_edit": "wordfreq/test_cli.py",
            "workflow_edit": ".github/workflows/tests.yml",
        }.get(case, files[0]["filename"])
        if case in {"modified", "removed"}:
            files[0]["status"] = case
        return {
            "sha": head,
            "parents": {
                "wrong_parent": [{"sha": merge}],
                "extra_parent": [{"sha": source}, {"sha": merge}],
                "bad_parent": [source],
            }.get(case, [{"sha": source}]),
            "files": {
                "empty_files": [],
                "bad_file": [paths[0]],
                "bad_filename": [{"status": "added", "filename": 123}],
            }.get(case, files),
        }

    qa_revision = {
        "unreviewed": merge,
        "bad_qa_sha": source.upper(),
    }.get(case, source if writeback else head)
    qa = {
        "status": "rejected" if case == "unapproved" else "approved",
        "reviewed_head": qa_revision,
    }

    def task_usage(task_id: str) -> dict[str, Any]:
        assert task_id == "a1:build"
        return {
            **aif_rollup,
            "total_tokens": None if case == "aif_cost_only" else aif_rollup["total_tokens"],
            "cost_usd": 0.6 if case == "aif_cost" else aif_rollup["cost_usd"],
            "qaEvidence": {"bad_qa": [qa], "missing_qa": None}.get(case, qa),
        }

    def read_with_outage(name: str, read_value: Callable[[], Any]) -> Any:
        nonlocal tick
        if name == read:
            if mode == "exhaust" or (mode == "recover" and tick == 0):
                raise services.CFactoryReadUnavailableError("cfactory HTTP 503")
            if mode == "absent":
                return None
            if mode == "late":
                value = read_value()
                tick = scope["deadline"]
                return value
        return read_value()

    poll_times = []

    def poll(*, check_deadline):
        assert not check_deadline
        poll_times.append(tick)
        try:
            snapshot = read_with_outage("work_item", lambda: workitem("pf-1"))
        except services.CFactoryReadUnavailableError:
            return PilotObservation({}, workitem_status="unavailable")
        return PilotObservation(
            {}, workitem_status="missing" if snapshot is None else "available", workitem=snapshot
        )

    pilot = None
    if paired:
        pilot = {
            "workitem_observed": {
                "correlation_key": "pf-1",
                "timeline": [pre_receipt, post_receipt],
            }
        }
        scope["budget_poll"] = poll
    client = SimpleNamespace(
        usage=task_usage,
        tf_runs=list_specs,
        read_resource=detail,
        workitem=(lambda _: pytest.fail("X read the work item twice")) if paired else workitem,
        timeline=lambda key, **_kwargs: read_with_outage(
            "timeline", lambda: {"correlation_key": key, "events": [pre_receipt, post_receipt]}
        ),
        anomalies=lambda **_kwargs: read_with_outage("anomalies", list),
        tokens=lambda **_kwargs: read_with_outage("token_totals", token_totals),
    )
    registered: dict[str, dict[str, Any]] = {}

    def register(
        kind: str, service: str, repo_node: str, read: Callable[[], dict[str, Any]]
    ) -> None:
        assert (kind, service, repo_node) == ("spec", "tfactory", "R1")
        record = read()
        registered[record["id"]] = record

    guard = SimpleNamespace(
        check=lambda *_: {"repo_node_id": "R1"},
        create_resource=register,
        registry=SimpleNamespace(
            find=lambda service, kind, _: (
                {"full_name": repo} if (service, kind) == ("github", "repo") else None
            )
        ),
    )
    github_client = github.GitHub()
    monkeypatch.setattr(github_client, "is_ancestor", ancestor)
    monkeypatch.setattr(github_client, "request", commit_read)
    observed = run.observe_p1_x(
        cast(services.Services, client),
        github_client,
        cast(Guard, guard),
        scope,
        pilot=pilot,
    )
    if paired:
        assert len(calls) <= len(poll_times)
        assert len(calls) == (
            0
            if read == "work_item" and mode in {"absent", "exhaust"}
            else len(poll_times) - 1
            if read == "work_item" and mode == "recover"
            else len(poll_times)
        )
        assert observed["unavailable_reads"] == ([read] if mode == "exhaust" else [])
        assert observed["missing_reads"] == ([read] if mode == "absent" else [])
        assert observed["late_evidence"] is (mode == "late")
        if mode in {"absent", "exhaust"}:
            assert poll_times == [0, 1, 2]
            message = "unavailable" if mode == "exhaust" else "evidence missing"
            with pytest.raises(AssertionError, match=message):
                validate("X", {}, "P1", observed)
        elif mode == "late":
            assert poll_times == [0]
            assert pilot is not None and "workitem_reconciled" not in pilot
            with pytest.raises(AssertionError, match="evidence arrived after deadline"):
                validate("X", {}, "P1", observed)
        elif mode == "recover":
            assert poll_times == [0, 1]
            validate("X", {}, "P1", observed)
    assert observed["missing_receipts"] == missing
    assert observed["receipt_scope_errors"] == scope_errors
    assert len(commit_calls) == int(
        writeback
        and (
            "pre_merge" not in scope_errors
            or case
            in {
                "wrong_parent",
                "extra_parent",
                "bad_parent",
                "empty_files",
                "bad_file",
                "bad_filename",
                "duplicate_files",
                "unmatched_paths",
                "source_edit",
                "workflow_edit",
                "modified",
                "removed",
            }
        )
    )
    assert observed["reviewed_head"] == head
    assert observed["qa_reviewed_sha"] == (
        None if case in {"missing_qa", "bad_qa", "bad_qa_sha", "unapproved"} else qa_revision
    )
    assert observed["writeback_verified"] is (writeback and "pre_merge" not in scope_errors)
    assert ("t1:build" in registered) == (
        "pre_merge" not in scope_errors and "distinct_specs" not in scope_errors
    )
    assert observed["usage_mismatches"] == mismatches
    assert observed["cost_reconciled"] is (
        not (missing or mismatches or scope_errors or mode in {"absent", "exhaust", "late"})
    )
    if case == "late":
        assert calls == [0, 1]
    if case in {"missing_pre", "missing", "after_deadline"}:
        assert calls == [0, 1, 2]
        assert tick == scope["deadline"]
        with pytest.raises(AssertionError, match="receipts missing"):
            validate("X", {}, "P1", {**observed, "cost_reconciled": True})
    if writeback and case == "source_tokens":
        with pytest.raises(AssertionError, match="usage amounts differ"):
            validate("X", {}, "P1", {**observed, "cost_reconciled": True})
    if case in {"both", "late"} and mode not in {"absent", "exhaust", "late"}:
        validate(
            "X",
            {},
            "P1",
            {
                **observed,
                "events_ordered": True,
                "registry_filtered": True,
                "no_card_anomaly": True,
            },
        )
        assert observed["correlation_key"] == "pf-1"
        assert observed["work_item_expected_tokens"] == observed["work_item_observed_tokens"] == 100
        assert observed["work_item_expected_cost_usd"] == pytest.approx(0.9)
        assert observed["work_item_observed_cost_usd"] == pytest.approx(0.9)
        assert observed["tf_receipts"]["pre_merge"] == {
            "spec_id": "t1:build",
            "source_sha": source,
            "event_id": "pre-event",
            "source_tokens": 10,
            "source_cost_usd": 0,
            "receipt_tokens": 10,
            "receipt_cost_usd": 0,
        }
        assert observed["tf_receipts"]["post_merge"]["event_id"] == "post-event"


def test_paired_x_reports_reads_skipped_at_deadline(monkeypatch):
    times = iter((0, 0, 0, 0, 2))
    monkeypatch.setattr(time, "monotonic", lambda: next(times, 2))
    key = "pf-1"
    item = {"correlation_key": key, "timeline": []}
    scope = {
        "deadline": 2,
        "budget_poll": lambda **_: PilotObservation({}, workitem_status="available", workitem=item),
    }
    client = SimpleNamespace(
        timeline=lambda *_args, **_kwargs: {
            "correlation_key": key,
            "events": [{"updated_at": "2026-11-30T00:00:00Z"}],
        },
        anomalies=lambda **_: pytest.fail("started anomaly read at the deadline"),
        tokens=lambda **_: pytest.fail("started token read at the deadline"),
    )
    _, _, totals, diagnostics = run.paired_x_reads(
        cast(services.Services, client), scope, key, {}, []
    )
    assert totals is None
    assert diagnostics["missing_reads"] == ["anomalies", "token_totals"]
    assert diagnostics["unavailable_reads"] == []
    assert diagnostics["late_evidence"] is False


def test_acceptance_pilot_dry_run_selects_four_cli_arms(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(socket.socket, "connect", lambda *_: pytest.fail("network call"))
    monkeypatch.setattr(acceptance.Design, "invoke", lambda *_: pytest.fail("designer call"))
    assert (
        run.main(
            [
                "--slice",
                "acceptance-pilot",
                "--dry-run",
                "--evidence-root",
                str(tmp_path),
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert output.count(": S1") == 4 and "$60" in output
    assert output.count("freeze independent acceptance design") == 2
    rows = json.loads(next(tmp_path.glob("*/run.meta.json")).read_text())["journeys"]
    assert [(row["project"], row["surface"], row["pilot"]["arm"]) for row in rows] == [
        ("P1", "cli", "current"),
        ("P1", "cli", "pilot"),
        ("P5", "cli", "current"),
        ("P5", "cli", "pilot"),
    ]


def test_live_acceptance_requires_designer_before_preflight(monkeypatch, capsys):
    monkeypatch.setattr(run, "run_live", lambda *_: pytest.fail("preflight"))
    with pytest.raises(SystemExit):
        run.main(
            [
                "--slice",
                "acceptance-pilot",
                "--live",
                "--designer-provider",
                "claude",
                "--designer-billing-mode",
                "metered",
            ]
        )
    assert "--designer-checkout and --designer-python" in capsys.readouterr().err


@pytest.mark.parametrize("entry_point", ["--designer-preflight", "--live"])
@pytest.mark.parametrize("billing_flags", [[], ["--designer-billing-mode", "subscription"]])
@pytest.mark.parametrize("provider", [None, "claude", "codex", "agy"])
def test_unverified_subscription_refuses_before_remote_or_profile_access(
    provider, billing_flags, entry_point, monkeypatch, capsys
):
    for name in ("pinned_designer", "run_live", "Registry", "GitHub", "Services"):
        monkeypatch.setattr(run, name, lambda *_, **__: pytest.fail("unexpected access"))
    provider_flags = ["--designer-provider", provider] if provider else []
    with pytest.raises(SystemExit) as stopped:
        run.main(["--slice", "acceptance-pilot", entry_point, *provider_flags, *billing_flags])
    assert stopped.value.code == 1
    assert f"{provider or 'claude'} subscription designer unavailable" in capsys.readouterr().err


@pytest.mark.parametrize("entry_point", ["--designer-preflight", "--live"])
@pytest.mark.parametrize("provider", [None, "codex", "agy"])
def test_metered_requires_explicit_claude(provider, entry_point, capsys):
    provider_flags = ["--designer-provider", provider] if provider else []
    with pytest.raises(SystemExit) as stopped:
        run.main(
            [
                "--slice",
                "acceptance-pilot",
                entry_point,
                "--designer-billing-mode",
                "metered",
                *provider_flags,
            ]
        )
    assert stopped.value.code == 1
    assert "only Claude supports the metered designer route" in capsys.readouterr().err


@pytest.fixture
def designer_preflight_case(tmp_path, monkeypatch):
    designer_file = tmp_path / "apps/backend/agents/acceptance_design.py"
    designer_file.parent.mkdir(parents=True)
    designer_file.write_text('DESIGNER_AUTH_CONTRACT = "console_api_key_v1"\n')
    monkeypatch.setattr(acceptance, "git", lambda *_: designer_file.read_bytes())
    harness_sha, designer_sha = "a" * 40, "b" * 40
    monkeypatch.setattr(
        acceptance, "clean_revision", lambda path: designer_sha if path == tmp_path else harness_sha
    )
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-designer-key")
    budgets = []
    calls = []
    releases = []
    result: dict[str, Any] = {"usage": {"cost_usd": 0.25}, "model": "claude-sonnet-4-6"}

    def observe_budget(guard, cap):
        budget = Budget(guard, cap)
        budgets.append(budget)
        return budget

    release = Budget.release

    def observe_release(budget, lane, cost):
        releases.append(cost)
        release(budget, lane, cost)

    def invoke(_designer, inputs, timeout):
        calls.append(inputs)
        assert timeout > 0
        assert inputs["max_budget_usd"] == budgets[0].reserved
        if "error" in result:
            raise result["error"]
        (criterion,) = acceptance.criteria_in(inputs["spec_text"])
        return acceptance.validate_design(
            {
                **result,
                "base_sha": inputs["base_sha"],
                "criteria": [
                    {"ac_id": "AC-1", "text": criterion, "test_ids": ["test_add.py::test_add"]}
                ],
                "files": {
                    "test_add.py": "def test_add():\n    import addition\n"
                    "    assert addition.add(2, 3) == 5\n"
                },
                "contradictions": [],
                "provider": "claude",
                "elapsed_seconds": 0.5,
            },
            inputs,
        )

    monkeypatch.setattr(run, "Budget", observe_budget)
    monkeypatch.setattr(Budget, "release", observe_release)
    monkeypatch.setattr(acceptance.Design, "invoke", invoke)
    monkeypatch.setattr(socket.socket, "connect", lambda *_: pytest.fail("network call"))
    return SimpleNamespace(
        budgets=budgets,
        calls=calls,
        releases=releases,
        result=result,
        checkout=tmp_path,
        python=Path(sys.executable),
        pins={"harness_revision": harness_sha, "designer_revision": designer_sha},
        path=tmp_path / "campaign/designer-preflight.json",
        flags=[
            "--slice",
            "acceptance-pilot",
            "--designer-checkout",
            str(tmp_path),
            "--designer-python",
            sys.executable,
            "--designer-provider",
            "claude",
            "--designer-billing-mode",
            "metered",
            "--campaign",
            "campaign",
            "--evidence-root",
            str(tmp_path),
        ],
    )


def test_designer_only_preflight_uses_no_remote_clients(designer_preflight_case, monkeypatch):
    case = designer_preflight_case
    for name in ("GitHub", "Services", "run_live", "build"):
        monkeypatch.setattr(run, name, lambda *_, **__: pytest.fail("service use"))
    assert run.main([*case.flags, "--designer-preflight", "--cap-usd", "0.25"]) == 0
    assert [row["max_budget_usd"] for row in case.calls] == [0.25]
    assert case.releases == [0.25] and case.budgets[0].spent == 0.25
    fixture = {key: case.calls[0][key] for key in ("files", "spec_text")}
    assert (
        case.calls[0]["base_sha"]
        == acceptance.digest(json.dumps(fixture, sort_keys=True).encode())[:40]
    )
    assert case.calls[0]["base_sha"] == acceptance.preflight_inputs(1)["base_sha"]
    assert json.loads(case.path.read_text()) == {
        "harness_revision": "a" * 40,
        "designer_revision": "b" * 40,
        "status": "passed",
        "billing_mode": "metered",
        "provider": "claude",
        "model": "claude-sonnet-4-6",
        "elapsed_seconds": 0.5,
        "usage": {},
        "cost_usd": 0.25,
    }
    assert list(case.path.parent.iterdir()) == [case.path]


def test_preflight_refuses_oauth_only_checkout(designer_preflight_case, monkeypatch, capsys):
    case = designer_preflight_case
    monkeypatch.setattr(
        acceptance, "git", lambda *_: b'# DESIGNER_AUTH_CONTRACT = "console_api_key_v1"'
    )
    with pytest.raises(SystemExit) as stopped:
        run.main([*case.flags, "--designer-preflight"])
    assert stopped.value.code == 1
    assert not case.calls and not case.budgets
    assert "lacks the Console-key contract" in capsys.readouterr().err


def test_preflight_refuses_unpublished_console_checkout(
    designer_preflight_case, monkeypatch, capsys
):
    case = designer_preflight_case

    def git(_checkout, command, *_args):
        if command == "merge-base":
            raise RuntimeError("git read failed")
        return b'DESIGNER_AUTH_CONTRACT = "console_api_key_v1"'

    monkeypatch.setattr(acceptance, "git", git)
    with pytest.raises(SystemExit) as stopped:
        run.main([*case.flags, "--designer-preflight"])
    assert stopped.value.code == 1
    assert not case.calls and not case.budgets
    assert "not published on origin/dev" in capsys.readouterr().err


@pytest.mark.parametrize("other_mode", ["--live", "--dry-run"])
def test_designer_only_preflight_is_exclusive(designer_preflight_case, other_mode):
    case = designer_preflight_case
    with pytest.raises(SystemExit) as failure:
        run.main([*case.flags, "--designer-preflight", other_mode])
    assert failure.value.code == 2 and not case.calls


@pytest.mark.parametrize(
    ("updates", "cap", "cost", "served", "message"),
    [
        (
            {"error": RuntimeError("raw diagnostics fake-oauth-secret")},
            2,
            None,
            False,
            "did not complete",
        ),
        (
            {"error": acceptance.DesignerLaunchError("acceptance designer did not complete")},
            2,
            None,
            False,
            "acceptance designer did not complete",
        ),
        ({"error": acceptance.InvalidDesignBundleError(0.2)}, 2, 0.2, False, "invalid bundle"),
        ({"usage": {}}, 2, None, True, "no measured cost"),
        ({"usage": {"cost_usd": 1.25}}, 2, 1.25, True, "exceeded its budget"),
        ({"model": "claude-fake-designer-key"}, 2, 0.25, False, "no valid served identity"),
        ({}, 0.25, 0.25, True, "no journey allocation"),
    ],
)
def test_failed_live_preflight_blocks_dispatch(  # noqa: PLR0913
    designer_preflight_case, monkeypatch, capsys, updates, cap, cost, served, message
):
    case = designer_preflight_case
    case.result.update(updates)
    monkeypatch.setattr(github.GitHub, "read_repo", lambda *_: pytest.fail("repo read"))
    monkeypatch.setattr(services.Services, "_request", lambda *_: pytest.fail("service request"))
    monkeypatch.setattr(run, "build", lambda *_: pytest.fail("journey setup"))
    with pytest.raises(SystemExit) as failure:
        run.main([*case.flags, "--live", "--cap-usd", str(cap)])
    assert failure.value.code == 1 and len(case.calls) == 1
    err = capsys.readouterr().err
    assert message in err and "raw diagnostics" not in err and "fake-designer-key" not in err
    budget = case.budgets[0]
    assert budget.reserved == (min(1, cap) if cost is None else 0)
    assert budget.spent == (cost or 0)
    assert case.releases == ([] if cost is None else [cost])
    data = json.loads(case.path.read_text())
    elapsed = data.pop("elapsed_seconds")
    assert elapsed >= 0
    if served:
        assert elapsed == 0.5
    if cap != cost:
        stage = data.pop("failure_stage")
        category = data.pop("failure_category")
        assert (stage, category) == {
            "did not complete": ("launcher", "unclassified"),
            "invalid bundle": ("validation", "invalid_bundle"),
            "no measured cost": ("validation", "missing_evidence"),
            "exceeded its budget": ("budget", "budget"),
            "no valid served identity": ("validation", "missing_evidence"),
        }[message.removeprefix("acceptance designer ")]
    assert data == {
        "harness_revision": "a" * 40,
        "designer_revision": "b" * 40,
        "status": "passed" if cap == cost else "failed",
        "billing_mode": "metered",
        **({"usage": {}} if cap == cost else {}),
        **({"cost_usd": cost} if cost is not None else {}),
        **({"provider": "claude", "model": "claude-sonnet-4-6"} if served else {}),
    }
    assert list(case.path.parent.iterdir()) == [case.path]


def test_preflight_refuses_exhausted_budget_before_invocation(designer_preflight_case):
    case = designer_preflight_case
    budget = Budget(_fake_guard(), 1)
    budget.reserve("existing", 1)
    designer = acceptance.Design(case.checkout, case.python, case.pins["designer_revision"])
    with pytest.raises(run.DesignerPreflightError, match="budget unavailable"):
        run.designer_preflight(designer, case.pins, budget, case.path.parent)
    assert not case.calls and not case.releases and budget.reserved == 1


def test_successful_live_preflight_debits_before_all_four_arms(
    designer_preflight_case, monkeypatch
):
    case = designer_preflight_case
    seen = []

    def auth_read(*_):
        assert case.releases == [0.25]
        return {}

    def run_arm(journey, built, budget, _name, **_):
        assert isinstance(built[0], acceptance.Design) and built[1] is None
        assert budget is case.budgets[0] and budget.spent == 0.25 and not budget.reserved
        seen.append(journey)
        return {}

    monkeypatch.setattr(services.Services, "_request", auth_read)
    monkeypatch.setattr(run, "build", lambda _, __, ops, ___: [ops.designer, ops._design])

    monkeypatch.setattr(Journey, "run", run_arm)
    monkeypatch.setattr(run, "pilot_fields", lambda *_: {})
    runs = run.selected([], "acceptance-pilot")
    rows = run.run_live(
        runs,
        "campaign",
        case.checkout,
        2,
        designer_checkout=case.checkout,
        designer_python=case.python,
        designer_provider="claude",
        designer_billing_mode="metered",
    )
    assert seen == runs and len(case.calls) == 1
    assert [row["status"] for row in rows] == ["passed"] * 4


@pytest.mark.parametrize(
    ("arm", "early_stop", "order"),
    [
        ("current", False, ["pin", "submit"]),
        ("pilot", False, ["pin", ("design", 0.5), "submit"]),
        ("pilot", True, ["pin"]),
    ],
)
def test_pilot_freezes_before_combined_submit(arm, early_stop, order, tmp_path, monkeypatch):
    calls: list[str | tuple[str, float]] = []
    journey = Journey("P5", "cli", "Claude", 1, arm=arm)
    fake_github = SimpleNamespace(
        create_repo=lambda name: {"node_id": "R1", "full_name": f"olafkfreund/{name}"},
        set_topics=lambda *_: None,
        push_starter=lambda *_: None,
        protect_main=lambda *_: None,
        create_issue=lambda *_: {"number": 1},
    )
    fake_services = SimpleNamespace(
        read_resource=lambda _service, kind, identity: {
            "key" if kind == "card" else "id": identity
        },
        enable_pr_endgame=lambda *_: None,
        register_cf_repository=lambda *_: {"id": 7},
        create_card=lambda *_: {"key": tmp_path.name},
        rejected_session=lambda *_: {"id": "rejected"} if early_stop else None,
    )
    guard = _fake_guard()
    ops = stages.LiveOperations(
        journey,
        guard,
        cast(services.Services, fake_services),
        cast(github.GitHub, fake_github),
        tmp_path,
    )
    monkeypatch.setattr(ops, "onboard", lambda *_: {"id": "project"})
    monkeypatch.setattr(ops, "pin_fixture", lambda: calls.append("pin"))
    monkeypatch.setattr(ops, "design", lambda _, budget: calls.append(("design", budget)))

    def submit(*_args: object) -> dict[str, str]:
        calls.append("submit")
        return {"session_id": "s1", "correlation_key": "pf-s1"}

    monkeypatch.setattr(ops, "submit", submit)
    built = stages.build(journey, guard, ops, tmp_path.name)
    built["S1"](999, lambda *_: None)
    result = built["S2"](999, lambda **kwargs: 0.5 if kwargs.get("design_budget") else None)
    assert calls == order
    assert ops._correlation_key is None
    if early_stop:
        assert result == {"session_id": "rejected", "outcome": "rejected"}
        assert ops.pilot["design"]["status"] == "not_run"


@pytest.mark.parametrize("tokens", [0, 11, None, True])
def test_monitor_tracks_subscription_usage_without_cost(tokens, tmp_path, monkeypatch):
    ops = stages.LiveOperations(
        Journey("P1", "cli", "Claude", 1, arm="pilot"),
        _fake_guard(),
        cast(Any, None),
        cast(Any, None),
        tmp_path,
    )
    monkeypatch.setattr(ops, "_aif_source", lambda *_: False)
    monkeypatch.setattr(ops, "_discover_tf", lambda *_: False)
    ops.pilot["design"] = {
        "status": "completed",
        "billing_mode": "subscription",
        "usage": {"cost_usd": 0.2, "total_tokens": tokens},
    }
    observed = ops.monitor(set())
    assert observed.costs == {}
    assert observed.usage_complete is (type(tokens) is int)


@pytest.mark.parametrize(
    ("outcome", "charge", "message"),
    [
        ("invalid", 0.05, "invalid bundle"),
        ("unknown", None, "no measured cost"),
        ("overrun", 0.2, "exceeded its budget reservation"),
    ],
)
def test_metered_journey_design_accounts_once_before_submit(
    outcome, charge, message, tmp_path, monkeypatch
):
    from scripts.e2e.cost import PilotObservation  # noqa: PLC0415

    journey = Journey("P1", "cli", "Claude", 1, arm="pilot")
    guard = _fake_guard()
    ops = stages.LiveOperations(journey, guard, cast(Any, None), cast(Any, None), tmp_path)
    monkeypatch.setattr(ops, "_aif_source", lambda *_: False)
    monkeypatch.setattr(ops, "_discover_tf", lambda *_: False)
    ops._design_inputs = {}

    def fake_design(inputs, _timeout):
        assert inputs["max_budget_usd"] == pytest.approx(0.15)
        if outcome == "invalid":
            raise acceptance.InvalidDesignBundleError(charge)
        return {"usage": {"cost_usd": charge} if charge is not None else None}

    ops.designer = cast(acceptance.Design, SimpleNamespace(invoke=fake_design))

    def monitor(active, *, read_workitem):
        observed = ops.monitor(active, read_workitem=read_workitem)
        return PilotObservation(
            {"prior": 0.6, **observed.costs}, usage_complete=observed.usage_complete
        )

    def s2(deadline, poll):
        ops.design(deadline, poll(design_budget=True))
        pytest.fail("submit after failed design")

    budget = Budget(guard, 0.75)
    stages_by_name: dict[str, stages.Stage] = {
        "S1": lambda *_: {
            "registered": True,
            "branch_protection": True,
            "cards": 1,
            "projects": dict.fromkeys(("pfactory", "aifactory", "tfactory"), 1),
        },
        "S2": s2,
    }
    with pytest.raises(ValueError, match=message):
        journey.run(stages_by_name, budget, "lane", readback=lambda _, row: row, monitor=monitor)
    kept = charge is None
    assert budget.reserved == (0.75 if kept else 0)
    assert budget.spent == pytest.approx(0 if kept else 0.6 + (charge or 0))


def test_p5_requires_a_typed_confirmed_stop_and_skips_later_stages():
    from scripts.e2e.cost import Budget, StopUnconfirmedError  # noqa: PLC0415

    journey = Journey("P5", "cli", "Claude", 1, arm="pilot")
    s1 = {
        "registered": True,
        "branch_protection": True,
        "cards": 1,
        "projects": dict.fromkeys(("pfactory", "aifactory", "tfactory"), 1),
    }
    generic = {"needs_you": True, "review_findings": 4}
    row: dict[str, Any] = {
        "status": "rejected",
        "review": {
            "readiness": {
                "results": [
                    {
                        "check_id": "criteria-self-consistent",
                        "status": "fail",
                        "evidence": {
                            "contradictions": [{"criterion": "AC#3", "relation_from": "AC#2"}]
                        },
                    }
                ]
            }
        },
    }
    finding = services.Services.contradiction("S2", row)
    assert finding is not None
    processed = {**row, "status": "processed"}
    assert services.Services.contradiction("S2", processed) is None
    row["review"]["readiness"]["results"][0]["hard"] = True
    assert services.Services.contradiction("S2", processed) == finding
    assert finding["criterion_ids"] == ["AC-2", "AC-3"]
    stages_by_name: dict[str, stages.Stage] = {
        "S1": lambda *_: s1,
        "S2": lambda *_: generic,
        "S3": lambda *_: pytest.fail("dispatched after P5 stop"),
    }
    with pytest.raises(AssertionError, match="without an independently confirmed contradiction"):
        journey.run(stages_by_name, Budget(_fake_guard()), "rejected", readback=lambda _, row: row)
    result = journey.run(
        stages_by_name,
        Budget(_fake_guard()),
        "confirmed",
        readback=lambda stage, row: (
            row if stage == "S1" else {**row, "contradiction": finding, "no_merge": True}
        ),
    )
    saw_stop = False

    def read_stop(stage, row):
        nonlocal saw_stop
        saw_stop = stage == "S2"
        return {**row, "contradiction": finding, "no_merge": True} if saw_stop else row

    with pytest.raises(StopUnconfirmedError, match="P5 stop") as failure:
        journey.run(
            stages_by_name,
            Budget(_fake_guard()),
            "temporarily_unconfirmed",
            readback=read_stop,
            monitor=lambda _, *, read_workitem: PilotObservation(
                {}, unresolved=saw_stop and read_workitem
            ),
        )
    assert vars(failure.value)["e2e_stop_unconfirmed"] is True

    assert result["stop_stage"] == "S2" and result["expected_stop"]
    assert {result["stage_results"][stage]["status"] for stage in ("S3", "S4", "S5", "X")} == {
        "not_run",
    }


def test_pilot_cost_snapshots_deduplicate_events_and_producer_totals(tmp_path):
    from scripts.e2e.cost import CumulativeUsage  # noqa: PLC0415

    ops = stages.LiveOperations(
        Journey("P1", "cli", "Claude", 1, arm="pilot"),
        _fake_guard(),
        cast(services.Services, None),
        cast(github.GitHub, None),
        tmp_path,
    )
    ops._correlation_key = "exact-key"

    def event(
        task: str, cost: float, *, key: str = "exact-key", phase: str = "test"
    ) -> dict[str, Any]:
        return {
            "task_id": task,
            "service": "tfactory",
            "correlation_key": key,
            "usage": {"cost_usd": cost},
            "phase": phase,
        }

    item = {
        "correlation_key": "exact-key",
        "tfactory": {"task_id": "tf:t/verify", "usage": {"cost_usd": 2.0}},
        "timeline": [
            event("t:handoff", 0.5),
            event("t:handoff", 1.0),
            event("t:handoff", 1.0),
            event("verify", 2.0),
            event("other:verify", 90),
            event("t:verify", 75, key="other"),
            event("t:verify", 30, phase="worker"),
        ],
    }
    costs = ops.observed_usage(item, "tfactory", {"t:handoff", "t:verify"})
    assert costs == {"cost_usd": 3}
    usage = CumulativeUsage()
    usage.observe({"aifactory": 4, "tfactory": costs["cost_usd"]})
    usage.observe({"aifactory": 6, "tfactory": 2, "design": 1})
    assert usage.total == 10


@pytest.mark.parametrize("safe_writeback", [True, False])
def test_paired_monitor_scopes_a_handoff_first_seen_after_writeback(tmp_path, safe_writeback):
    identity, source, head = "t:build", "a" * 40, "b" * 40
    path = "tests/test_wordfreq.py"
    repo = "olafkfreund/e2e-20261130-P1-1"
    registered = []
    scope = {
        ("aifactory", "project", "a"): {"repo_node_id": "R1"},
        ("aifactory", "task", "a:build"): {"repo_node_id": "R1"},
        ("tfactory", "project", "t"): {"repo_node_id": "R1"},
        ("github", "repo", "R1"): {"full_name": repo},
    }
    guard = SimpleNamespace(
        registry=SimpleNamespace(find=lambda *key: scope.get(key)),
        create_resource=lambda _kind, _service, _node, read: registered.append(read()["id"]),
    )
    detail = {
        "id": identity,
        "project_id": "t",
        "repo_node_id": "R1",
        "source_sha": source,
        "status_json": {
            "status": "triaged",
            "usage": {"cost_usd": 1.25},
            "git_writer": {
                "ok": True,
                "skipped": False,
                "dry_run": False,
                "commit_sha": head,
                "committed_paths": [path],
            },
        },
    }
    client = SimpleNamespace(
        tf_runs=lambda _: [{"spec_id": "build", "correlation_key": "key"}],
        read_resource=lambda *_: detail,
        usage=lambda _: {},
        workitem=lambda _, **_kwargs: None,
    )
    git = SimpleNamespace(
        pull_requests=lambda _: [{"head": {"sha": head, "repo": {"full_name": repo}}}],
        read_commit=lambda *_: {
            "parents": [{"sha": source}],
            "files": [{"filename": path, "status": "added" if safe_writeback else "modified"}],
        },
    )
    ops = stages.LiveOperations(
        Journey("P1", "cli", "Claude", 1, arm="current"),
        cast(Guard, guard),
        cast(services.Services, client),
        cast(github.GitHub, git),
        tmp_path,
    )
    ops.projects.update(aifactory="a", tfactory="t")
    ops._task_id = "a:build"
    ops._correlation_key = "key"
    active: set[Resource] = set()
    observed = ops.monitor(active)
    assert observed.costs == ({"tfactory:t:build": 1.25} if safe_writeback else {})
    assert observed.unresolved is not safe_writeback
    assert active == {("aifactory", "task", "a:build")}
    assert registered == ([identity] if safe_writeback else [])


@pytest.mark.parametrize("pf_cost", [0, 1])
def test_paired_monitor_keeps_scoped_spend_through_outage_and_recovery(tmp_path, pf_cost):  # noqa: PLR0915
    build = ("aifactory", "task", "a:build")
    handoff = ("tfactory", "spec", "t:build")
    verify = ("tfactory", "spec", "t:verify")
    registry = {
        ("aifactory", "project", "a"): {"repo_node_id": "R1"},
        build: {"repo_node_id": "R1", "unverified": True},
        ("tfactory", "project", "t"): {"repo_node_id": "R1"},
        ("github", "repo", "R1"): {"full_name": "owner/repo"},
    }
    aif_detail = {"id": build[2], "repo_node_id": "R1"}
    aif_usage: dict[str, Any] = {"totalCostUsd": 0, "totalTokens": 0, "turns": 0}
    tf_details: dict[str, dict[str, Any]] = {}
    tf_reads = []
    statuses: dict[str, dict[str, Any]] = {}
    relay = None

    def read_resource(service, kind, identity):
        if (service, kind) == build[:2]:
            return aif_detail
        tf_reads.append(identity)
        return tf_details[identity]

    def tf_runs(_):
        return [
            {"spec_id": identity.split(":")[1], "correlation_key": "key", "project_id": "t"}
            for identity in tf_details
        ]

    def workitem(key, *, paired):
        assert (key, paired) == ("key", True)
        if relay is None:
            raise services.CFactoryReadUnavailableError("cfactory HTTP 502")
        return relay

    guard = SimpleNamespace(
        registry=SimpleNamespace(find=lambda *key: registry.get(key)),
        create_resource=lambda *_: None,
    )
    client = SimpleNamespace(
        workitem=workitem,
        read_resource=read_resource,
        usage=lambda _: aif_usage,
        tf_runs=tf_runs,
    )
    ops = stages.LiveOperations(
        Journey("P1", "cli", "Claude", 1, arm="pilot"),
        cast(Guard, guard),
        cast(services.Services, client),
        cast(github.GitHub, None),
        tmp_path,
    )
    ops.projects.update(aifactory="a", tfactory="t")
    ops._task_id, ops._correlation_key = build[2], "key"
    ops.pilot.update(
        session_id="p",
        pf_usage={"cost_usd": pf_cost, "input_tokens": 0, "output_tokens": 0},
        pf_terminal=True,
        design={"status": "completed", "usage": {"cost_usd": 0, "total_tokens": 0}},
    )
    active: set[Resource] = set()
    first = ops.monitor(active)
    assert first.workitem_status == "unavailable"
    assert not first.unresolved and not first.usage_complete
    assert first.costs == {"pfactory:p": pf_cost}
    assert active == {build}

    ops.pilot["design"]["usage"] = {"cost_usd": 1}
    aif_usage["measured"] = True
    assert ops.monitor(active).usage_complete
    aif_usage.update(totalCostUsd=2, totalTokens=10)
    assert ops.monitor(active).costs[f"aifactory:{build[2]}"] == 2
    for invalid in (
        {"totalCostUsd": float("inf")},
        {"totalCostUsd": float("nan")},
        {"totalCostUsd": -1},
        {"totalCostUsd": True},
        {"totalCostUsd": 3, "task_id": "a:other"},
        {"totalCostUsd": 3, "totalTokens": -1},
        {},
    ):
        aif_usage.clear()
        aif_usage.update(invalid)
        sample = ops.monitor(active)
        assert not sample.unresolved and not sample.usage_complete
        assert sample.costs[f"aifactory:{build[2]}"] == 2

    aif_detail["repo_node_id"] = "other"
    assert ops.monitor(active).unresolved
    aif_detail["repo_node_id"] = "R1"
    aif_usage.update(totalCostUsd=2, totalTokens=10)
    ops._terminal_aif.add(build[2])
    ops._build_finished = True
    ops._build_head, ops._merge_sha = "a" * 40, "b" * 40
    ops._pending_tf[verify[2]] = ops._merge_sha
    ops._tf_dispatch_pending = True
    for resource, sha, status, amount in (
        (handoff, ops._build_head, "triaged", 2),
        (verify, ops._merge_sha, "running", 7),
    ):
        statuses[resource[2]] = {"status": status, "usage": {"cost_usd": amount}}
        tf_details[resource[2]] = {
            "id": resource[2],
            "project_id": "t",
            "repo_node_id": "R1",
            "source_sha": sha,
            "status_json": statuses[resource[2]],
        }

    def receipt(task_id: str, cost: float, **scope: str) -> dict[str, Any]:
        return {
            "service": "tfactory",
            "task_id": task_id,
            "correlation_key": "key",
            "status": "triaged",
            "usage": {"cost_usd": cost},
            **scope,
        }

    relay = {
        "correlation_key": "key",
        "timeline": [
            receipt("t:build", 5),
            receipt("t:verify", 3),
            receipt("verify", 99, project_id="other"),
            receipt("t:verify", 100, phase="worker_progress"),
            receipt("t:verify", 101, correlation_key="other"),
            receipt("t:verify", 102, repo_node_id="other"),
            receipt("t:verify", 103, source_sha="c" * 40),
        ],
    }
    sample = ops.monitor(active)
    assert sample.workitem_status == "available" and sample.usage_complete
    assert sample.costs == {
        "design": 1,
        "pfactory:p": pf_cost,
        "aifactory:a:build": 2,
        "tfactory:t:build": 5,
        "tfactory:t:verify": 7,
    }
    cached = relay
    relay = None
    del tf_details[handoff[2]]
    aif_usage.clear()
    tf_reads.clear()
    statuses[verify[2]]["usage"] = {"cost_usd": 0, "total_tokens": 0}
    outage = ops.monitor(active)
    assert outage.workitem_status == "unavailable" and outage.workitem is None
    assert not outage.unresolved and not outage.usage_complete
    assert outage.costs == sample.costs
    assert ops.pilot["workitem_observed"] is cached
    assert active == {verify}
    assert tf_reads == [verify[2]]

    statuses[verify[2]]["usage"]["measured"] = True
    assert ops.monitor(active).usage_complete
    tf_details[verify[2]]["source_sha"] = "c" * 40
    wrong_revision = ops.monitor(active)
    assert wrong_revision.unresolved and not wrong_revision.usage_complete
    tf_details[verify[2]]["source_sha"] = ops._merge_sha
    relay = {"correlation_key": "key", "timeline": [receipt("t:verify", 8)]}
    recovered = ops.monitor(active)
    assert recovered.workitem is relay
    assert recovered.usage_complete and not recovered.unresolved
    assert recovered.costs["tfactory:t:verify"] == 8
    assert ops.pilot["measured_subtotal_usd"] == 16 + pf_cost


def test_pilot_report_ingests_actual_runner_metadata_and_missing_terminal(tmp_path):
    ops = stages.LiveOperations(
        Journey("P1", "cli", "Claude", 1, arm="pilot"),
        _fake_guard(),
        cast(services.Services, None),
        cast(github.GitHub, None),
        tmp_path,
    )
    ops._correlation_key = "exact-key"
    ops._task_id = "a:build"
    ops._registered_tf = {"t:verify"}
    ops.pilot = {
        "session_id": "p1",
        "post_merge_spec": "t:verify",
        "hidden_green": True,
        "aif_usage": {"turns": 0, "totalTokens": 0, "totalCostUsd": 0},
        "workitem_observed": {
            "correlation_key": "exact-key",
            "timeline": [
                {
                    "correlation_key": "exact-key",
                    "service": "tfactory",
                    "task_id": "t:verify",
                    "status": "running",
                },
                {
                    "correlation_key": "other",
                    "service": "tfactory",
                    "task_id": "t:verify",
                    "status": "triaged",
                },
            ],
        },
        "verification": {
            "traceability": [
                {
                    "ac_id": "AC-1",
                    "tests": [],
                    "status": "not_run",
                    "val_level": "VAL-0",
                    "reason": "uncovered",
                }
            ],
        },
    }
    row: dict[str, Any] = {
        "project": "P1",
        "status": "passed",
        "stage_results": {"X": {"cost_reconciled": True}},
    }
    row.update(run.pilot_fields(ops, row, {}, 0.5, "card"))
    arm = pilot_summary([row])["pairs"]["P1"]["arms"]["pilot"]
    assert arm["uncovered_criteria"] == ["AC-1"]
    assert arm["observed_subtotal_reconciled"] is True
    assert not arm["usage_complete"] and not arm["terminal_events_present"]
    assert row["pilot"]["usage"]["aifactory"]["status"] == "missing"

    duplicate = {"event_id": "same-event", "receipt_cost_usd": 0.5, "receipt_tokens": 20}
    row["stage_results"]["X"] = {
        "cost_reconciled": False,
        "tf_receipts": {"pre_merge": duplicate, "post_merge": duplicate},
    }
    evidence = run.pilot_fields(ops, row, {}, 0.5, "card")
    assert evidence["pilot"]["usage"]["tfactory"]["status"] == "missing"


def test_paired_report_keeps_measured_subtotal_and_safe_outage_diagnostics():
    row = {
        "project": "P1",
        "status": "failed",
        "pilot": {
            "arm": "pilot",
            "usage": {"aifactory": {"status": "known", "cost_usd": 1.0}},
            "terminal_event": True,
            "usage_incomplete": True,
            "workitem_status": "unavailable",
            "measured_subtotal_usd": 3.25,
            "workitem_observed": {"credential": "ghp_secret"},
        },
        "stage_results": {
            "X": {
                "cost_reconciled": False,
                "unavailable_reads": ["work_item", {"credential": "ghp_secret"}],
                "missing_reads": ["token_totals", "ghp_secret"],
                "late_evidence": False,
                "raw_payload": {"secret": "Bearer secret"},
            }
        },
    }
    pair = pilot_summary([row])["pairs"]["P1"]
    arm = pair["arms"]["pilot"]
    assert arm["usage_incomplete"] is True and not arm["usage_complete"]
    assert arm["workitem_status"] == "unavailable"
    assert arm["measured_subtotal_usd"] == arm["observed_subtotal_usd"] == 3.25
    assert not arm["within_ceiling_claimable"]
    assert arm["unavailable_reads"] == ["work_item"]
    assert arm["missing_reads"] == ["token_totals"]
    assert pair["all_in_cost_comparison"] is None and not pair["within_ceiling_claimable"]
    assert "secret" not in json.dumps(pair)


def test_control_traceability_keeps_tfactory_criterion_ids():
    rows: list[dict[str, Any]] = [
        {
            "ac_id": "AC#2",
            "text": "Formatting",
            "status": "verified",
            "tests": [{"test_id": "format"}],
        },
        {"ac_id": "AC#3", "text": "Exit codes", "status": "flagged_only", "tests": []},
    ]
    trace = run.normal_traceability(rows)

    assert [(row["ac_id"], row["status"]) for row in trace] == [
        ("AC#2", "passed"),
        ("AC#3", "not_run"),
    ]
    assert trace[1]["reason"]


def test_p5_pfactory_red_team_blocks_conflicting_signatures():
    finding = {
        "source": "red-team",
        "blocking": True,
        "title": "Contradictory acceptance criteria",
        "detail": "The criteria assert both 'synchronous' and 'asynchronous'.",
    }
    row = {
        "status": "processed",
        "review": {
            "gates_passed": False,
            "lenses": [{"lens": "red-team", "findings": [finding]}],
            "readiness": {
                "results": [
                    {
                        "check_id": "no-blocking-findings",
                        "status": "fail",
                        "hard": True,
                        "evidence": {"blocking": ["Contradictory acceptance criteria"]},
                    }
                ]
            },
        },
    }

    contradiction = services.Services.contradiction("S2", row)
    assert contradiction is not None
    assert contradiction["criterion_ids"] == ["AC-4", "AC-5"]
    finding["blocking"] = False
    assert services.Services.contradiction("S2", row) is None


def test_pfactory_runtime_requires_the_scoped_session_key_after_emission() -> None:
    scope = {"task_id": "session-1", "repo_node_id": "R1", "correlation_key": "key"}
    runtime = [{"role": "planning", "status": "executed", "provider": "p", "model": "served"}]
    readback = {**scope, "id": "session-1", "session_id": "session-1", "runtime": runtime}
    assert len(run.scoped_runtime("pfactory", scope, readback, [])["planning"]) == 1
    del readback["correlation_key"]
    assert run.scoped_runtime("pfactory", scope, readback, [])["planning"] == []


@pytest.mark.parametrize("field", ["task_id", "repo_node_id", "correlation_key"])
def test_aif_runtime_discards_wrong_scope_in_each_source(field: str) -> None:
    scope = {"task_id": "a:build", "repo_node_id": "R1", "correlation_key": "key"}
    runtime = [{"role": "coding", "status": "executed", "provider": "p", "model": "served"}]
    readback = {**scope, "id": "a:build", "runtime": runtime}
    relay = {**scope, "service": "aifactory", "status": "done", "runtime": runtime}
    for source, detail, event in (
        ("relay", {**readback, field: "wrong"}, relay),
        ("readback", readback, {**relay, field: "wrong"}),
    ):
        rows = run.scoped_runtime("aifactory", scope, detail, [event])
        assert rows["coding"] == [
            {**scope, "source": source, "status": "executed", "provider": "p", "model": "served"}
        ]


@pytest.mark.parametrize(
    "field",
    ["task_id", "spec_id", "source_sha", "correlation_key", "repo_node_id", "project_id"],
)
def test_tf_runtime_discards_wrong_scope_in_each_source(field: str) -> None:
    scope = {
        "task_id": "t:pre",
        "repo_node_id": "R1",
        "correlation_key": "key",
        "source_sha": "a" * 40,
    }
    runtime = [{"role": "verification", "status": "executed", "provider": "p", "model": "served"}]
    readback = {**scope, "id": "t:pre", "spec_id": "pre", "project_id": "t"}
    relay = {**readback, "service": "tfactory", "status": "triaged", "runtime": runtime}
    for source, detail, event in (
        ("readback", {**readback, "status_json": {"runtime": runtime}}, {**relay, field: "wrong"}),
        ("relay", {**readback, "status_json": {field: "wrong", "runtime": runtime}}, relay),
    ):
        rows = run.scoped_runtime(
            "tfactory", scope, detail, [event], verification="verification_pre_merge"
        )
        assert rows["verification_pre_merge"] == [
            {**scope, "source": source, "status": "executed", "provider": "p", "model": "served"}
        ]
    wrong_readback = {**readback, "runtime": runtime, field: "wrong"}
    assert not run.scoped_runtime("tfactory", scope, wrong_readback, [])["verification"]


def test_pilot_runtime_keeps_verification_scopes_and_multiple_relay_observations(
    tmp_path: Path,
) -> None:
    ops = stages.LiveOperations(
        Journey("P1", "cli", "Claude", 1, arm="pilot"),
        _fake_guard(),
        cast(services.Services, None),
        cast(github.GitHub, None),
        tmp_path,
    )
    ops._correlation_key = "key"
    ops._tf_sources = {"t:pre": "a" * 40, "t:post": "b" * 40}
    ops.pilot.update(runtime_repo="R1", handoff_spec="t:pre", post_merge_spec="t:post")
    timeline = []
    for spec, model in (("t:pre", "before"), ("t:post", "after"), ("t:pre", "fallback")):
        timeline.append(
            {
                "service": "tfactory",
                "task_id": spec,
                "repo_node_id": "R1",
                "correlation_key": "key",
                "source_sha": ops._tf_sources[spec],
                "status": "triaged",
                "runtime": [
                    {"role": "verification", "status": "executed", "provider": "p", "model": model}
                ],
            }
        )
    item = {"correlation_key": "key", "timeline": timeline}
    ops.pilot["workitem_observed"] = item
    row = run.pilot_fields(ops, {"status": "passed"}, {}, 0.5, "card")
    roles = row["pilot"]["runtime_roles"]
    assert [row["model"] for row in roles["verification_pre_merge"]] == ["before", "fallback"]
    assert [row["model"] for row in roles["verification_post_merge"]] == ["after"]
    assert not run.pilot_runtime(ops, {}, {**item, "correlation_key": "wrong"})[
        "verification_pre_merge"
    ]
    ops.pilot["tf_runtime_readbacks"] = {
        "pre_merge": {"id": "t:pre", "correlation_key": "key", "source_sha": "c" * 40}
    }
    roles = run.pilot_runtime(ops, {}, item)
    assert not roles["verification_pre_merge"] and roles["verification_post_merge"]
    ops.pilot["post_merge_spec"] = "t:pre"
    roles = run.pilot_runtime(ops, {}, item)
    assert not roles["verification_pre_merge"] and not roles["verification_post_merge"]


def test_p5_uses_pre_emit_session_and_confirmed_stop_without_relay(tmp_path: Path) -> None:
    ops = stages.LiveOperations(
        Journey("P5", "cli", "Claude", 1, arm="pilot"),
        _fake_guard(),
        cast(services.Services, None),
        cast(github.GitHub, None),
        tmp_path,
    )
    session: dict[str, Any] = {
        "id": "session",
        "session_id": "session",
        "repo_node_id": "R1",
        "usage": {"provider": "legacy", "model": "legacy"},
    }
    ops.pilot.update(
        runtime_repo="R1",
        session_id="session",
        pf_runtime_readback=session,
        contradiction={"reason": "confirmed fixture contradiction"},
    )
    result = {"status": "passed", "stop_stage": "S2", "expected_stop": True}
    assert run.pilot_runtime(ops, result, {})["planning"] == []
    session["runtime"] = [
        {"role": "planning", "status": "executed", "provider": "p", "model": "served"},
        {"role": "plan_review", "status": "unrun"},
    ]
    roles = run.pilot_fields(ops, result, {}, 0.5, "card")["pilot"]["runtime_roles"]
    assert roles["planning"] == [
        {
            "repo_node_id": "R1",
            "task_id": "session",
            "source": "readback",
            "status": "executed",
            "provider": "p",
            "model": "served",
        }
    ]
    assert roles["plan_review"][0]["status"] == "unrun"
    assert roles["coding"] == [
        {"repo_node_id": "R1", "source": "confirmed_stop", "status": "unrun"}
    ]
    session.update(id="wrong", session_id="wrong")
    assert run.pilot_runtime(ops, result, {})["planning"] == []
