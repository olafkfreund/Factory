"""Exercise the public ledger and PR check on real temporary Git histories."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from factory_cli import mcp_server, verification_mutation as mutation
from factory_cli.__main__ import main
from factory_cli.finish import operate_finish
from factory_cli.model_report import MODELS, Limits
from factory_cli.verification import (
    HISTORY,
    LEDGER,
    ROW_FIELDS,
    Tree,
    check_pr,
    exhaustive_output,
    git_bytes,
    ledger,
    operate,
    red_proof,
)
from factory_cli.verification_models import operate_model

PROOF = "verify/red/pilot.txt"
KEY = "pilot-check"


def commit(root: Path) -> str:
    git_bytes(root, "add", "-A")
    git_bytes(root, "commit", "-qm", "ledger fixture")
    return git_bytes(root, "rev-parse", "HEAD").decode().strip()


def write_rule(root: Path, row: dict[str, str]) -> None:
    (root / LEDGER).write_text(
        "\t".join(ROW_FIELDS) + "\n" + "\t".join(row[field] for field in ROW_FIELDS) + "\n"
    )


def state(root: Path) -> str:
    payload, code = operate(root, "status")
    assert code == 0
    return str(payload["properties"][0]["status"])


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git_bytes(tmp_path, "init", "-q")
    git_bytes(tmp_path, "config", "user.name", "Ledger Fixture")
    git_bytes(tmp_path, "config", "user.email", "fixture@example.invalid")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "verify/red").mkdir(parents=True)
    (tmp_path / "scripts/check.py").write_text(
        "import os, sys\n"
        "assert 'FACTORY_LEDGER_CANARY' not in os.environ\n"
        "assert sys.argv[1] == '; literal $HOME'\n"
        "assert not os.path.exists('.git')\n"
        "assert not os.path.exists('untracked.txt')\n"
    )
    command = [sys.executable, "scripts/check.py", "; literal $HOME"]
    row = {
        "id": KEY,
        "kind": "invariant",
        "property": "Run only the trusted fixture",
        "covers": json.dumps(["scripts"]),
        "covers_hash": "",
        "command": json.dumps(command),
        "level": "sampled",
        "red": PROOF,
        "status": "unchecked",
        "checked_at": "",
        "commit": "",
    }
    write_rule(tmp_path, row)
    (tmp_path / PROOF).write_text(
        json.dumps(
            {
                "id": KEY,
                "command": command,
                "defect": "insert an assertion failure",
                "exit": 1,
                "output": "fixture assertion failed",
            }
        )
    )
    return tmp_path


def good(repo: Path) -> str:
    commit(repo)
    assert operate(repo, "run", KEY, "Reviewed the fixture and check")[1] == 0
    return commit(repo)


def test_status_and_ci_tie_proof_to_changed_files(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FACTORY_LEDGER_CANARY", "synthetic")
    source = commit(repo)
    (repo / "untracked.txt").write_text("outside snapshot")
    assert main(["verify", "run", KEY, "--note", "Reviewed the fixture and check"], cwd=repo) == 0
    assert ledger(Tree(repo))[KEY]["commit"] == source
    assert state(repo) == "holds"
    assert main(["verify", "cover", "untested.py"], cwd=repo) == 0
    assert "NO RULE" in capsys.readouterr().out
    (repo / "untracked.txt").unlink()
    base = commit(repo)
    (repo / "README").write_text("unrelated")
    assert check_pr(repo, base, commit(repo)) == []
    (repo / "scripts/new.py").write_text("added file")
    git_bytes(repo, "add", "scripts/new.py")
    assert state(repo) == "stale"
    assert check_pr(repo, base, commit(repo)) == [f"{KEY}: stale"]
    (repo / "scripts/check.py").unlink()
    assert check_pr(repo, base, commit(repo)) == [f"{KEY}: stale"]


def test_symlink_and_path_validation(repo: Path) -> None:
    base = good(repo)
    (repo / "scripts/link").symlink_to("../verify/ledger.tsv")
    assert check_pr(repo, base, commit(repo)) == [f"{KEY}: stale"]
    assert operate(repo, "cover", "../outside")[1] == 2


def test_changed_command_and_history_cannot_reuse_proof(repo: Path) -> None:
    base = good(repo)
    row = ledger(Tree(repo))[KEY]
    row["command"] = json.dumps([sys.executable, "-c", "raise SystemExit(55)"])
    write_rule(repo, row)
    assert check_pr(repo, base, commit(repo)) == [f"{KEY}: stale"]
    (repo / HISTORY).write_text((repo / HISTORY).read_text().replace("Reviewed", "Rewritten"))
    assert check_pr(repo, base, commit(repo)) == ["verification history was rewritten"]


def test_broken_never_red_and_removed(repo: Path) -> None:
    base = good(repo)
    (repo / "scripts/check.py").write_text("raise SystemExit(1)\n")
    commit(repo)
    assert operate(repo, "run", KEY, "Verified the failing revision")[1] == 1
    assert state(repo) == "broken"
    assert check_pr(repo, base, commit(repo)) == [f"{KEY}: broken"]
    (repo / "scripts/check.py").write_text("pass\n")
    (repo / PROOF).unlink()
    commit(repo)
    assert operate(repo, "run", KEY, "Verified the check without red proof")[1] == 1
    assert state(repo) == "never-red"
    assert check_pr(repo, base, commit(repo)) == [f"{KEY}: never-red"]
    (repo / LEDGER).unlink()
    assert check_pr(repo, base, commit(repo)) == [f"{KEY}: rule removed"]


def test_finish_reports_touched_ledger_rows(repo: Path) -> None:
    slug = "2026-01-01-1-demo"
    (repo / "plan").mkdir()
    (repo / f"plan/{slug}.md").write_text(
        "## Steps\n\n1. Do it\n\n## Evidence\n\n- 1: `check` → ok\n"
    )
    base = good(repo)
    assert operate_finish(repo, slug, base)[0]["blockers"] == []
    (repo / "scripts/check.py").write_text("pass\n")
    commit(repo)
    assert operate_finish(repo, slug, base)[0]["blockers"] == [f"ledger: {KEY}: stale"]
    (repo / PROOF).unlink()
    commit(repo)
    assert operate(repo, "run", KEY, "Verified the check without red proof")[1] == 1
    commit(repo)
    result, code = operate_finish(repo, slug, base)
    assert (code, result["blockers"]) == (1, [f"ledger: {KEY}: never-red"])
    assert f"- verification ledger: {KEY}: never-red\n" in result["summary"]


@pytest.mark.parametrize(
    "output", [b"{}", b'{"exhaustive":false}', b'{"exhaustive":1}', b"BOUNDED"]
)
def test_exhaustive_requires_literal_true(output: bytes) -> None:
    assert not exhaustive_output(output)
    assert exhaustive_output(b'{"exhaustive":true}')


def test_mcp_binds_to_startup_checkout(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    good(repo)
    monkeypatch.chdir(repo)

    class Stub:
        def __init__(self) -> None:
            self.tools: dict[str, Any] = {}

        def add_tool(self, fn: Any, *, name: str, description: str) -> None:
            _ = description
            self.tools[name] = fn

    server = Stub()
    monkeypatch.setattr(mcp_server, "_create_mcp_server", lambda _name: server)
    mcp_server.build_mcp_server()
    monkeypatch.chdir(repo.parent)
    assert json.loads(server.tools["verify_status"]())["properties"][0]["status"] == "holds"
    assert json.loads(server.tools["verify_cover"]("other.py"))["status"] == "NO RULE"
    outcome = json.loads(server.tools["verify_run"](KEY, "Reviewed the same fixture again"))
    assert outcome == {"id": KEY, "status": "holds", "exit_code": 0}
    failed = json.loads(server.tools["verify_mutate"](KEY))
    assert failed["exit_code"] == 2
    assert "unsupported" in failed["error"]
    invalid = json.loads(server.tools["verify_mutate"](KEY, budget=True))
    assert invalid["exit_code"] == 2
    assert "budget" in invalid["error"]
    unsafe = json.loads(server.tools["model_check"]("../artifact-approval.json"))
    assert unsafe["exit_code"] == 2 and "registered model descriptor" in unsafe["error"]


def test_concurrent_change_does_not_record_proof(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commit(repo)

    def change_checkout(_tree: Tree, _row: dict[str, str]) -> bool:
        (repo / "scripts/check.py").write_text("changed while running\n")
        return True

    monkeypatch.setattr("factory_cli.verification.execute", change_checkout)
    result, code = operate(repo, "run", KEY, "Reviewed the changed revision")
    assert code == 2
    assert "changed during" in result["error"]
    assert not (repo / HISTORY).exists()


def test_timeout_records_a_broken_check(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    good(repo)
    (repo / "scripts/check.py").write_text("from time import sleep; sleep(3)\n")
    commit(repo)
    monkeypatch.setattr("factory_cli.verification.TIMEOUT", 0.2)
    assert operate(repo, "run", KEY, "Reviewed the timeout fixture")[1] == 1
    assert state(repo) == "broken"


def test_pr_reads_git_data_and_uses_the_fork_point(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fork = good(repo)
    (repo / "scripts/check.py").write_text("pass\n")
    commit(repo)
    assert operate(repo, "run", KEY, "Reviewed the base-only change")[1] == 0
    base = commit(repo)
    git_bytes(repo, "switch", "--detach", fork)
    (repo / "README").write_text("unrelated branch change")
    head = commit(repo)

    def fail_if_executed(_tree: Tree, _row: dict[str, str]) -> bool:
        pytest.fail("CI must never execute a ledger command")

    monkeypatch.setattr("factory_cli.verification.execute", fail_if_executed)
    assert check_pr(repo, base, head) == []
    with (repo / HISTORY).open("a") as history:
        history.write((repo / HISTORY).read_text().splitlines()[-1] + "\n")
    assert check_pr(repo, base, commit(repo)) == ["base history advanced; synchronize the branch"]


def test_interrupted_replace_is_stale_and_repairable(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    good(repo)
    original = Path.replace

    def refuse_replace(self: Path, target: Path) -> Path:
        if target == repo / LEDGER:
            raise OSError("simulated interrupted replacement")
        return original(self, target)

    with monkeypatch.context() as scoped:
        scoped.setattr(Path, "replace", refuse_replace)
        assert operate(repo, "run", KEY, "Verified before the interruption")[1] == 2
    assert state(repo) == "stale"
    assert operate(repo, "run", KEY, "Repeated after interrupted replacement")[1] == 0
    assert state(repo) == "holds"


def test_unchecked_and_malformed_red_evidence(repo: Path) -> None:
    base = commit(repo)
    (repo / "scripts/check.py").write_text("pass\n")
    assert check_pr(repo, base, commit(repo)) == [f"{KEY}: unchecked"]
    assert operate(repo, "run", KEY, "Ran the changed fixture checker")[1] == 0
    checked = commit(repo)
    proof = json.loads((repo / PROOF).read_text())
    proof["exit"] = True
    (repo / PROOF).write_text(json.dumps(proof))
    assert check_pr(repo, checked, commit(repo)) == [f"{KEY}: stale"]


def test_uncovered_pilot_path_and_covered_gitlink(repo: Path) -> None:
    base = good(repo)
    (repo / "shared").mkdir()
    (repo / "shared/uncovered.py").write_text("pass\n")
    assert check_pr(repo, base, commit(repo)) == []
    git_bytes(repo, "update-index", "--add", "--cacheinfo", f"160000,{base},scripts/submodule")
    git_bytes(repo, "commit", "-qm", "add Gitlink in coverage")
    head = git_bytes(repo, "rev-parse", "HEAD").decode().strip()
    assert check_pr(repo, base, head) == [f"{KEY}: stale"]


def test_cover_reports_a_property_under_the_queried_directory(repo: Path) -> None:
    row = ledger(Tree(repo))[KEY]
    row["covers"] = '["scripts/check.py"]'
    write_rule(repo, row)
    good(repo)
    payload, code = operate(repo, "cover", "scripts")
    assert code == 0
    assert payload["properties"][0]["id"] == KEY


def test_mutation_requires_attributable_failure() -> None:
    cases = [
        f"  {'FAIL' if label == mutation.LABELS[3] else 'PASS'}  {label}"
        for label in mutation.LABELS
    ]
    report = ("\n".join([*cases, "check_artifact_approvals self-test: FAILED (1)"]) + "\n").encode()
    assert mutation.classify(1, report, b"") == "killed"
    passed = report.replace(b"FAIL  any other", b"PASS  any other").replace(
        b"FAILED (1)", b"PASSED"
    )
    assert mutation.classify(0, passed, b"") == "survived"
    assert mutation.classify(1, report, b"traceback") == "invalid"
    assert mutation.classify(1, report + b"extra\n", b"") == "invalid"
    other = report.replace(b"FAIL  any other", b"PASS  any other").replace(
        b"PASS  backfill", b"FAIL  backfill"
    )
    assert mutation.classify(1, other, b"") == "invalid"
    assert mutation.classify(1, b"", b"") == "invalid"


def test_mutation_cli_rejects_unsupported_rule(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo)
    assert main(["verify", "mutate", KEY], cwd=repo) == 2
    assert "unsupported" in capsys.readouterr().err


@pytest.fixture
def approval_repo(repo: Path) -> Path:
    source = Path(__file__).resolve().parents[3]
    for path in (mutation.CHECKER, mutation.REPORTER):
        (repo / path).write_bytes((source / path).read_bytes())
    write_rule(
        repo,
        {
            "id": mutation.KEY,
            "kind": "invariant",
            "property": "An approved artifact edit fails the digest check",
            "covers": json.dumps([mutation.CHECKER, mutation.REPORTER]),
            "covers_hash": "",
            "command": json.dumps(mutation.COMMAND),
            "level": "sampled",
            "red": mutation.PROOF,
            "status": "unchecked",
            "checked_at": "",
            "commit": "",
        },
    )
    (repo / PROOF).unlink()
    (repo / PROOF).parent.rmdir()
    commit(repo)
    return repo


def test_mutation_pilot_writes_compatible_proof_and_refreshes_ledger(
    approval_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = approval_repo
    source = (repo / mutation.CHECKER).read_bytes()
    sample = mutation.edits(source, 0, 16)
    assert sample == mutation.edits(source, 0, 16)
    assert sample != mutation.edits(source, 1, 16)
    assert len(set(sample)) == 16
    lines = source.splitlines(keepends=True)
    for item in sample:
        start = sum(len(line) for line in lines[: item.line - 1]) + item.column
        end = sum(len(line) for line in lines[: item.end_line - 1]) + item.end_column
        edited = item.apply(source)
        assert source[:start] == edited[:start]
        assert source[end:] == edited[start + len(item.replacement.encode()) :]
    known = sample[0]
    assert known.apply(source) == source.replace(b"recorded != digest(artifact)", b"False", 1)

    assert operate(repo, "run", mutation.KEY, "Checked the original rule without red proof")[1] == 1
    assert state(repo) == "never-red"
    head = commit(repo)
    index = git_bytes(repo, "ls-files", "--stage")
    assert main(["verify", "mutate", mutation.KEY], cwd=repo) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["attempted"] == 16 and not report["truncated"]
    assert report["killed"] >= 1 and report["proof_written"]
    assert report["survived"] > 0
    assert len(report["survivors"]) == report["survived"]
    assert all(
        item["path"] == mutation.CHECKER and item["line"] > 0 for item in report["survivors"]
    )
    assert report["score"] == report["killed"] / (report["killed"] + report["survived"])
    assert (repo / mutation.CHECKER).read_bytes() == source
    assert git_bytes(repo, "ls-files", "--stage") == index
    proof = json.loads((repo / mutation.PROOF).read_bytes())
    assert proof["commit"] == head and proof["mutation"] == known.location()
    commit(repo)
    tree = Tree(repo)
    assert red_proof(tree, ledger(tree)[mutation.KEY])
    assert state(repo) == "stale"
    assert operate(repo, "run", mutation.KEY, "Checked the rule with refreshed red proof")[1] == 0
    assert state(repo) == "holds"


@pytest.mark.parametrize("path", [LEDGER, mutation.CHECKER, mutation.PROOF])
def test_mutation_refuses_staged_differences(approval_repo: Path, path: str) -> None:
    proof = approval_repo / mutation.PROOF
    assert mutation.operate_mutation(approval_repo, mutation.KEY, budget=1)[1] == 0
    commit(approval_repo)
    target = approval_repo / path
    original = target.read_bytes()
    expected = proof.read_bytes()
    target.write_bytes(original + b"\n")
    git_bytes(approval_repo, "add", "--", path)
    target.write_bytes(original)
    result, code = mutation.operate_mutation(approval_repo, mutation.KEY, budget=1)
    assert code == 2 and "uncommitted" in result["error"]
    assert proof.read_bytes() == expected


def test_mutation_refuses_untracked_or_concurrently_changed_proof(
    approval_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = approval_repo / mutation.PROOF
    path.parent.mkdir()
    path.write_bytes(b"untracked evidence")
    assert mutation.operate_mutation(approval_repo, mutation.KEY, budget=1)[1] == 2
    assert path.read_bytes() == b"untracked evidence"
    path.unlink()
    assert mutation.operate_mutation(approval_repo, mutation.KEY, budget=1)[1] == 0
    commit(approval_repo)
    original = mutation.run_pilot

    def change_proof(
        tree: Tree, row: dict[str, str], budget: int, seed: int
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        result = original(tree, row, budget, seed)
        path.write_bytes(b"concurrent edit")
        return result

    monkeypatch.setattr(mutation, "run_pilot", change_proof)
    assert mutation.operate_mutation(approval_repo, mutation.KEY, budget=1)[1] == 2
    assert path.read_bytes() == b"concurrent edit"
    path.unlink()
    path.symlink_to(approval_repo / LEDGER)
    assert mutation.operate_mutation(approval_repo, mutation.KEY, budget=1)[1] == 2
    assert path.is_symlink()


def test_mutation_preserves_proof_without_attributable_kill(
    approval_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, code = mutation.operate_mutation(approval_repo, mutation.KEY, budget=1)
    assert code == 0 and result["killed"] == 1
    commit(approval_repo)
    proof = (approval_repo / mutation.PROOF).read_bytes()

    def timeout(*_args: Any, **kwargs: Any) -> tuple[int, bytes, bytes]:
        if kwargs.get("replacement"):
            raise subprocess.TimeoutExpired(mutation.COMMAND, 5)
        lines = [f"  PASS  {label}" for label in mutation.LABELS]
        return 0, "\n".join([*lines, mutation.SUMMARY + "PASSED", ""]).encode(), b""

    monkeypatch.setattr(mutation, "run_check", timeout)
    result, code = mutation.operate_mutation(approval_repo, mutation.KEY, budget=1)
    assert code == 0 and result["timed_out"] == 1 and result["score"] is None
    assert (approval_repo / mutation.PROOF).read_bytes() == proof

    monkeypatch.setattr(mutation, "run_check", lambda *_args, **_kwargs: (1, b"", b""))
    result, code = mutation.operate_mutation(approval_repo, mutation.KEY, budget=1)
    assert code == 2 and "baseline" in result["error"]
    assert (approval_repo / mutation.PROOF).read_bytes() == proof


def test_mutation_rejects_syntax_errors_and_accounts_for_deadline(
    approval_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tree = Tree(approval_repo, git_bytes(approval_repo, "rev-parse", "HEAD").decode().strip())
    row = ledger(tree)[mutation.KEY]
    syntax = mutation.Edit(1, 0, 1, 0, "syntax failure", ")")
    source = tree.read(mutation.CHECKER)
    assert source is not None
    assert mutation.candidate_result(tree, row, source, syntax, float("inf")) == ("invalid", b"")

    ticks = iter((0.0, 61.0))
    monkeypatch.setattr(mutation, "monotonic", lambda: next(ticks))
    # Align the synthetic clock used by the mutation loop with the snapshot clock.
    monkeypatch.setattr("factory_cli.verification.monotonic", lambda: 0.0)
    report, proof = mutation.run_pilot(tree, row, 1, 0)
    assert report["truncated"] and report["attempted"] == 0
    assert proof is None

    ticks = iter((0.0, 59.0, 60.0))
    monkeypatch.setattr(mutation, "candidate_result", lambda *_args: ("timed_out", b""))
    report, proof = mutation.run_pilot(tree, row, 1, 0)
    assert report["truncated"] and report["attempted"] == report["timed_out"] == 1
    assert proof is None


def test_ledger_detects_stale_edits_to_card_source(repo: Path) -> None:
    card = repo / "apps/backend/cfactory/card_intake.py"
    card.parent.mkdir(parents=True)
    card.write_text("status = 'ready'\n")
    commit(repo)
    row = ledger(Tree(repo))[KEY]
    row["covers"] = json.dumps(["scripts", "apps/backend/cfactory/card_intake.py"])
    write_rule(repo, row)
    base = good(repo)
    card.write_text("status = 'done'\n")
    assert check_pr(repo, base, commit(repo)) == [f"{KEY}: stale"]


def test_registered_model_reads_only_committed_inputs(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    model = MODELS[0]
    source = Path(__file__).resolve().parents[3]
    for path in model.required_coverage:
        destination = repo / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes((source / path).read_bytes())
    package_init = Path("shared/factory-cli/factory_cli/__init__.py")
    (repo / package_init).write_bytes((source / package_init).read_bytes())
    commit(repo)
    row = ledger(Tree(repo))[KEY]
    row.update(
        id=model.property_id,
        command=json.dumps(model.argv),
        covers=json.dumps(model.required_coverage),
        level="exhaustive",
        red="",
    )
    write_rule(repo, row)
    revision = commit(repo)

    report, code = operate_model(repo, model.descriptor, Limits(states=1))
    assert code == 1 and report["assurance"] == "bounded"
    assert report["commit"] == revision and report["progress"] == "undecided"

    descriptor = repo / model.descriptor
    assert main(["verify", "model-check", model.descriptor], cwd=repo) == 0
    assert json.loads(capsys.readouterr().out)["exhaustive"] is True

    original = descriptor.read_bytes()
    descriptor.write_bytes(original + b"\n")
    assert operate_model(repo, model.descriptor, Limits(states=1))[1] == 2
    git_bytes(repo, "add", "--", model.descriptor)
    descriptor.write_bytes(original)
    report, code = operate_model(repo, model.descriptor, Limits(states=1))
    assert code == 2 and "commit registered model inputs" in report["error"]
    git_bytes(repo, "reset", "--quiet", "HEAD", "--", model.descriptor)
    descriptor.unlink()
    descriptor.symlink_to(repo / LEDGER)
    assert operate_model(repo, model.descriptor, Limits(states=1))[1] == 2

    def timeout(*_args: Any, **_kwargs: Any) -> tuple[int, bytes, bytes]:
        raise subprocess.TimeoutExpired(model.argv, 60)

    descriptor.unlink()
    descriptor.write_bytes(original)
    monkeypatch.setattr("factory_cli.verification_models.run_check", timeout)
    report, code = operate_model(repo, model.descriptor, Limits(states=1))
    assert code == 1 and not report["exhaustive"] and report["progress"] == "undecided"
