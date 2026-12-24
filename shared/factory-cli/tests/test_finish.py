"""One test per finish-check refusal: each fails when only that refusal is removed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from factory_cli import mcp_server
from factory_cli.__main__ import main
from factory_cli.finish import check
from factory_cli.verification import git_bytes, operate
from test_verification import KEY, commit, repo  # noqa: F401 - the ledger fixture

SLUG = "2026-01-01-1-demo"
TRIAGED = "- agy-diff r1: 1 finding\n- agy-diff r1 F1 naming => rejected: house style\n"


def head_sha(root: Path) -> str:
    return git_bytes(root, "rev-parse", "HEAD").decode().strip()


def write(root: Path, name: str, text: str) -> None:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text)


def touch_code(root: Path) -> str:
    with (root / "scripts/check.py").open("a") as stream:
        stream.write("# change\n")
    return commit(root)


def run_ledger(root: Path) -> None:
    assert operate(root, "run", KEY, "Reviewed the fixture and check")[1] == 0
    commit(root)


def plan(
    root: Path,
    evidence: str,
    triage: str = TRIAGED,
    steps: str = "1. Code.\n### Detail\n2. Check.\n",
) -> None:
    write(
        root,
        f"plan/{SLUG}.md",
        "---\nreviewers:\n  - agy (diff)  # one reason\n---\n\n"
        f"## Steps\n\n{steps}\n```\n3. fenced\n```\n\n## Deviations\n\n"
        f"### Evidence\n\n{evidence}\n### Review triage\n\n{triage}\n"
        "## Post-merge\n\n- watch the gate\n",
    )
    commit(root)


@pytest.fixture
def change(repo: Path) -> tuple[Path, str, str]:  # noqa: F811
    """(root, base, work commit): a code change with a ledger row run on it."""
    base = commit(repo)
    work = touch_code(repo)
    run_ledger(repo)
    return repo, base, work


def closed(work: str) -> str:
    return f"- 1: {work}\n- 2: ledger {KEY}\n"


def refused(root: Path, base: str, *blockers: str) -> None:
    assert check(root, SLUG, base) == (1, list(blockers), "")


def test_ready_summary_quotes_the_evidence(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    claims = (
        "- O1: done\n- 2: `pytest` -> 3 passed\n"
        "- 2 red: `pytest` -> 1 failed\n- 2 red: deadbeef1234 failed\n"
    )
    plan(root, closed(work[:12]) + claims)
    code, blockers, summary = check(root, SLUG, base)
    assert (code, blockers) == (0, [])
    for text in (
        "- Limit: only ledger rows go stale; a cited commit is not checked for staleness.",
        "- Limit: `O<n>` outcomes are not gated.",
        "- Step 2: Check.",
        "### Outcomes (not gated)\n- O1: done [as written, not checked]",
        f"{work[:12]} [commit: ledger fixture]",
        f"ledger {KEY} [ledger holds at {work[:12]}",
        "`pytest` -> 3 passed [as written, not checked]",
        "red: `pytest` -> 1 failed",
        "naming => rejected: house style",
        "- watch the gate",
    ):
        assert text in summary


def test_a_long_deferred_finding_stays_open(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    finding = f"- agy-diff r1 F1 quotes => deferred: #1 {'x' * 200} => "
    for outcome, listed in (("deferred: #7", True), ("fixed (abc1234)", False)):
        plan(root, closed(work), triage=f"- agy-diff r1: 1 finding\n{finding}{outcome}\n")
        code, _, summary = check(root, SLUG, base)
        assert code == 0
        assert f" => {outcome}" in summary
        assert (f" => {outcome}" in summary.partition("### Still open")[2]) is listed


def test_refuses_a_plan_that_is_not_committed(change: tuple[Path, str, str]) -> None:
    root, base, _ = change
    refused(root, base, f"plan/{SLUG}.md is not committed")


def test_refuses_steps_that_are_not_numbered_1_to_n(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, f"- 1: {work}\n- 3: {work}\n", steps="1. a\n3. b\n")
    refused(root, base, "plan has no steps numbered 1 to n")


@pytest.mark.parametrize("claim", ["done", "42", "`pytest` -> 3 passed", "scripts/check.py"])
def test_refuses_a_step_closed_only_by_plan_text(change: tuple[Path, str, str], claim: str) -> None:
    root, base, work = change
    plan(root, f"- 1: {work}\n- 2: {claim}\n")
    refused(root, base, "step 2 has no ledger row or commit as evidence")


def test_refuses_an_unknown_ledger_row(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work) + "- 1: ledger nope\n")
    refused(root, base, "evidence 1: no such ledger row: ledger nope")


def test_refuses_a_stale_ledger_row(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    touch_code(root)
    plan(root, f"- 1: {work}\n- 2: {work}\n- 1: ledger {KEY}\n")
    stale = f"evidence 1: ledger row is stale: ledger {KEY}"
    refused(root, base, stale, f"ledger: {KEY}: stale")


def test_refuses_a_ledger_row_run_before_this_change(change: tuple[Path, str, str]) -> None:
    root, _, _ = change
    base = head_sha(root)
    write(root, "docs.md", "new\n")
    work = commit(root)
    plan(root, closed(work))
    refused(
        root,
        base,
        f"evidence 2: ledger row was not run on a commit of this change: ledger {KEY}",
        "step 2 has no ledger row or commit as evidence",
    )


def test_refuses_a_ledger_row_covering_nothing_touched(repo: Path) -> None:  # noqa: F811
    base = commit(repo)
    write(repo, "docs.md", "new\n")
    work = commit(repo)
    run_ledger(repo)
    plan(repo, closed(work) + f"- 1: {work}\n")
    refused(
        repo,
        base,
        f"evidence 2: ledger row covers nothing this change touches: ledger {KEY}",
        "step 2 has no ledger row or commit as evidence",
    )


def test_refuses_an_unknown_commit(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work) + "- 1: deadbeef1234\n")
    refused(root, base, "evidence 1: no such commit: deadbeef1234")


def test_refuses_a_commit_from_outside_the_change(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work) + f"- 1: {base}\n")
    refused(root, base, f"evidence 1: commit is not part of this change: {base}")


def test_refuses_a_commit_that_only_edits_artifacts(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    write(root, "intent/note.md", "approve\n")
    approval = commit(root)
    plan(root, closed(work) + f"- 1: {approval}\n")
    refused(
        root,
        base,
        f"evidence 1: commit changes no file that this change still changes: {approval}",
    )


def test_refuses_more_citations_than_the_limit(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work) + f"- 1: {work}\n" * 63)
    refused(root, base, "more than 64 citations")


@pytest.mark.parametrize(
    "finding",
    [
        "naming",
        "naming => later",
        "[blocker] data loss => deferred: #9",
    ],
)
def test_refuses_an_untriaged_finding(change: tuple[Path, str, str], finding: str) -> None:
    root, base, work = change
    plan(root, closed(work), triage=f"- agy-diff r1: 1 finding\n- agy-diff r1 F1 {finding}\n")
    refused(root, base, f"untriaged finding: agy-diff r1 F1 {finding}")


def test_refuses_an_unrecognized_triage_line(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work), triage=TRIAGED + "- the parser drops rows\n")
    refused(root, base, "unrecognized triage line: - the parser drops rows")


@pytest.mark.parametrize(
    "line", ["1. [blocker] x", "* [blocker] x", "  - agy-diff r1 F2 [blocker] x", "none"]
)
def test_refuses_a_finding_in_another_form(change: tuple[Path, str, str], line: str) -> None:
    root, base, work = change
    plan(root, closed(work), triage=TRIAGED + line + "\n")
    refused(root, base, f"unrecognized triage line: {line}")


@pytest.mark.parametrize("part", ["steps", "evidence", "review triage"])
def test_refuses_an_html_comment(change: tuple[Path, str, str], part: str) -> None:
    root, base, work = change
    texts = {"steps": "1. a\n2. b\n", "evidence": closed(work), "review triage": TRIAGED}
    texts[part] += "   <!-- hidden\n   -->\n" if part != "review triage" else "<!-- hidden -->\n"
    plan(root, texts["evidence"], texts["review triage"], texts["steps"])
    assert f"HTML comment under {part}" in check(root, SLUG, base)[1]


@pytest.mark.parametrize("first", ["--- ", "\ufeff---"])
def test_refuses_a_plan_whose_frontmatter_is_not_read(
    change: tuple[Path, str, str], first: str
) -> None:
    root, base, work = change
    plan(root, closed(work), triage="")
    path = root / "plan" / f"{SLUG}.md"
    path.write_text(first + path.read_text(encoding="utf-8")[3:], encoding="utf-8")
    commit(root)
    refused(root, base, "plan has no frontmatter")


def test_refuses_a_round_without_a_reason(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    line = "- agy-diff r1: not obtained (  )"
    plan(root, closed(work), triage=line + "\n")
    assert f"unrecognized triage line: {line}" in check(root, SLUG, base)[1]


def test_refuses_a_round_recorded_twice(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work), triage=TRIAGED + "- agy-diff r1: 1 finding\n")
    refused(root, base, "agy-diff r1: round recorded twice")


def test_refuses_a_huge_declared_count(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work), triage="- agy-diff r1: 9999 findings\n")
    refused(root, base, "agy-diff r1: findings do not match the declared count")
    line = f"- agy-diff r1: {'9' * 5000} findings"
    plan(root, closed(work), triage=line + "\n")
    assert check(root, SLUG, base)[0] == 1


def test_refuses_an_unclosed_code_fence(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work), triage=TRIAGED + "```\n- agy-diff r2: 1 finding\n")
    refused(root, base, "plan has a code fence that never closes")


def rewrite(root: Path, old: str, new: str) -> None:
    path = root / f"plan/{SLUG}.md"
    path.write_text(path.read_text().replace(old, new))
    commit(root)


def test_refuses_inline_reviewers(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work))
    rewrite(root, "reviewers:\n  - agy (diff)  # one reason", "reviewers: [agy (diff)]")
    refused(root, base, "reviewers must be a block list, one '- ' line each")


def test_reads_past_comments_and_closed_headings(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work), triage="- junk\n")
    rewrite(root, "  - agy (diff)", "# why\n  - agy (diff)")
    rewrite(root, "### Review triage", "  ### Review triage ###")
    refused(
        root,
        base,
        "unrecognized triage line: - junk",
        "no review round recorded for agy-diff",
    )


def test_a_step_after_a_nested_subsection_still_counts(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    steps = "1. Code.\n### Step evidence\n\n### More\n2. Check.\n"
    plan(root, closed(work), steps=steps)
    rewrite(root, f"- 2: ledger {KEY}\n", "")
    refused(
        root,
        base,
        "section heading under steps: ### Step evidence",
        "step 2 has no ledger row or commit as evidence",
    )


@pytest.mark.parametrize("title", ["Post-merge", "Evidence"])
def test_a_heading_inside_steps_hides_no_step(change: tuple[Path, str, str], title: str) -> None:
    root, base, work = change
    plan(root, closed(work), steps=f"1. Code.\n### Step 2: {title}\n2. Check.\n")
    rewrite(root, f"- 2: ledger {KEY}\n", "")
    blockers = check(root, SLUG, base)[1]
    assert "step 2 has no ledger row or commit as evidence" in blockers
    assert f"section heading under steps: ### Step 2: {title}" in blockers


def test_a_title_is_never_a_section(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work), triage=TRIAGED)
    rewrite(root, "## Steps", "# Plan: a summary built from evidence\n\n## Steps")
    code, blockers, _ = check(root, SLUG, base)
    assert (code, blockers) == (0, [])


def test_a_heading_inside_triage_hides_no_finding(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work), triage=TRIAGED + "#### Post-merge\n- agy-diff r1 F2 open\n")
    blockers = check(root, SLUG, base)[1]
    assert "untriaged finding: agy-diff r1 F2 open" in blockers


def test_reads_a_reviewer_written_with_a_tab(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work), triage="")
    rewrite(root, "  - agy (diff)", "  -\tagy (diff)")
    refused(root, base, "no review round recorded for agy-diff")


def test_refuses_a_reviewers_line_it_cannot_read(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work), triage="")
    rewrite(root, "  - agy (diff)", "  -agy (diff)")
    refused(root, base, "unrecognized reviewers line:   -agy (diff)  # one reason")


def test_extra_spaces_do_not_hide_a_blocker(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    line = "- agy-diff r1 F1  [blocker] x => deferred: #9"
    plan(root, closed(work), triage=f"- agy-diff r1: 1 finding\n{line}\n")
    refused(root, base, f"untriaged finding: {line[2:]}")


@pytest.mark.parametrize(
    "item", ["`ledger` nope", "ledger nope now", "deadbeef1234 fix", "DEADBEEF1"]
)
def test_refuses_a_malformed_citation(change: tuple[Path, str, str], item: str) -> None:
    root, base, work = change
    plan(root, closed(work) + f"- 1: {item}\n")
    refused(root, base, f"evidence 1: malformed citation: {item}")


def test_backticks_around_a_ledger_citation_are_checked(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work) + "- 1: `ledger nope`\n")
    refused(root, base, "evidence 1: no such ledger row: `ledger nope`")


def test_a_red_line_closes_nothing(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, f"- 1: {work}\n- 2 red: {work}\n")
    refused(root, base, "step 2 has no ledger row or commit as evidence")


def test_quoted_plan_text_is_printable_and_bounded(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work), triage=TRIAGED + "\x1b[2J" + "x" * 500 + "\n")
    refused(root, base, "unrecognized triage line: ?[2J" + "x" * 156)


def test_refuses_uncommitted_changes(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work))
    write(root, "graphify-out/graph.json", "{}\n")
    commit(root)
    write(root, "graphify-out/graph.json", "[]\n")
    assert check(root, SLUG, base)[0] == 0
    write(root, "scripts/check.py", "changed\n")
    refused(root, base, "working tree has uncommitted changes")


def test_any_failure_is_an_error_not_a_verdict(
    change: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    root, base, _ = change

    def boom(*_args: object) -> None:
        raise RecursionError("deep")

    monkeypatch.setattr("factory_cli.finish.finish", boom)
    assert check(root, SLUG, base) == (2, ["RecursionError: deep"], "")


def test_refuses_a_listed_reviewer_without_a_round(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work), triage="")
    refused(root, base, "no review round recorded for agy-diff")


def test_refuses_fewer_findings_than_declared(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work), triage="- agy-diff r1: 2 findings\n- agy-diff r1 F1 a => fixed (x)\n")
    refused(root, base, "agy-diff r1: findings do not match the declared count")


def test_refuses_a_touched_ledger_row_nobody_cited(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    touch_code(root)
    plan(root, f"- 1: {work}\n- 2: {work}\n")
    refused(root, base, f"ledger: {KEY}: stale")


def test_bad_slug_and_bad_base_are_errors(change: tuple[Path, str, str]) -> None:
    root, base, _ = change
    assert check(root, "../x", base) == (2, ["invalid slug"], "")
    assert check(root, SLUG, "--help")[0] == 2


def mcp_check(root: Path, monkeypatch: pytest.MonkeyPatch, slug: str = SLUG) -> Any:
    tools: dict[str, Any] = {}

    class Stub:
        def add_tool(self, fn: Any, *, name: str, description: str) -> None:
            _ = description
            tools[name] = fn

    monkeypatch.chdir(root)
    monkeypatch.setattr(mcp_server, "_create_mcp_server", lambda _name: Stub())
    mcp_server.build_mcp_server()
    return json.loads(tools["finish_check"](slug))


def test_cli_and_mcp_give_the_whole_summary_when_ready(
    change: tuple[Path, str, str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, base, work = change
    git_bytes(root, "update-ref", "refs/remotes/origin/main", base)
    plan(root, closed(work))
    lines = check(root, SLUG)[2].splitlines()
    assert len(lines) > 5
    assert main(["finish", SLUG], cwd=root) == 0
    out = capsys.readouterr()
    assert (out.out.splitlines(), out.err) == (lines, "")
    assert mcp_check(root, monkeypatch) == {"exit_code": 0, "blockers": [], "summary": lines}


def test_cli_and_mcp_give_no_summary_when_refused(
    change: tuple[Path, str, str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, base, work = change
    git_bytes(root, "update-ref", "refs/remotes/origin/main", base)
    plan(root, f"- 1: {work}\n", triage="")
    blockers = [
        "step 2 has no ledger row or commit as evidence",
        "no review round recorded for agy-diff",
    ]
    assert main(["finish", SLUG], cwd=root) == 1
    out = capsys.readouterr()
    assert (out.out, out.err.splitlines()) == ("", blockers)
    assert mcp_check(root, monkeypatch) == {"exit_code": 1, "blockers": blockers, "summary": None}


def test_cli_and_mcp_give_no_verdict_for_a_bad_slug(
    change: tuple[Path, str, str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, base, _ = change
    git_bytes(root, "update-ref", "refs/remotes/origin/main", base)
    assert main(["finish", "../x"], cwd=root) == 2
    out = capsys.readouterr()
    assert (out.out, out.err) == ("", "invalid slug\n")
    result = mcp_check(root, monkeypatch, "../x")
    assert result == {"exit_code": 2, "blockers": ["invalid slug"], "summary": None}


@pytest.mark.parametrize("steps", ["", "1) Code.\n2) Check.\n", "Code, then check.\n"])
def test_refuses_a_plan_without_a_recognised_step(
    change: tuple[Path, str, str], steps: str
) -> None:
    root, base, work = change
    plan(root, closed(work), steps=steps)
    blockers = check(root, SLUG, base)[1]
    assert blockers[0] == "plan has no recognised step under Steps"
    assert check(root, SLUG, base)[::2] == (1, "")


@pytest.mark.parametrize(
    "line",
    [
        "3) Ship.",
        "- Ship.",
        "* Ship.",
        "+ Ship.",
        "3.Ship.",
        "3.\tShip.",
        "3.",
        "-\tShip.",
        "### Step 3: Ship",
        "#### 3. Ship",
    ],
)
def test_refuses_a_step_in_another_form(change: tuple[Path, str, str], line: str) -> None:
    root, base, work = change
    plan(root, closed(work), steps=f"1. Code.\n   - a detail\n2. Check.\n{line}\n")
    refused(root, base, "unrecognized step line: " + line.replace("\t", "?"))


@pytest.mark.parametrize("outcome", ["fixed ()", "fixed (  )", "rejected:", "rejected:   "])
def test_refuses_a_blank_outcome(change: tuple[Path, str, str], outcome: str) -> None:
    root, base, work = change
    triage = f"- agy-diff r1: 1 finding\n- agy-diff r1 F1 x => {outcome}\n"
    plan(root, closed(work), triage=triage)
    refused(root, base, f"untriaged finding: agy-diff r1 F1 x => {outcome.rstrip()}")


def test_a_fix_outcome_is_quoted_as_not_checked(change: tuple[Path, str, str]) -> None:
    root, base, work = change
    plan(root, closed(work), triage="- agy-diff r1: 1 finding\n- agy-diff r1 F1 x => fixed (y)\n")
    summary = check(root, SLUG, base)[2]
    assert "- agy-diff r1 F1 x => fixed (y) [fix as written, not checked]" in summary


def test_reviewer_items_with_trailing_comments_are_read(change: tuple[Path, str, str]) -> None:
    """The frontmatter of this feature's own plan."""
    root, base, work = change
    rounds = "- agy-plan r1: 0 findings\n- agy-diff r1: 0 findings\n"
    plan(root, closed(work), triage=rounds)
    rewrite(
        root,
        "  - agy (diff)  # one reason",
        "  - agy (plan) # heavy steps; independent read before approval\n"
        "  - agy (diff) # every task gets a diff review, by a provider other than the implementer",
    )
    assert check(root, SLUG, base)[:2] == (0, [])
