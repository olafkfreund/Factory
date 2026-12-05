"""Exercise the finish check on plan text and on one temporary Git repository."""

from __future__ import annotations

import inspect
import json
import os
from pathlib import Path
from typing import Any

import pytest
from factory_cli import mcp_server
from factory_cli.__main__ import main
from factory_cli.finish import check_plan, operate_finish
from factory_cli.verification import git_bytes

SLUG = "2026-01-01-1-demo"
CLEAN = [
    "- 1 red: `pytest -q` → the new case failed",
    "- 1: `pytest -q` → passed, see scripts/a.py",
    "- 2: 15 files reformatted",
]


def no(_: str) -> bool:
    return False


def plan(evidence: str, triage: str = "", steps: str = "1. Do it\n", front: str = "") -> str:
    return (
        f"---\nstatus: approved\n{front}---\n\n# Plan\n\n## Steps\n\n{steps}\n"
        f"## Deviations\n\n### Implementation evidence\n\n{evidence}\n"
        f"## Review triage\n\n{triage}"
    )


@pytest.mark.parametrize(
    ("evidence", "blocker"),
    [
        ("", "step 1: no evidence line"),
        ("- 1: done\n", 'step 1: no checkable evidence: "done"'),
        ("- 1 red: `pytest` → failed\n", "step 1: no evidence line"),
        ("- 1: see 123.txt\n", 'step 1: no checkable evidence: "see 123.txt"'),
        ("- 1: version 1.2.3\n", 'step 1: no checkable evidence: "version 1.2.3"'),
        ("- 1: 123%word\n", 'step 1: no checkable evidence: "123%word"'),
        ("~~~\n- 1: `x` → ok\n~~~\n", "step 1: no evidence line"),
        ("```\n- 1: `x` → ok\n```\n", "step 1: no evidence line"),
        ("````\n```\n- 1: `x` → ok\n```\n````\n", "step 1: no evidence line"),
        ("~~~\n```\n- 1: `x` → ok\n~~~\n", "step 1: no evidence line"),
        ("```\n```python\n- 1: `x` → ok\n```\n", "step 1: no evidence line"),
    ],
)
def test_step_without_checkable_evidence_blocks(evidence: str, blocker: str) -> None:
    assert check_plan(plan(evidence), no, no)["blockers"] == [blocker]


def test_numbering_gap_and_missing_steps_block() -> None:
    gap = check_plan(plan("- 1: 1 passed\n- 3: 1 passed\n", steps="1. a\n3. b\n"), no, no)
    assert gap["blockers"] == ["steps are not numbered 1 to n: 1, 3"]
    assert check_plan(plan("", steps=""), no, no)["blockers"] == ["no steps under ## Steps"]


@pytest.mark.parametrize(
    "text",
    [
        "`pytest -q` → passed",
        "`pytest -q` -> passed",
        "see (scripts/a.py).",
        "commit abcdef1",
        "15 files",
        "exit 1.",
        "33%",
    ],
)
def test_each_checkable_form_closes_a_step(text: str) -> None:
    result = check_plan(plan(f"- 1: {text}\n"), "scripts/a.py".__eq__, "abcdef1".__eq__)
    assert result["blockers"] == []
    assert result["warnings"] == []


@pytest.mark.parametrize(
    ("triage", "blocker"),
    [
        ("- codex r1: 1 finding\n", "codex r1: 1 finding(s) declared, missing F1"),
        (
            "- codex r1: 999999999999 findings\n- codex r1 F2 thing => fixed (x)\n",
            "codex r1: 999999999999 finding(s) declared, missing F1, F3, F4, F5, F6, …",
        ),
        ("- codex r1: 1 finding\n- codex r1 F1 no outcome\n", "codex r1 F1: no valid outcome"),
        ("- codex r1 F1 thing => fixed (x)\n", "codex r1: findings without a round line"),
        (
            "- codex r1: 1 finding\n- codex r1: not obtained (quota)\n",
            "codex r1: duplicate round line",
        ),
        (
            "- codex r1: 1 finding\n"
            "- codex r1 F1 [blocker] thing => rejected: duplicate => deferred: #12\n",
            "codex r1 F1: a [blocker] finding cannot be deferred",
        ),
        (
            "- codex r1: 1 finding\n- codex r1 F1 [blocker] thing => deferred: #12\n",
            "codex r1 F1: a [blocker] finding cannot be deferred",
        ),
    ],
)
def test_triage_blockers(triage: str, blocker: str) -> None:
    assert check_plan(plan("- 1: 1 passed\n", triage), no, no)["blockers"] == [blocker]


def test_outcomes_are_counted_and_may_contain_an_arrow() -> None:
    triage = (
        "- codex r1: 3 findings\n"
        "- codex r1 F1 one => fixed (a => b)\n"
        "- codex r1 F2 two => rejected: x => y is intended\n"
        "- codex r1 F3 three => deferred: #12\n"
    )
    result = check_plan(plan("- 1: 1 passed\n", triage), no, no)
    assert result["blockers"] == []
    assert [f["outcome"] for f in result["findings"]] == ["fixed", "rejected", "deferred"]
    for bad in ("fixed ()", "rejected: ", "deferred: #", "deferred: #1 later", "done"):
        line = f"- codex r1: 1 finding\n- codex r1 F1 one => {bad}\n"
        assert check_plan(plan("- 1: 1 passed\n", line), no, no)["blockers"] == [
            "codex r1 F1: no valid outcome"
        ]


def test_commits_are_looked_up_only_when_nothing_else_closes_the_line() -> None:
    asked: list[str] = []
    evidence = "- 1: `pytest` → ok at abcdef1 abcdef2\n- 2: merged as abcdef3\n"
    result = check_plan(
        plan(evidence, steps="1. One\n2. Two\n"), no, lambda sha: asked.append(sha) is None
    )
    assert (result["blockers"], asked) == ([], ["abcdef3"])


def test_warnings_do_not_block() -> None:
    result = check_plan(
        plan(
            "- 1: `x` → ok\n- 1: done\n- 9: `x` → ok\n",
            "- codex-diff r1: not obtained (quota)\n- what is this\n",
            front="reviewers:\n  - codex (diff) # why\n  - gemini\n",
        ),
        no,
        no,
    )
    assert result["blockers"] == []
    assert result["warnings"] == [
        'step 1: evidence is not checkable: "done"',
        "evidence for unknown step 9: - 9: `x` → ok",
        "unrecognized triage line: - what is this",
        "reviewer gemini: no round line",
    ]


def test_real_plan_has_one_uncheckable_line() -> None:
    path = Path(__file__).parents[3] / "plan/2026-12-04-3983-verification-mutation.md"
    result = check_plan(path.read_text(encoding="utf-8"), no, no)
    assert result["blockers"] == []
    assert len(result["warnings"]) == 1
    assert "Invoked the actual MCP" in result["warnings"][0]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git_bytes(tmp_path, "init", "-q")
    git_bytes(tmp_path, "config", "user.name", "Finish Fixture")
    git_bytes(tmp_path, "config", "user.email", "fixture@example.invalid")
    (tmp_path / "plan").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/a.py").write_text("a = 1\n")
    write_plan(tmp_path, "\n".join(CLEAN) + "\n")
    return tmp_path


def write_plan(root: Path, evidence: str) -> None:
    triage = "- codex r1: 1 finding\n- codex r1 F1 thing => deferred: #12\n"
    (root / f"plan/{SLUG}.md").write_text(plan(evidence, triage, steps="1. Do it\n2. Format\n"))
    git_bytes(root, "add", "-A")
    git_bytes(root, "commit", "-qm", "finish fixture")
    git_bytes(root, "update-ref", "refs/remotes/origin/main", "HEAD")


def test_operate_finish_judges_head(repo: Path) -> None:
    result, code = operate_finish(repo, f"plan/{SLUG}.md")
    assert code == 0, result
    assert result["warnings"] == []
    assert all(f"  {line}\n" in result["summary"] for line in CLEAN)
    blob = git_bytes(repo, "rev-parse", "HEAD:scripts/a.py").decode()[:12]
    assert f"    - scripts/a.py (blob {blob})\n" in result["summary"]
    assert "- `pytest -q`\n- verification ledger: touched rows hold\n" in result["summary"]
    assert "- fixed 0, rejected 0, deferred 1\n" in result["summary"]
    assert result["summary"].endswith("### Still open\n- codex r1 F1 thing => deferred: #12\n")
    # Working files are not judged: only the warning changes.
    (repo / f"plan/{SLUG}.md").write_text("emptied")
    again, code = operate_finish(repo, SLUG)
    assert (code, again["blockers"]) == (0, [])
    assert again["warnings"] == ["uncommitted changes are not judged"]
    assert "- warning: uncommitted changes are not judged\n" in again["summary"]


def test_operate_finish_blocks_on_a_bare_done(repo: Path) -> None:
    write_plan(repo, "- 1: done\n- 2: 15 files\n")
    result, code = operate_finish(repo, SLUG)
    assert code == 1
    assert result["blockers"] == ['step 1: no checkable evidence: "done"']
    assert '### Still open\n- step 1: no checkable evidence: "done"\n' in result["summary"]


@pytest.mark.parametrize(
    ("slug", "base"),
    [(SLUG, "--output=x"), ("../x", "origin/main"), ("2026-01-01-9-absent", "origin/main")],
)
def test_operate_finish_refuses_bad_input(repo: Path, slug: str, base: str) -> None:
    result, code = operate_finish(repo, slug, base)
    assert code == 2
    assert set(result) == {"error"}


def test_cli_exit_codes_and_summary(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["finish", "check", SLUG], cwd=repo) == 0
    assert json.loads(capsys.readouterr().out)["blockers"] == []
    assert main(["finish", "check", SLUG, "--summary"], cwd=repo) == 0
    printed = capsys.readouterr().out
    assert printed.startswith(f"## Finish check: {SLUG} @ ")
    assert "\n### Asks closed\n- Step 1: " in printed
    assert "\n### Still open\n" in printed
    write_plan(repo, "- 1: done\n- 2: 15 files\n")
    assert main(["finish", "check", SLUG], cwd=repo) == 1
    blocked = capsys.readouterr()
    assert json.loads(blocked.out)["blockers"] == ['step 1: no checkable evidence: "done"']
    assert blocked.err == ""
    assert main(["finish", "check", "../x", "--summary"], cwd=repo) == 2
    refused = capsys.readouterr()
    assert (refused.out, set(json.loads(refused.err))) == ("", {"error"})


def test_mcp_tool_takes_only_a_slug_and_writes_nothing(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Stub:
        def __init__(self) -> None:
            self.tools: dict[str, Any] = {}

        def add_tool(self, fn: Any, *, name: str, description: str) -> None:
            _ = description
            self.tools[name] = fn

    server = Stub()
    monkeypatch.setattr(mcp_server, "_create_mcp_server", lambda _name: server)
    monkeypatch.chdir(repo)
    mcp_server.build_mcp_server()
    monkeypatch.chdir(repo.parent)
    tool = server.tools["finish_check"]
    assert list(inspect.signature(tool).parameters) == ["slug"]
    # A newer mtime on unchanged content is what makes a plain `git status` rewrite the index.
    os.utime(repo / "scripts/a.py", (2_000_000_000, 2_000_000_000))

    def state() -> tuple[bytes, bytes]:
        status = git_bytes(repo, "--no-optional-locks", "status", "--porcelain")
        return status, (repo / ".git/index").read_bytes()

    before = state()
    outcome = json.loads(tool(SLUG))
    assert (outcome["exit_code"], outcome["blockers"], outcome["warnings"]) == (0, [], [])
    assert outcome["summary"][2] == "### Asks closed"
    assert "### Still open" in outcome["summary"]
    assert state() == before
