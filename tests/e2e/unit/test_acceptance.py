import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from scripts.e2e import acceptance
from scripts.e2e.evidence import safe_fields
from scripts.e2e.github import GitHub
from scripts.e2e.guard import Guard
from scripts.e2e.journey import Journey
from scripts.e2e.report import REQUIRED_PINS, pilot_summary
from scripts.e2e.run import scoped_runtime
from scripts.e2e.services import Services
from scripts.e2e.stages import FIXTURES, LiveOperations

BASE = "a" * 40
MERGE = "b" * 40
NODE = "test_independent.py::test_frequency"
SPEC = "## Verification\n\n- Count the words.\n- Preserve formatting.\n"
SOURCE = (
    "from wordfreq.cli import count_words\n\n"
    "def test_frequency():\n"
    "    assert count_words('DOG dog') == [('dog', 2)]\n"
)


@pytest.fixture
def request_data():
    return {"base_sha": BASE, "spec_text": SPEC, "files": {"wordfreq/cli.py": "base"}}


@pytest.fixture
def reply():
    return {
        "base_sha": BASE,
        "criteria": [
            {"ac_id": "AC-1", "text": "Count the words.", "test_ids": [NODE]},
            {
                "ac_id": "AC-2",
                "text": "Preserve formatting.",
                "test_ids": [],
                "reason": "uncovered",
            },
        ],
        "files": {"test_independent.py": SOURCE},
        "contradictions": [],
        "provider": "claude",
        "model": "claude-sonnet-4-6",
        "elapsed_seconds": 0.2,
        "usage": {"input_tokens": 10, "output_tokens": 5, "cost_usd": 0.01},
    }


@pytest.fixture
def fake_api_key(monkeypatch):
    fake_api_key_value = "fake-designer-key"
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", fake_api_key_value)
    return fake_api_key_value


@pytest.mark.usefixtures("fake_api_key")
def test_fake_designer_subprocess_protocol(tmp_path, monkeypatch, request_data, reply):
    module = tmp_path / "apps/backend/agents/acceptance_design.py"
    module.parent.mkdir(parents=True)
    request_data["max_budget_usd"] = 0.25
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "  ")
    monkeypatch.setenv("LANG", "C.UTF-8")
    monkeypatch.setenv("LC_TIME", "C")
    monkeypatch.setenv("SSL_CERT_FILE", "/fake/ca.pem")
    blocked = {
        "CLAUDE_CODE_OAUTH_TOKEN",
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_BASE_URL",
        "HTTPS_PROXY",
        "HOME",
        "XDG_CONFIG_HOME",
        "CLAUDE_CONFIG_DIR",
        "AWS_PROFILE",
        "NODE_OPTIONS",
        "PYTHONPATH",
        "LC_UNRELATED",
    }
    for key in blocked - {"CLAUDE_CODE_OAUTH_TOKEN"}:
        monkeypatch.setenv(key, "excluded")
    module.write_text(
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "assert Path.cwd().name == 'backend'\n"
        "assert os.environ['ANTHROPIC_API_KEY'] == 'fake-designer-key'\n"
        "assert os.environ['LANG'] == 'C.UTF-8' and os.environ['LC_TIME'] == 'C'\n"
        "assert os.environ['PATH'] and os.environ['SSL_CERT_FILE'] == '/fake/ca.pem'\n"
        f"assert not set({sorted(blocked)!r}).intersection(os.environ)\n"
        f"assert json.load(sys.stdin) == {request_data!r}\n"
        f"print(json.dumps({reply!r}))\n"
    )
    monkeypatch.setattr(acceptance, "clean_revision", lambda _: BASE)
    adapter = acceptance.Design(tmp_path, Path(sys.executable), BASE)
    assert adapter.invoke(request_data, 5) == reply
    monkeypatch.setattr(acceptance, "clean_revision", lambda _: MERGE)
    with pytest.raises(ValueError, match="revision changed"):
        adapter.invoke(request_data, 5)


@pytest.mark.parametrize(
    ("api_key", "oauth", "message"),
    [
        (None, "", "requires ANTHROPIC_API_KEY"),
        ("", "", "requires ANTHROPIC_API_KEY"),
        (" \t\n", "", "requires ANTHROPIC_API_KEY"),
        (None, "fake-oauth", "refuses CLAUDE_CODE_OAUTH_TOKEN"),
        ("fake-designer-key", "fake-oauth", "refuses CLAUDE_CODE_OAUTH_TOKEN"),
    ],
)
def test_designer_refuses_invalid_credentials_before_launch(
    tmp_path, monkeypatch, api_key, oauth, message
):
    if api_key is None:
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    else:
        monkeypatch.setenv("ANTHROPIC_API_KEY", api_key)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", oauth)
    monkeypatch.setattr(subprocess, "Popen", lambda *_, **__: pytest.fail("launch"))
    adapter = acceptance.Design(tmp_path, Path(sys.executable), BASE)
    with pytest.raises(acceptance.DesignerLaunchError, match=f"^acceptance designer {message}$"):
        adapter.invoke({}, 5)


@pytest.mark.usefixtures("fake_api_key")
def test_designer_diagnostics_exclude_child_output(tmp_path, monkeypatch, request_data):
    module = tmp_path / "apps/backend/agents/acceptance_design.py"
    module.parent.mkdir(parents=True)
    module.write_text("import sys\nsys.exit('do not echo provider details')\n")
    monkeypatch.setattr(acceptance, "clean_revision", lambda _: BASE)
    adapter = acceptance.Design(tmp_path, Path(sys.executable), BASE)
    with pytest.raises(RuntimeError, match=r"^acceptance designer exited unsuccessfully$"):
        adapter.invoke(request_data, 5)


@pytest.mark.parametrize(
    ("script", "error", "message"),
    [
        (
            "print('private invalid output')",
            acceptance.InvalidDesignBundleError,
            "returned an invalid bundle",
        ),
        ("import time; time.sleep(60)", acceptance.DesignerLaunchError, "did not complete"),
    ],
)
@pytest.mark.usefixtures("fake_api_key")
def test_designer_malformed_output_and_timeout(tmp_path, monkeypatch, script, error, message):
    module = tmp_path / "apps/backend/agents/acceptance_design.py"
    module.parent.mkdir(parents=True)
    module.write_text(script)
    monkeypatch.setattr(acceptance, "clean_revision", lambda _: BASE)
    adapter = acceptance.Design(tmp_path, Path(sys.executable), BASE)
    with pytest.raises(error, match=f"^acceptance designer {message}$"):
        adapter.invoke({}, 1)


def test_acceptance_rejects_unsafe_layout_or_missing_criterion(request_data, reply):
    reply["files"]["../test_other.py"] = SOURCE
    with pytest.raises(ValueError, match="test files"):
        acceptance.validate_design(reply, request_data)
    del reply["files"]["../test_other.py"]
    del reply["criteria"][1]["reason"]
    with pytest.raises(ValueError, match="no reason"):
        acceptance.validate_design(reply, request_data)
    reply["contradictions"] = [{"ac_ids": ["AC-1", "AC-2"], "reason": "contradiction"}]
    assert len(acceptance.validate_design(reply, request_data)["criteria"]) == 2
    reply["criteria"].reverse()
    with pytest.raises(ValueError, match="criterion ID"):
        acceptance.validate_design(reply, request_data)


@pytest.mark.parametrize(
    ("key", "substitute", "message"),
    [
        ("tested_sha", BASE, "mismatch: merge_sha"),
        ("bundle_digest", "0" * 64, "mismatch: bundle_digest"),
        ("spec_digest", None, "missing acceptance binding: spec_digest"),
    ],
)
def test_runner_binding_rejects_stale_changed_or_missing_evidence(reply, key, substitute, message):
    design = {
        "spec_digest": acceptance.digest(SPEC.encode()),
        "base_sha": BASE,
        "bundle_digest": acceptance.suite_digest({"test_independent.py": SOURCE.encode()}),
    }
    dispatch = {**design, "merge_sha": MERGE}
    runner = {**design, "tested_sha": MERGE, "outcomes": {NODE: "passed"}}
    runner[key] = substitute
    with pytest.raises(ValueError, match=message):
        acceptance.verify_outcome(design, dispatch, runner, reply["criteria"])


def test_skipped_and_uncovered_never_verify(reply):
    design = {"spec_digest": "a" * 64, "base_sha": BASE, "bundle_digest": "b" * 64}
    dispatch = {**design, "merge_sha": MERGE}
    runner = {**design, "tested_sha": MERGE, "outcomes": {NODE: "skipped"}}
    verification = acceptance.verify_outcome(design, dispatch, runner, reply["criteria"])
    trace = verification["traceability"]
    assert verification["outcome_reasons"][NODE]
    assert [row["status"] for row in trace] == ["skipped", "not_run"]
    assert all(row["reason"] and row["val_level"] == "VAL-0" for row in trace)
    runner["outcomes"] = {}
    with pytest.raises(ValueError, match="outcomes are incomplete"):
        acceptance.verify_outcome(design, dispatch, runner, reply["criteria"])


@pytest.mark.parametrize(
    ("exit_code", "reports"),
    [
        (2, {}),
        (1, {NODE: {"setup": "failed", "teardown": "passed"}}),
        (0, {}),
    ],
)
def test_infrastructure_failure_is_not_an_expected_assertion(exit_code, reports):
    with pytest.raises(ValueError, match="acceptance"):
        acceptance.runner_outcomes(json.dumps({"status": exit_code, "reports": reports}), [NODE])


def test_p1_controls_and_candidate_use_separate_readonly_runs(tmp_path, monkeypatch, reply):
    operations = LiveOperations(
        Journey("P1", "cli", "Claude", 1, arm="pilot"),
        cast(Guard, None),
        cast(Services, None),
        cast(GitHub, SimpleNamespace(fetch_commit=lambda *_: None)),
        tmp_path / "checkout",
    )
    operations.pilot["fixture"] = {"artifact_digests": {"spec": acceptance.digest(SPEC.encode())}}
    operations._design_inputs = {}
    operations.designer = cast(acceptance.Design, SimpleNamespace(invoke=lambda *_: reply))
    deadline = time.monotonic() + 10
    operations.design(deadline)
    operations.bind_merge(MERGE)

    def snapshot(_workspace, sha, path):
        shutil.copytree(FIXTURES / "P1" / "starter", path)
        (path / "spec").mkdir()
        (path / "spec" / "approved.md").write_text(SPEC)
        return sha

    monkeypatch.setattr(acceptance, "snapshot", snapshot)
    monkeypatch.setattr(acceptance, "git", lambda *_: BASE.encode())
    monkeypatch.setattr(operations, "_sandbox_tools", lambda: ("bwrap", "python3"))
    invocations = []

    def sandbox(_bwrap, _python, work, suite, script, ids, *, readonly, timeout, output):  # noqa: PLR0913
        assert readonly and timeout > 0 and script == acceptance.PYTEST_RUNNER and ids == [NODE]
        assert suite == operations._bundle and suite != work and not (work / ".git").exists()
        assert (suite / "test_independent.py").read_text() == SOURCE
        invocations.append(work.name)
        if work.name == "reference":
            assert "not implemented yet" not in (work / "wordfreq" / "cli.py").read_text()
        status = "assertion_failed" if work.name == "starter" else "passed"
        output.write(
            json.dumps(
                {
                    "status": int(status != "passed"),
                    "reports": {NODE: {"setup": "passed", "call": status, "teardown": "passed"}},
                }
            ).encode()
        )
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(operations, "_sandbox", sandbox)
    operations.run_acceptance("olafkfreund/synthetic", MERGE, deadline)
    assert invocations == ["starter", "reference", "candidate"]
    assert operations.pilot["verification"]["tested_sha"] == MERGE
    assert operations.pilot["verification"]["traceability"][0]["status"] == "passed"
    assert SOURCE not in str(operations.pilot)
    bundle = operations._bundle / "test_independent.py"
    bundle.chmod(0o600)
    bundle.write_text(SOURCE + "\n")
    with pytest.raises(ValueError, match="bundle_digest"):
        operations.run_acceptance("olafkfreund/synthetic", MERGE, deadline)
    assert operations.pilot["verification"]["status"] == "invalid"


def test_sandboxed_pytest_reports_real_starter_and_reference(tmp_path):
    if not shutil.which("bwrap") or not Path("/nix/store").is_dir():
        pytest.skip("requires bubblewrap and Nix store Python")
    operations = LiveOperations(
        Journey("P1", "cli", "Claude", 1, arm="pilot"),
        cast(Guard, None),
        cast(Services, None),
        cast(GitHub, None),
        tmp_path / "checkout",
    )
    operations._bundle.mkdir()
    (operations._bundle / "test_independent.py").write_text(SOURCE)
    cli_node = "test_cli.py::test_cli_from_scratch"
    (operations._bundle / "test_cli.py").write_text(
        "import subprocess, sys\n"
        "def test_cli_from_scratch(tmp_path):\n"
        "    result = subprocess.run(\n"
        "        [sys.executable, '-m', 'wordfreq', '--json'], cwd=tmp_path,\n"
        "        input='dog DOG', capture_output=True, text=True, check=False,\n"
        "    )\n"
        "    assert result.returncode == 0, result.stderr\n"
        '    assert result.stdout == \'[{"word": "dog", "count": 2}]\\n\'\n'
    )
    nodes = [NODE, cli_node]
    work = tmp_path / "fixture"
    shutil.copytree(FIXTURES / "P1" / "starter", work)
    assert operations._acceptance_tests(work, nodes, time.monotonic() + 10) == {
        NODE: "assertion_failed",
        cli_node: "assertion_failed",
    }
    shutil.copytree(FIXTURES / "P1" / "reference", work, dirs_exist_ok=True)
    assert operations._acceptance_tests(work, nodes, time.monotonic() + 10) == {
        NODE: "passed",
        cli_node: "passed",
    }


def test_designer_failure_keeps_only_fixed_classification(
    tmp_path, monkeypatch, request_data, fake_api_key
):
    module = tmp_path / "apps/backend/agents/acceptance_design.py"
    module.parent.mkdir(parents=True)
    module.write_text(
        "import sys\n"
        "print('private provider diagnostics', file=sys.stderr)\n"
        f"print({fake_api_key!r}, file=sys.stderr)\n"
        "print('acceptance design: provider authentication_failed', file=sys.stderr)\n"
        "raise SystemExit(1)\n"
    )
    monkeypatch.setattr(acceptance, "clean_revision", lambda _: BASE)
    adapter = acceptance.Design(tmp_path, Path(sys.executable), BASE)

    with pytest.raises(
        RuntimeError,
        match=r"^acceptance designer exited unsuccessfully: provider authentication_failed$",
    ):
        adapter.invoke(request_data, 5)


@pytest.mark.parametrize(
    "fields",
    [
        {"criteria": []},
        {"provider": "other"},
        {"model": "claude-private provider details"},
        {"model": "claude-private-provider-details"},
        {"files": {"test_independent.py": SOURCE + "# fake-designer-key"}},
        {"raw_response": "private provider details"},
    ],
)
@pytest.mark.usefixtures("fake_api_key")
def test_invalid_designer_bundle_keeps_observed_cost(
    tmp_path, monkeypatch, request_data, reply, fields
):
    module = tmp_path / "apps/backend/agents/acceptance_design.py"
    module.parent.mkdir(parents=True)
    reply.update(fields)
    module.write_text(f"import json\nprint(json.dumps({reply!r}))\n")
    monkeypatch.setattr(acceptance, "clean_revision", lambda _: BASE)
    adapter = acceptance.Design(tmp_path, Path(sys.executable), BASE)
    with pytest.raises(
        acceptance.InvalidDesignBundleError,
        match=r"^acceptance designer returned an invalid bundle$",
    ) as failure:
        adapter.invoke(request_data, 5)
    assert failure.value.cost_usd == 0.01


_RUNTIME_SCOPE = {"repo_node_id": "R1", "task_id": "a:build", "correlation_key": "key"}
_EXECUTED = {
    **_RUNTIME_SCOPE,
    "source": "readback",
    "status": "executed",
    "provider": "p",
    "model": "served",
}
_UNRUN = {**_RUNTIME_SCOPE, "source": "readback", "status": "unrun"}


@pytest.mark.parametrize(
    ("current", "pilot", "reason"),
    [
        ([_EXECUTED], [_EXECUTED, _EXECUTED, {**_EXECUTED, "source": "relay"}], None),
        ([_UNRUN], [_UNRUN], None),
        ([_EXECUTED], [_UNRUN], "shared_role_runtime_mismatch"),
        ([_EXECUTED], [{**_EXECUTED, "model": "other"}], "shared_role_runtime_mismatch"),
        ([_EXECUTED], [], "unknown_shared_role_runtime"),
        (
            {"status": "executed", "model": "served"},
            {"status": "executed", "model": "served"},
            "unknown_shared_role_runtime",
        ),
        ([_EXECUTED], [_EXECUTED, _UNRUN], "conflicting_shared_role_runtime"),
        (
            [_EXECUTED],
            [_EXECUTED, {**_EXECUTED, "model": "fallback"}],
            "conflicting_shared_role_runtime",
        ),
        (
            [_EXECUTED],
            [_EXECUTED, {**_EXECUTED, "source": "relay", "provider": "fallback"}],
            "conflicting_shared_role_runtime",
        ),
    ],
)
def test_pair_runtime_comparison(current, pilot, reason):
    def row(arm: str, roles: dict[str, Any]) -> dict[str, Any]:
        return {
            "project": "P1",
            "status": "passed",
            "pilot": {
                "arm": arm,
                "pins": dict.fromkeys(REQUIRED_PINS, "pin"),
                "runtime_roles": roles,
            },
        }

    pair = pilot_summary(
        [
            row("current", {"coding": current}),
            row("pilot", {"coding": pilot, "designer": [_EXECUTED]}),
        ]
    )["pairs"]["P1"]
    assert pair["comparable"] is (reason is None)
    assert pair["incomparability_reasons"] == ([reason] if reason else [])
    if isinstance(pilot, list):
        assert pair["arms"]["pilot"]["runtime_roles"]["coding"] == [
            observation
            for index, observation in enumerate(pilot)
            if observation not in pilot[:index]
        ]


def test_malformed_runtime_cannot_be_saved_or_compared():
    scope = _RUNTIME_SCOPE
    runtime = [{"role": "coding", "status": "executed", "provider": "p", "model": "served"}]
    detail = {**scope, "id": "a:build", "runtime": runtime}
    relay = {
        **scope,
        "service": "aifactory",
        "status": "done",
        "runtime": [{**runtime[0], "model": "raw/malformed payload"}],
    }
    roles = scoped_runtime("aifactory", scope, detail, [relay])
    metadata = safe_fields({"pilot": {"runtime_roles": roles}}, {"pilot"})
    assert metadata["pilot"]["runtime_roles"]["coding"] == [
        _EXECUTED,
        {**scope, "source": "relay", "diagnostic": "malformed_runtime"},
    ]
    assert "raw/malformed payload" not in json.dumps(metadata)
    records = [
        {
            "project": "P1",
            "pilot": {
                "arm": arm,
                "pins": dict.fromkeys(REQUIRED_PINS, "pin"),
                "runtime_roles": {"coding": observations},
            },
        }
        for arm, observations in (
            ("current", [_EXECUTED]),
            ("pilot", metadata["pilot"]["runtime_roles"]["coding"]),
        )
    ]
    assert pilot_summary(records)["pairs"]["P1"]["comparable"] is False
