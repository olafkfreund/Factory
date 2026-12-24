#!/usr/bin/env python3
"""Cover for the base-branch artifact gate on PRs (Factory#3949)."""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

# scripts/ is put on sys.path by tests/conftest.py.
import artifact_gate as gate
import check_artifact_approvals as approvals
import pytest

_SLUG = "2026-01-01-1-demo"
_OTHER = "2026-01-02-2-other"
_PLAN = f"plan/{_SLUG}.md"
_SCRIPTS = Path(gate.__file__).resolve().parent


def _git(repo: Path, *args: str) -> str:
    argv = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    done = subprocess.run([*argv, *args], check=True, capture_output=True, text=True)  # noqa: S603
    return done.stdout.strip()


def _write(repo: Path, name: str, text: str) -> None:
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text, encoding="utf-8")


def _append(repo: Path, name: str, text: str) -> None:
    _write(repo, name, (repo / name).read_text(encoding="utf-8") + text)


def _commit(repo: Path) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "c")
    return _git(repo, "rev-parse", "HEAD")


def _chain(repo: Path, slug: str, *, approve: bool = True) -> None:
    previous = ""
    for stage in approvals.STAGES:
        link = f"{previous}: {previous}/{slug}.md\n" if previous else ""
        name = f"{stage}/{slug}.md"
        _write(repo, name, f"---\nstatus: draft\n{link}---\n\n# {stage}\n\ntext\n")
        if approve:
            assert approvals.approve(repo / name) is None
        previous = stage


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A head checkout whose base commit already holds one approved chain."""
    head = tmp_path / "head"
    head.mkdir()
    _git(head, "init", "-q")
    _chain(head, _SLUG)
    _write(head, "src/app.py", "a = 1\nb = 2\n")
    _write(head, "docs/page.md", "one\n")
    _write(head, "scripts/tool.py", "x = 1\n")
    _commit(head)
    return head


def _env(head: Path, base: str, **override: str) -> dict[str, str]:
    env = {
        "PR_BODY": "",
        "PR_AUTHOR": "olafkfreund",
        "HEAD_REF": "feat/1-demo",
        "BASE_SHA": base,
        "HEAD_SHA": _git(head, "rev-parse", "HEAD"),
        "HEAD_DIR": str(head),
    }
    return env | override


def _verdict(head: Path, **override: str) -> tuple[int, str]:
    """Commit the working tree as the PR and judge it against its parent."""
    base = _git(head, "rev-parse", "HEAD")
    _commit(head)
    code, lines = gate.run(_env(head, base, **override))
    return code, "\n".join(lines)


def _code(head: Path) -> None:
    _write(head, "src/app.py", "a = 3\nb = 4\n")


def test_branch_slug(repo: Path) -> None:
    _code(repo)
    code, text = _verdict(repo)
    assert (code, "class: implementation" in text, f"plan: {_PLAN}" in text) == (0, True, True)


def test_body_slug(repo: Path) -> None:
    _code(repo)
    code, text = _verdict(repo, HEAD_REF="topic", PR_BODY=f"See [plan](../blob/main/{_PLAN}).")
    assert code == 0, text


@pytest.mark.parametrize(
    ("ref", "body"),
    [
        ("feat/1-demo", f"plan/{_OTHER}.md"),
        ("feat/1-demo", f"{_PLAN} and plan/{_OTHER}.md"),
        ("topic", f"{_PLAN} and plan/{_OTHER}.md"),
        ("topic", ""),
        ("topic", "plan/2026-01-01-9-missing.md"),
        ("feat/9-none", ""),
    ],
)
def test_unresolved_slug_fails(repo: Path, ref: str, body: str) -> None:
    _chain(repo, _OTHER)
    _commit(repo)
    _code(repo)
    code, text = _verdict(repo, HEAD_REF=ref, PR_BODY=body)
    assert code == 1, text
    assert "plan/" in text


def test_two_plans_for_the_issue_need_a_body_link(repo: Path) -> None:
    _chain(repo, "2026-01-03-1-again")
    _code(repo)
    code, text = _verdict(repo)
    assert code == 1
    assert "link the one this PR implements" in text


def test_two_plans_for_the_issue_pass_with_one_linked(repo: Path) -> None:
    # Live false positive on PR #3959: issue 3939 legitimately carries two plans.
    _chain(repo, "2026-01-03-1-again")
    _code(repo)
    # Link the second plan in sort order, so "always the first" would fail.
    code, text = _verdict(repo, PR_BODY="Plan: plan/2026-01-03-1-again.md")
    assert code == 0, text
    assert "plan: plan/2026-01-03-1-again.md" in text


def test_two_plans_for_the_issue_fail_with_both_linked(repo: Path) -> None:
    _chain(repo, "2026-01-03-1-again")
    _code(repo)
    assert _verdict(repo, PR_BODY=f"{_PLAN} plan/2026-01-03-1-again.md")[0] == 1


def test_draft_plan_fails_implementation(repo: Path) -> None:
    _chain(repo, _OTHER, approve=False)
    _code(repo)
    code, text = _verdict(repo, HEAD_REF="feat/2-other")
    assert code == 1
    assert "not approved" in text


def test_mixed_pr_checks_every_touched_slug(repo: Path) -> None:
    _chain(repo, _OTHER)
    _append(repo, f"spec/{_OTHER}.md", "edited after approval\n")
    _code(repo)
    code, text = _verdict(repo)
    assert code == 1
    assert f"spec/{_OTHER}.md: changed" in text


def test_deviation_only_plan_edit_passes(repo: Path) -> None:
    _append(repo, _PLAN, "\n## Deviations\n\n- one\n")
    _code(repo)
    assert _verdict(repo)[0] == 0


def test_edit_outside_deviations_fails(repo: Path) -> None:
    _append(repo, _PLAN, "\n## Extra\n\n- one\n")
    _code(repo)
    code, text = _verdict(repo)
    assert code == 1
    assert "changed" in text


def test_draft_artifacts_alone_pass(repo: Path) -> None:
    _chain(repo, _OTHER, approve=False)
    code, text = _verdict(repo, HEAD_REF="topic")
    assert code == 0, text
    assert "class: artifact" in text


def test_broken_approved_artifact_alone_fails(repo: Path) -> None:
    _append(repo, _PLAN, "one\ntwo\n")
    code, text = _verdict(repo)
    assert code == 1
    assert "class: artifact" in text


def test_one_line_artifact_edit_is_not_mechanical(repo: Path) -> None:
    text = (repo / _PLAN).read_text(encoding="utf-8")
    _write(repo, _PLAN, text.replace("text\n", "other\n"))
    code, out = _verdict(repo)
    assert code == 1
    assert "class: artifact" in out


def test_other_file_under_plan_is_implementation(repo: Path) -> None:
    _write(repo, "plan/notes.md", "a\nb\n")
    code, text = _verdict(repo, HEAD_REF="topic")
    assert code == 1
    assert "class: implementation" in text


def test_symlinked_artifact_is_refused(repo: Path) -> None:
    (repo / f"plan/{_OTHER}.md").symlink_to(f"{_SLUG}.md")
    code, text = _verdict(repo)
    assert code == 1
    assert "symlinked artifact" in text


def test_cross_folder_rename_deletes_the_approved_file(repo: Path) -> None:
    (repo / "docs").mkdir(exist_ok=True)
    (repo / _PLAN).rename(repo / "docs/old-plan.md")
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(repo)
    assert gate.changes(repo, base, head) == [
        gate.Change("D", _PLAN),
        gate.Change("A", "docs/old-plan.md"),
    ]
    code, lines = gate.run(_env(repo, base))
    assert code == 1
    assert any("deleted or renamed" in line for line in lines)


@pytest.mark.parametrize("author", ["olafkfreund", "dependabot[bot]"])
def test_deleting_an_approved_chain_fails(repo: Path, author: str) -> None:
    for stage in approvals.STAGES:
        (repo / f"{stage}/{_SLUG}.md").unlink()
    code, text = _verdict(repo, PR_AUTHOR=author)
    assert code == 1
    assert text.count("an approved artifact is deleted") == len(approvals.STAGES)


def test_deleting_a_draft_passes(repo: Path) -> None:
    _chain(repo, _OTHER, approve=False)
    _commit(repo)
    (repo / f"plan/{_OTHER}.md").unlink()
    assert _verdict(repo)[0] == 0


@pytest.mark.parametrize(
    "name",
    [
        "flake.nix",
        "apps/web/package.json",
        "requirements-dev.txt",
        "scripts/uv.lock",
    ],
)
def test_dependency_bot_passes(repo: Path, name: str) -> None:
    _write(repo, name, "a\nb\n")
    code, text = _verdict(repo, PR_AUTHOR="dependabot[bot]", HEAD_REF="dependabot/pip/x")
    assert code == 0, text
    assert "class: dependency-bot" in text


@pytest.mark.parametrize("name", [".github/workflows/ci.yml", ".github/actions/setup/action.yml"])
def test_dependency_bot_pin_bump_passes(repo: Path, name: str) -> None:
    _write(repo, name, "steps:\n  - uses: actions/checkout@aaaa # v1\n")
    _commit(repo)
    _write(repo, name, "steps:\n  - uses: actions/checkout@bbbb # v2\n")
    code, text = _verdict(repo, PR_AUTHOR="dependabot[bot]", HEAD_REF="dependabot/gha/x")
    assert code == 0, text
    assert "class: dependency-bot" in text


@pytest.mark.parametrize(
    ("name", "after"),
    [
        (".github/workflows/ci.yml", "steps:\n  - uses: actions/checkout@aaaa\n  - run: curl x\n"),
        (".github/dependabot.yml", "version: 2\n"),
    ],
)
def test_dependency_bot_non_pin_change_is_not_exempt(repo: Path, name: str, after: str) -> None:
    # Codex diff review round 2: a bot-opened PR must not carry arbitrary workflow edits.
    _write(repo, name, "steps:\n  - uses: actions/checkout@aaaa\n")
    _commit(repo)
    _write(repo, name, after)
    code, text = _verdict(repo, PR_AUTHOR="dependabot[bot]", HEAD_REF="dependabot/gha/x")
    assert code == 1
    assert "class: implementation" in text


def test_dependency_bot_touching_code_is_not_exempt(repo: Path) -> None:
    _write(repo, "uv.lock", "a\nb\n")
    _write(repo, "scripts/x.py", "a = 1\nb = 2\n")
    code, text = _verdict(repo, PR_AUTHOR="dependabot[bot]", HEAD_REF="dependabot/pip/x")
    assert code == 1
    assert "class: implementation" in text


def test_flake_lock_only_passes(repo: Path) -> None:
    _write(repo, "flake.lock", "old\n")
    _commit(repo)
    _write(repo, "flake.lock", "a\nb\nc\n")
    code, text = _verdict(repo, HEAD_REF="topic")
    assert code == 0, text
    assert "class: mechanical" in text


def _delete(lock: Path) -> None:
    lock.unlink()


def _to_symlink(lock: Path) -> None:
    lock.unlink()
    lock.symlink_to("docs/page.md")


@pytest.mark.parametrize("edit", [_delete, _to_symlink])
def test_flake_lock_must_stay_a_regular_file(repo: Path, edit: Callable[[Path], None]) -> None:
    _write(repo, "flake.lock", "old\n")
    _commit(repo)
    edit(repo / "flake.lock")
    code, text = _verdict(repo, HEAD_REF="topic")
    assert code == 1
    assert "class: implementation" in text


def test_added_flake_lock_is_not_mechanical(repo: Path) -> None:
    _write(repo, "flake.lock", "new\n")
    code, text = _verdict(repo, HEAD_REF="topic")
    assert code == 1
    assert "class: implementation" in text


def test_retargeted_symlink_is_not_mechanical(repo: Path) -> None:
    (repo / "flake.lock").symlink_to("docs/page.md")
    _commit(repo)
    (repo / "flake.lock").unlink()
    (repo / "flake.lock").symlink_to("src/app.py")
    code, text = _verdict(repo, HEAD_REF="topic")
    assert code == 1
    assert "class: implementation" in text


@pytest.mark.parametrize(("name", "expected"), [("docs/page.md", 0), ("scripts/tool.py", 1)])
def test_one_line_change(repo: Path, name: str, expected: int) -> None:
    _write(repo, name, "changed\n")
    assert _verdict(repo, HEAD_REF="topic")[0] == expected


def _two_files(repo: Path) -> None:
    _write(repo, "docs/page.md", "")  # removes the one line
    _append(repo, "src/app.py", "c = 3\n")


def _empty_file(repo: Path) -> None:
    _write(repo, "docs/page.md", "changed\n")
    _write(repo, "docs/empty.md", "")


def _mode_only(repo: Path) -> None:
    (repo / "docs/page.md").chmod(0o755)


@pytest.mark.parametrize("edit", [_two_files, _empty_file, _mode_only])
def test_not_mechanical(repo: Path, edit: Callable[[Path], None]) -> None:
    edit(repo)
    code, text = _verdict(repo, HEAD_REF="topic")
    assert code == 1
    assert "class: implementation" in text


@pytest.mark.parametrize(
    "override",
    [
        {"BASE_SHA": "--output=x"},
        {"HEAD_SHA": "main"},
        {"PR_AUTHOR": "a b"},
        {"BASE_SHA": "0" * 40},
    ],
)
def test_bad_input_is_no_verdict(repo: Path, override: dict[str, str]) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    assert gate.run(_env(repo, base) | override)[0] == 2


def test_malicious_body_is_only_searched(repo: Path, tmp_path: Path) -> None:
    marker = tmp_path / "pwned"
    _code(repo)
    body = f"$(touch {marker}) `touch {marker}`; ::set-output name=x::y\n{_PLAN}"
    code, text = _verdict(repo, HEAD_REF="$(false)", PR_BODY=body)
    assert code == 0
    assert not marker.exists()
    assert "set-output" not in text


def test_entry_point_uses_the_base_checker(repo: Path, tmp_path: Path) -> None:
    scripts = tmp_path / "base" / "scripts"
    scripts.mkdir(parents=True)
    for name in ("artifact_gate", "artifact_scope", "check_artifact_approvals", "selftest_report"):
        shutil.copy(_SCRIPTS / f"{name}.py", scripts)
    package = "shared/factory-cli/factory_cli"
    shutil.copytree(_SCRIPTS.parent / package, tmp_path / "base" / package)
    # Head's checker would pass everything, and leave a marker if it were imported.
    marker = tmp_path / "imported"
    evil = (
        f"open({str(marker)!r}, 'w').close()\n"
        "STAGES = ()\nclass UnreadableError(Exception): pass\n"
        "def check(root, slug=None): return []\n"
    )
    base = _git(repo, "rev-parse", "HEAD")
    _write(repo, "scripts/check_artifact_approvals.py", evil)
    _write(repo, "check_artifact_approvals.py", evil)
    _write(repo, "scripts/artifact_scope.py", evil)
    _write(repo, "artifact_scope.py", evil)
    _write(repo, "shared/factory-cli/factory_cli/__init__.py", evil)
    _write(repo, "shared/factory-cli/factory_cli/finish.py", evil)
    _append(repo, _PLAN, "edited after approval\n")
    _commit(repo)
    summary = tmp_path / "summary.md"
    env = _env(repo, base, GITHUB_STEP_SUMMARY=str(summary))
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(scripts / "artifact_gate.py")],
        cwd=repo,
        env=env | {"PATH": str(Path(shutil.which("git") or "").parent)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 1, done.stdout + done.stderr
    assert f"{_PLAN}: changed" in done.stdout
    assert re.search(r"Finish \(advisory\): \d+ blocker", done.stdout), done.stdout
    assert summary.read_text(encoding="utf-8") == done.stdout
    assert not marker.exists()


def _declare(repo: Path, files: str) -> None:
    """Give the plan a scope, re-approve it and commit it as the PR's base."""
    plan = repo / _PLAN
    text = plan.read_text(encoding="utf-8")
    text = text.replace("status: approved\n", f"status: draft\nfiles:\n{files}", 1)
    plan.write_text(text, encoding="utf-8")
    assert approvals.approve(plan) is None
    _commit(repo)


@pytest.mark.parametrize(("mode", "expected"), [("report", 0), ("block", 1)])
def test_scope_findings(
    repo: Path, monkeypatch: pytest.MonkeyPatch, mode: str, expected: int
) -> None:
    monkeypatch.setattr(gate, "SCOPE_MODE", mode)
    _declare(repo, "  - src/app.py\n")
    _code(repo)
    _write(repo, "uv.lock", "a\nb\n")
    code, text = _verdict(repo)
    assert code == expected, text
    assert "2 finding(s)" in text
    assert "scope: uv.lock: out-of-plan" in text
    assert "scope: uv.lock: undeclared-dependency" in text
    assert ("report only" in text) == (mode == "report")


@pytest.mark.parametrize("mode", ["report", "block"])
def test_scope_within_the_plan_passes(
    repo: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    monkeypatch.setattr(gate, "SCOPE_MODE", mode)
    _declare(repo, "  - src/app.py\n")
    _code(repo)
    code, text = _verdict(repo)
    assert code == 0, text
    assert "0 finding(s)" in text


def test_plan_without_files_is_not_checked(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gate, "SCOPE_MODE", "block")
    _code(repo)
    code, text = _verdict(repo)
    assert code == 0, text
    assert "scope not declared; not checked" in text


def test_scope_sees_both_sides_of_a_workflow_rename_despite_head_attributes(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gate, "SCOPE_MODE", "report")  # detection, not the exit code
    old, new = ".github/workflows/[a].yml", ".github/workflows/b.yml"
    _write(repo, old, "steps:\n  - uses: actions/checkout@aaaa\n")
    _declare(repo, f"  - {old}\n  - {new}\n  - .gitattributes\n")
    (repo / old).rename(repo / new)
    _write(repo, ".gitattributes", "*.yml binary\n")
    code, text = _verdict(repo)
    assert code == 0, text
    assert f"scope: {old}: undeclared-dependency" in text
    assert f"scope: {new}: undeclared-dependency" in text


def _break_scope_git(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the git calls of the scope check, and only those, fail."""
    real = gate._git

    def broken(head: Path, *args: str, errors: str = "replace") -> str:
        if errors == "strict":
            raise subprocess.CalledProcessError(128, "git diff")
        return real(head, *args, errors=errors)

    monkeypatch.setattr(gate, "_git", broken)


@pytest.mark.parametrize(
    ("mode", "approved", "expected"),
    [("report", True, 0), ("report", False, 1), ("block", True, 2)],
)
def test_scope_error(
    repo: Path, monkeypatch: pytest.MonkeyPatch, mode: str, approved: bool, expected: int
) -> None:
    monkeypatch.setattr(gate, "SCOPE_MODE", mode)
    _declare(repo, "  - src/app.py\n")
    _break_scope_git(monkeypatch)
    _code(repo)
    if not approved:
        _append(repo, _PLAN, "edited after approval\n")
    code, text = _verdict(repo)
    assert code == expected, text
    assert "git diff" in text
    assert ("Scope (report only): unavailable — " in text) == (mode == "report")
    assert (f"{_PLAN}: changed" in text) == (not approved)


@pytest.mark.parametrize(("mode", "expected"), [("report", 0), ("block", 2)])
def test_undecodable_path_makes_scope_unavailable(
    repo: Path, monkeypatch: pytest.MonkeyPatch, mode: str, expected: int
) -> None:
    monkeypatch.setattr(gate, "SCOPE_MODE", mode)
    _declare(repo, "  - src/app.py\n")
    try:
        _write(repo, os.fsdecode(b"src/bad\xff.py"), "a\nb\n")
    except OSError:
        pytest.skip("the filesystem refuses non-UTF-8 names")
    code, text = _verdict(repo)
    assert code == expected, text
    assert "can't decode byte 0xff" in text


def test_finish_is_report_only(repo: Path) -> None:
    """#3985: blockers are shown and never change the verdict, nor does a broken ledger."""
    _code(repo)
    code, text = _verdict(repo)
    assert code == 0, text
    assert "Finish (advisory): 1 blocker(s)" in text
    assert "finish: plan has no recognised step under Steps" in text

    row = [
        "pilot",
        "invariant",
        "p",
        '["scripts"]',
        "",
        '["true"]',
        "sampled",
        "verify/red/pilot.txt",
        "unchecked",
        "",
        "",
    ]
    header = "id kind property covers covers_hash command level red status checked_at commit"
    _write(repo, "verify/ledger.tsv", "\t".join(header.split()) + "\n" + "\t".join(row) + "\n")
    _write(repo, "scripts/tool.py", "x = 2\n")
    code, text = _verdict(repo)
    assert (code, "finish: ledger: pilot: unchecked" in text) == (0, True), text

    # a parser error outside the usual exception types stays advisory too
    row[5] = "[" * 100_000
    _write(repo, "verify/ledger.tsv", "\t".join(header.split()) + "\n" + "\t".join(row) + "\n")
    _write(repo, "scripts/tool.py", "x = 3\n")
    code, text = _verdict(repo)
    assert (code, "Finish (advisory): unavailable (RecursionError)" in text) == (0, True), text

    _write(repo, "src/app.py", "a = 5\n")
    _write(repo, "verify/ledger.tsv", "not a ledger\n")
    code, text = _verdict(repo)
    assert (code, "Finish (advisory): unavailable (VerificationError)" in text) == (0, True)


def test_a_slow_finish_check_is_stopped(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """#3985: PR text cannot make the job itself time out, which would change the verdict."""

    def slow(*_: object) -> tuple[list[str], str]:
        with contextlib.suppress(ValueError, OSError):  # as verification.check_pr does
            time.sleep(20)
        return [], ""

    _code(repo)
    monkeypatch.syspath_prepend(str(_SCRIPTS.parent / "shared" / "factory-cli"))
    monkeypatch.setattr("factory_cli.finish.finish", slow)
    monkeypatch.setattr(gate, "_FINISH_SECONDS", 1)
    code, text = _verdict(repo)
    assert (code, "Finish (advisory): unavailable (_TooSlowError)" in text) == (0, True), text


def test_finish_blockers_are_capped(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """#3985: PR text decides the blocker count, so the section shows a fixed number."""
    _code(repo)
    monkeypatch.syspath_prepend(str(_SCRIPTS.parent / "shared" / "factory-cli"))
    blockers = [f"b{n}" for n in range(31)]
    monkeypatch.setattr("factory_cli.finish.finish", lambda *_: (blockers, ""))
    code, text = _verdict(repo)
    assert code == 0, text
    assert "Finish (advisory): 31 blocker(s)" in text
    assert "finish: b19" in text
    assert "finish: b20" not in text
    assert "finish: 11 more blocker(s) not shown" in text
