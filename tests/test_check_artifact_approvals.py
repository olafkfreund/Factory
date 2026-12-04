#!/usr/bin/env python3
"""Cover for the content-bound artifact approval gate (Factory#3948)."""

from __future__ import annotations

import os
from pathlib import Path

# scripts/ is put on sys.path by tests/conftest.py.
import check_artifact_approvals as gate
import pytest

_SLUG = "2026-01-01-1-demo"
_PLAN_HEAD = """---
status: draft
issue: 1
spec: spec/2026-01-01-1-demo.md  # the predecessor
coders:
  1: coder  # why: this one
  1-6: coder
reviewers:
  - codex  # plan review
# a commented line
---
"""
_PLAN_BODY = """
# Plan

status: approved

## Steps

1. one step

## Tests

run them
"""


def _path(root: Path, stage: str) -> Path:
    return root / stage / f"{_SLUG}.md"


def _write(root: Path, stage: str, text: str) -> None:
    _path(root, stage).write_bytes(text.encode())


def _read(root: Path, stage: str) -> str:
    return _path(root, stage).read_bytes().decode()


def _edit(root: Path, stage: str, old: str, new: str) -> None:
    text = _read(root, stage)
    assert old in text
    _write(root, stage, text.replace(old, new, 1))


def _drafts(root: Path) -> Path:
    for stage in gate.STAGES:
        (root / stage).mkdir()
    _write(root, "intent", "---\nstatus: draft\nissue: 1\n---\n\n# Intent\n\nwhy\n")
    _write(
        root,
        "spec",
        f"---\nstatus: draft\nintent: intent/{_SLUG}.md\n---\n\n# Spec\n\nwhat\n",
    )
    _write(root, "plan", _PLAN_HEAD + _PLAN_BODY)
    return root


def _approve(root: Path, stage: str, *extra: str) -> int:
    return int(gate.main(["--approve", str(_path(root, stage)), *extra]))


def _rules(root: Path) -> list[tuple[str, str]]:
    return [(f.path.split("/")[0], f.rule) for f in gate.check(root)]


@pytest.fixture
def drafts(tmp_path: Path) -> Path:
    return _drafts(tmp_path)


@pytest.fixture
def approved(drafts: Path) -> Path:
    for stage in gate.STAGES:
        assert _approve(drafts, stage) == 0
    return drafts


def test_builtin_self_test_passes() -> None:
    assert gate._self_test() == 0


def test_approved_and_unchanged_passes(approved: Path, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    assert gate.main(["--root", str(approved)]) == 0
    lines = [
        f"{stage}/{_SLUG}.md {gate.digest(gate.parse(_path(approved, stage)))}"
        for stage in gate.STAGES
    ]
    lines.append("checked 3 artifact(s), skipped 0, 0 finding(s)")
    assert capsys.readouterr().out.splitlines() == lines


def test_one_word_edit_is_changed(approved: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _edit(approved, "plan", "one step", "two step")
    assert gate.main(["--root", str(approved), "--slug", _SLUG]) == 1
    assert f"plan/{_SLUG}.md: changed: " in capsys.readouterr().out


@pytest.mark.parametrize(
    "heading", ["## Deviations", "## Deviations (recorded with the code that made them)"]
)
def test_edits_inside_a_deviation_section_pass(approved: Path, heading: str) -> None:
    _edit(approved, "plan", "## Tests", f"{heading}\n\nfirst\n\n## Tests")
    assert _rules(approved) == []
    _edit(approved, "plan", "first", "second\n\n### Sub\n\n```\n## Tests\n```")
    assert _rules(approved) == []
    _edit(approved, "plan", "run them", "skip them")
    assert _rules(approved) == [("plan", "changed")]


def test_appended_deviation_section_passes(approved: Path) -> None:
    _write(approved, "plan", _read(approved, "plan") + "\n## Deviations\n\nlater\n")
    assert _rules(approved) == []


@pytest.mark.parametrize(
    "heading", ["  ## Tests", "##\tTests", "Tests\n-----", "# Next", "Next\n====", "A\nB\n---"]
)
def test_any_level_1_or_2_heading_ends_a_deviation_section(drafts: Path, heading: str) -> None:
    section = f"\n## Deviations\n\nnote\n\n{heading}\n\nbody under it\n"
    _write(drafts, "plan", _read(drafts, "plan") + section)
    for stage in gate.STAGES:
        assert _approve(drafts, stage) == 0
    _edit(drafts, "plan", "body under it", "edited")
    assert _rules(drafts) == [("plan", "changed")]


@pytest.mark.parametrize("heading", ["  ## Deviations", "##\tDeviations"])
def test_other_deviation_heading_forms_are_hidden(approved: Path, heading: str) -> None:
    _write(approved, "plan", _read(approved, "plan") + f"\n{heading}\n\nlater\n")
    assert _rules(approved) == []


@pytest.mark.parametrize(
    "opener",
    ["Deviations\n----------", "<!--\n## Deviations\n-->", "<!-- note\n## Deviations -->"],
)
def test_setext_or_commented_marker_hides_nothing(drafts: Path, opener: str) -> None:
    # Only an ATX `## Deviation…` heading opens a section (Codex round-2 review).
    _write(drafts, "plan", _read(drafts, "plan") + f"\n{opener}\n\nvisible text\n")
    for stage in gate.STAGES:
        assert _approve(drafts, stage) == 0
    _edit(drafts, "plan", "visible text", "edited")
    assert _rules(drafts) == [("plan", "changed")]


@pytest.mark.parametrize("rule", ["\n---", "- item\n---", "***\n---"])
def test_a_thematic_break_does_not_end_a_deviation_section(approved: Path, rule: str) -> None:
    section = f"\n## Deviations\n\n{rule}\n\nlater\n"
    _write(approved, "plan", _read(approved, "plan") + section)
    assert _rules(approved) == []


@pytest.mark.parametrize("fence", ["```", "~~~", "````"])
def test_deviation_heading_inside_a_fence_hides_nothing(drafts: Path, fence: str) -> None:
    block = f"\n{fence}\n## Deviations\nfenced text\n{fence}\n"
    _write(drafts, "plan", _read(drafts, "plan") + block)
    for stage in gate.STAGES:
        assert _approve(drafts, stage) == 0
    _edit(drafts, "plan", "fenced text", "edited")
    assert _rules(drafts) == [("plan", "changed")]


def test_deviation_section_counts_outside_plans(approved: Path) -> None:
    _write(approved, "spec", _read(approved, "spec") + "\n## Deviations\n\nlater\n")
    assert _rules(approved) == [("spec", "changed")]


def test_editing_coders_after_approval_is_changed(approved: Path) -> None:
    _edit(approved, "plan", "1: coder", "1: codex")
    assert _rules(approved) == [("plan", "changed")]


def test_plan_approved_while_spec_draft(approved: Path) -> None:
    _edit(approved, "spec", "status: approved", "status: draft")
    assert _rules(approved) == [("plan", "predecessor-draft")]


def test_reapproved_spec_makes_the_plan_stale(approved: Path) -> None:
    _edit(approved, "spec", "what", "something else")
    assert _approve(approved, "spec", "--backfill") == 0
    assert _rules(approved) == [("plan", "stale-base")]


def test_draft_needs_no_digest(drafts: Path) -> None:
    assert _rules(drafts) == []


def test_approved_without_digest(drafts: Path) -> None:
    _edit(drafts, "intent", "status: draft", "status: approved")
    assert _rules(drafts) == [("intent", "no-digest")]


@pytest.mark.parametrize("line", ["status: done", "state: draft"])
def test_bad_status(drafts: Path, line: str) -> None:
    _edit(drafts, "intent", "status: draft", line)
    assert _rules(drafts) == [("intent", "bad-status")]
    assert _approve(drafts, "intent") == 1


@pytest.mark.parametrize(
    "link",
    ["spec: spec/2026-01-01-2-other.md", f"spec: intent/{_SLUG}.md", "other: x"],
)
def test_bad_link(drafts: Path, link: str) -> None:
    _edit(drafts, "plan", f"spec: spec/{_SLUG}.md", link)
    assert _rules(drafts) == [("plan", "bad-link")]


def test_link_to_a_missing_file(drafts: Path) -> None:
    _path(drafts, "spec").unlink()
    assert _rules(drafts) == [("plan", "bad-link")]
    assert _approve(drafts, "plan") == 1


def test_approve_writes_exactly_the_approval_lines(drafts: Path) -> None:
    assert _approve(drafts, "intent") == 0
    assert _approve(drafts, "spec") == 0
    spec = gate.parse(_path(drafts, "spec")).meta["approved_digest"]
    own = gate.digest(gate.parse(_path(drafts, "plan")))
    assert _approve(drafts, "plan") == 0
    expected = _PLAN_HEAD.replace(
        "status: draft\n",
        f"status: approved\napproved_digest: {own}\nspec_digest: {spec}\n",
    )
    assert _path(drafts, "plan").read_bytes() == (expected + _PLAN_BODY).encode()


def test_approve_refuses_an_unapproved_predecessor(drafts: Path) -> None:
    before = _path(drafts, "spec").read_bytes()
    assert _approve(drafts, "spec") == 1
    assert _path(drafts, "spec").read_bytes() == before


def test_approve_refuses_a_changed_predecessor(drafts: Path) -> None:
    assert _approve(drafts, "intent") == 0
    assert _approve(drafts, "spec") == 0
    _edit(drafts, "spec", "what", "something else")
    before = _path(drafts, "plan").read_bytes()
    assert _approve(drafts, "plan") == 1
    assert _path(drafts, "plan").read_bytes() == before


def test_approve_refuses_an_intent_changed_after_spec_approval(drafts: Path) -> None:
    assert _approve(drafts, "intent") == 0
    assert _approve(drafts, "spec") == 0
    _edit(drafts, "intent", "why", "why not")
    before = _path(drafts, "plan").read_bytes()
    assert _approve(drafts, "plan") == 1
    assert _path(drafts, "plan").read_bytes() == before


def test_plain_approve_of_an_approved_file_is_refused(approved: Path) -> None:
    _edit(approved, "intent", "why", "why not")
    before = _path(approved, "intent").read_bytes()
    assert _approve(approved, "intent") == 1
    assert _path(approved, "intent").read_bytes() == before


def test_backfill_rerun_is_idempotent(approved: Path) -> None:
    before = [_path(approved, stage).read_bytes() for stage in gate.STAGES]
    for stage in gate.STAGES:
        assert _approve(approved, stage, "--backfill") == 0
    assert [_path(approved, stage).read_bytes() for stage in gate.STAGES] == before


def test_backfill_keeps_the_status_line_verbatim(drafts: Path) -> None:
    _edit(drafts, "intent", "status: draft", "status: approved  # was draft")
    assert _approve(drafts, "intent", "--backfill") == 0
    assert "\nstatus: approved  # was draft\napproved_digest: " in _read(drafts, "intent")


def test_failed_write_keeps_the_original(drafts: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _path(drafts, "intent")
    path.chmod(0o640)
    before = path.read_bytes()

    def fail(*_: object) -> None:
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail)
        assert _approve(drafts, "intent") == 2
    assert path.read_bytes() == before
    assert list(path.parent.iterdir()) == [path]
    assert _approve(drafts, "intent") == 0
    assert path.stat().st_mode & 0o777 == 0o640


@pytest.mark.parametrize(
    "text",
    [
        "# no frontmatter\n",
        "\n---\nstatus: draft\n---\n",
        "---\nstatus: draft\n\nbody\n",
        "---\nstatus: approved\napproved_digest: a\napproved_digest: b\n---\n",
        "---\nstatus: draft\nstatus: approved\n---\n",
    ],
)
def test_unreadable_file_is_exit_2_and_untouched(drafts: Path, text: str) -> None:
    _write(drafts, "intent", text)
    assert gate.main(["--root", str(drafts)]) == 2
    assert _approve(drafts, "intent", "--backfill") == 2
    assert _read(drafts, "intent") == text


def test_missing_folders_and_unknown_slug_are_exit_2(tmp_path: Path) -> None:
    assert gate.main(["--root", str(tmp_path)]) == 2
    assert gate.main(["--root", str(_drafts(tmp_path)), "--slug", "2026-01-01-9-none"]) == 2


def test_non_artifact_name_is_skipped(approved: Path, capsys: pytest.CaptureFixture[str]) -> None:
    note = approved / "plan" / "2026-01-02-closeout.md"
    note.write_text("no frontmatter\n", encoding="utf-8")
    capsys.readouterr()
    assert gate.main(["--root", str(approved)]) == 0
    out = capsys.readouterr().out
    assert out.endswith("checked 3 artifact(s), skipped 1, 0 finding(s)\n")
    assert "closeout" not in out
    assert gate.main(["--approve", str(note)]) == 2


def test_approval_rejects_invalid_status_before_loading_bad_predecessor(
    drafts: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(drafts, "intent", "no frontmatter")
    _edit(drafts, "spec", "status: draft", "status: invalid")
    assert _approve(drafts, "spec") == 1
    assert "status is 'invalid'" in capsys.readouterr().err
    _edit(drafts, "spec", "status: invalid", "status: approved")
    assert _approve(drafts, "spec") == 1
    assert "already approved" in capsys.readouterr().err
    assert _approve(drafts, "spec", "--backfill") == 2


def test_approval_preserves_predecessor_diagnostics(
    drafts: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _approve(drafts, "spec") == 1
    assert f"predecessor intent/{_SLUG}.md is not approved" in capsys.readouterr().err
    _edit(drafts, "spec", f"intent/{_SLUG}.md", "intent/wrong.md")
    assert _approve(drafts, "spec") == 1
    assert f"intent: is 'intent/wrong.md', expected 'intent/{_SLUG}.md'" in capsys.readouterr().err
    _edit(drafts, "spec", "intent/wrong.md", f"intent/{_SLUG}.md")
    _path(drafts, "intent").unlink()
    assert _approve(drafts, "spec") == 1
    assert f"intent/{_SLUG}.md does not exist" in capsys.readouterr().err
    _write(drafts, "intent", "malformed intent")
    assert _approve(drafts, "spec") == 2
    assert "frontmatter must open on line 1 and close" in capsys.readouterr().err
    _write(drafts, "intent", "---\nstatus: draft\n---\noriginal\n")
    assert _approve(drafts, "intent") == 0
    _edit(drafts, "intent", "original", "changed")
    assert _approve(drafts, "spec") == 1
    assert f"upstream fails its check: intent/{_SLUG}.md: changed" in capsys.readouterr().err
