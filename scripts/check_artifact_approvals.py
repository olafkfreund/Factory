#!/usr/bin/env python3
"""Is every approved intent/spec/plan still the text that was approved? (Factory#3948)

An artifact says ``status: approved`` in its frontmatter, and editing it later
leaves that line in place. ``--approve`` records a digest of the content next to
the status; the check recomputes it and compares.

The digest is the first 16 hex of SHA-256 over the file, minus the frontmatter
lines ``status``, ``approved_digest``, ``intent_digest`` and ``spec_digest``,
minus every ``## Deviation...`` section of a plan (outside fenced code, up to the
next level-1 or level-2 heading, ATX or Setext), with trailing whitespace at EOF
ignored. Everything else
counts, including ``coders:`` and ``reviewers:``. Anything inside a deviation
section is invisible to the digest by design.

WHAT IT CANNOT DO. It is not proof that a human approved anything: whoever can
edit a file can run ``--approve``. It proves "unchanged since recorded".

Only files named ``YYYY-MM-DD-<issue>-<slug>.md`` are artifacts; others are
skipped and counted. A passing check prints one ``<path> <approved_digest|draft>``
line per artifact before the summary, so a shrinking scope is visible.

``--approve`` is refused while anything upstream of the file (spec and intent for
a plan) has a finding.

Usage:
    python3 scripts/check_artifact_approvals.py                    # check all
    python3 scripts/check_artifact_approvals.py --slug 2026-01-01-1-x
    python3 scripts/check_artifact_approvals.py --approve spec/<slug>.md
    python3 scripts/check_artifact_approvals.py --approve <path> --backfill
    python3 scripts/check_artifact_approvals.py --self-test        # offline

Exit codes:
    0 - no findings, or the file was approved
    1 - at least one finding, or the approval was refused
    2 - cannot read: no artifact folders, nothing to check, a file without a
        closed frontmatter or with a duplicate approval key. Nothing is written.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

# python3 -I adds no script directory to sys.path; the helper lives beside us.
sys.path.insert(0, str(Path(__file__).absolute().parent))

from selftest_report import SelfTest, gate_argparser

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_UNREADABLE = 2

STAGES = ("intent", "spec", "plan")
_PREDECESSOR = {"spec": "intent", "plan": "spec"}
_APPROVAL_KEYS = ("status", "approved_digest", "intent_digest", "spec_digest")
_STATUSES = ("draft", "approved")
_DEVIATION_LEVEL = 2
_NAME = re.compile(r"\d{4}-\d{2}-\d{2}-\d+-.+\.md")
_KEY = re.compile(r"([A-Za-z0-9_-]+):(.*)")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
_ATX = re.compile(r" {0,3}(#{1,2})(?:[ \t]+(.*))?")
_SETEXT = re.compile(r" {0,3}(=+|-+)[ \t]*")
# List item, quote, table row, other heading or thematic break: never Setext text.
_NOT_TEXT = re.compile(
    r" {0,3}(?:[-+*](?:[ \t]|$)|\d{1,9}[.)](?:[ \t]|$)|[>|]|#{1,6}(?:[ \t]|$)"
    r"|([-*_])(?:[ \t]*\1){2,}[ \t]*$)"
)


class UnreadableError(Exception):
    """The subject cannot be read, so no verdict is possible (exit 2)."""


@dataclass(frozen=True)
class Artifact:
    """One parsed file: ``meta`` holds the top-level frontmatter keys only."""

    stage: str
    slug: str
    meta: dict[str, str]
    text: str


@dataclass(frozen=True)
class Finding:
    path: str
    rule: str
    detail: str

    def __str__(self) -> str:
        return f"{self.path}: {self.rule}: {self.detail}"


def split_frontmatter(text: str) -> tuple[list[str], int]:
    """Lines of *text* and the index of the line closing the frontmatter."""
    lines = text.split("\n")
    if lines[0] != "---" or "---" not in lines[1:]:
        raise UnreadableError("frontmatter must open on line 1 and close")
    return lines, lines.index("---", 1)


def _key_of(line: str) -> str | None:
    match = _KEY.fullmatch(line)
    return match.group(1) if match else None


def strip_comment(value: str) -> str:
    """A frontmatter value without its trailing ``#`` comment."""
    return re.split(r"(?:^|\s)#", value)[0].strip()


def parse(path: Path) -> Artifact:
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise UnreadableError(f"{path}: {exc}") from exc
    return parse_text(path, text)


def parse_text(path: Path, text: str) -> Artifact:
    try:
        lines, end = split_frontmatter(text)
    except UnreadableError as exc:
        raise UnreadableError(f"{path}: {exc}") from exc
    meta: dict[str, str] = {}
    for line in lines[1:end]:
        match = _KEY.fullmatch(line)
        if not match:
            continue
        key = match.group(1)
        if key in meta and key in _APPROVAL_KEYS:
            raise UnreadableError(f"{path}: duplicate frontmatter key {key!r}")
        meta[key] = strip_comment(match.group(2))
    return Artifact(path.parent.name, path.stem, meta, text)


def _next_fence(fence: str, line: str) -> str:
    """The fence still open after *line*, given the one open before it."""
    match = _FENCE.fullmatch(line)
    if not match:
        return fence
    marker, info = match.groups()
    if fence:
        return "" if marker.startswith(fence) and not info.strip() else fence
    return "" if marker[0] == "`" and "`" in info else marker


def _is_text(line: str, in_paragraph: bool) -> bool:
    indented_code = not in_paragraph and line.startswith(("    ", "\t"))
    return bool(line.strip()) and not indented_code and not _NOT_TEXT.match(line)


def _heading(line: str, paragraph: str | None) -> tuple[int, str] | None:
    """Level and title if *line* is a level-1/2 ATX heading or underlines *paragraph*."""
    atx = _ATX.fullmatch(line)
    if atx:
        return len(atx.group(1)), (atx.group(2) or "").strip()
    underline = _SETEXT.fullmatch(line)
    if underline and paragraph is not None:
        return 1 if underline.group(1)[0] == "=" else 2, paragraph.strip()
    return None


def _next_comment(comment: bool, line: str) -> bool:
    """Is an HTML comment open after *line*, given whether one was open before it?"""
    while True:
        _, found, line = line.partition("-->" if comment else "<!--")
        if not found:
            return comment
        comment = not comment


def _scan(lines: Sequence[str]) -> tuple[list[bool], list[bool]]:
    """Per line: is it outside every deviation section, and is it code or comment?"""
    keep: list[bool] = []
    code: list[bool] = []
    fence = ""
    comment = False  # inside a multi-line <!-- ... --> block
    hidden = False
    start: int | None = None  # first line of the open paragraph
    for index, line in enumerate(lines):
        was_open, fence = fence, _next_fence(fence, line)
        in_code = bool(was_open or fence)
        if not in_code:
            was_comment, comment = comment, _next_comment(comment, line)
            in_code = was_comment or comment
        paragraph = None if start is None else lines[start]
        heading = None if in_code else _heading(line, paragraph)
        if heading:
            # Only an ATX `## Deviation…` opens a section (the approved rule);
            # every level-1/2 heading form closes one.
            hidden = bool(
                _ATX.fullmatch(line)
                and heading[0] == _DEVIATION_LEVEL
                and heading[1].startswith("Deviation")
            )
            if start is not None and not _ATX.fullmatch(line):
                # A Setext heading begins at its text, not at the underline.
                keep[start:] = [not hidden] * (index - start)
            start = None
        elif in_code or not _is_text(line, start is not None):
            start = None
        elif start is None:
            start = index
        keep.append(not hidden)
        code.append(in_code)
    return keep, code


def _without_deviations(lines: Sequence[str]) -> list[str]:
    return [line for line, kept in zip(lines, _scan(lines)[0], strict=True) if kept]


def deviation_lines(lines: Sequence[str]) -> list[str]:
    """Lines of the deviation sections; fenced code and comment lines come back empty."""
    return [
        "" if in_code else line
        for line, kept, in_code in zip(lines, *_scan(lines), strict=True)
        if not kept
    ]


def digest(artifact: Artifact) -> str:
    lines, end = split_frontmatter(artifact.text)
    head = [line for line in lines[:end] if _key_of(line) not in _APPROVAL_KEYS]
    body = lines[end:]
    if artifact.stage == "plan":
        body = _without_deviations(body)
    content = "\n".join(head + body).rstrip()
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]


def _link(root: Path, artifact: Artifact) -> tuple[Artifact | None, list[tuple[str, str]]]:
    """The predecessor of *artifact*, or the ``bad-link`` that hides it."""
    stage = _PREDECESSOR.get(artifact.stage)
    if stage is None:
        return None, []
    expected = f"{stage}/{artifact.slug}.md"
    actual = artifact.meta.get(stage, "")
    if actual != expected:
        return None, [("bad-link", f"{stage}: is {actual!r}, expected {expected!r}")]
    if not (root / expected).is_file():
        return None, [("bad-link", f"{expected} does not exist")]
    return parse(root / expected), []


def check_one(
    root: Path,
    artifact: Artifact,
    *,
    linked: tuple[Artifact | None, list[tuple[str, str]]] | None = None,
) -> list[Finding]:
    status = artifact.meta.get("status", "")
    problems: list[tuple[str, str]] = []
    if status not in _STATUSES:
        problems.append(("bad-status", f"status is {status!r}, expected draft or approved"))
    predecessor, bad_link = _link(root, artifact) if linked is None else linked
    problems += bad_link
    if status == "approved":
        recorded = artifact.meta.get("approved_digest")
        if not recorded:
            problems.append(("no-digest", "approved without approved_digest"))
        elif recorded != digest(artifact):
            problems.append(("changed", f"content is {digest(artifact)}, approved {recorded}"))
        if predecessor:
            problems += _check_base(predecessor, artifact)
    path = f"{artifact.stage}/{artifact.slug}.md"
    return [Finding(path, rule, detail) for rule, detail in problems]


def _check_base(predecessor: Artifact, artifact: Artifact) -> list[tuple[str, str]]:
    stage = predecessor.stage
    if predecessor.meta.get("status") != "approved":
        return [("predecessor-draft", f"{stage} is not approved")]
    built_on = artifact.meta.get(f"{stage}_digest")
    current = predecessor.meta.get("approved_digest")
    if built_on != current:
        return [("stale-base", f"{stage}_digest is {built_on}, {stage} is now {current}")]
    return []


def _collect(root: Path, slug: str | None) -> tuple[list[Path], int]:
    folders = [root / stage for stage in STAGES if (root / stage).is_dir()]
    if not folders:
        raise UnreadableError(f"{root}: no intent/, spec/ or plan/ folder")
    found = [p for folder in folders for p in sorted(folder.glob("*.md"))]
    if slug is not None:
        found = [p for p in found if p.stem == slug]
    artifacts = [p for p in found if _NAME.fullmatch(p.name)]
    if not artifacts:
        raise UnreadableError(f"{root}: no artifact to check")
    return artifacts, len(found) - len(artifacts)


def check(root: Path, slug: str | None = None) -> list[Finding]:
    return [f for path in _collect(root, slug)[0] for f in check_one(root, parse(path))]


def approve(path: Path, backfill: bool = False) -> str | None:
    """Stamp *path* as approved. Returns why it was refused, or ``None``."""
    path = path.resolve()
    if path.parent.name not in STAGES or not _NAME.fullmatch(path.name):
        raise UnreadableError(f"{path}: not an intent/spec/plan artifact")
    root = path.parent.parent
    artifact = parse(path)
    status_refusal = approval_status_refusal(artifact, backfill)
    if status_refusal is not None:
        return status_refusal
    predecessor, bad_link = _link(root, artifact)
    if bad_link:
        return bad_link[0][1]
    findings: list[Finding] = []
    if predecessor and predecessor.meta.get("status") == "approved":
        findings = _check_upstream(root, predecessor)
    refusal, text = approval_stamp(artifact, predecessor, findings)
    if text is not None:
        _write_atomic(path, text.encode("utf-8"))
    return refusal


def approval_status_refusal(artifact: Artifact, backfill: bool) -> str | None:
    status = artifact.meta.get("status")
    if status not in _STATUSES:
        return f"status is {status!r}, expected draft or approved"
    if status == "approved" and not backfill:
        return "already approved (use --backfill to re-stamp)"
    return None


def approval_stamp(
    artifact: Artifact, predecessor: Artifact | None, findings: Sequence[Finding]
) -> tuple[str | None, str | None]:
    """Decide the stamp from the linked artifacts without reading or writing files."""
    stamps = {"approved_digest": digest(artifact)}
    if predecessor:
        name = f"{predecessor.stage}/{predecessor.slug}.md"
        if predecessor.meta.get("status") != "approved":
            return f"predecessor {name} is not approved", None
        if findings:
            return f"upstream fails its check: {'; '.join(map(str, findings))}", None
        stamps[f"{predecessor.stage}_digest"] = predecessor.meta["approved_digest"]
    return None, _stamp(artifact.text, stamps)


def _write_atomic(path: Path, data: bytes) -> None:
    """Replace *path* in one step, keeping its mode; the original survives a failure."""
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temp = Path(name)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        temp.chmod(stat.S_IMODE(path.stat().st_mode))
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _check_upstream(root: Path, artifact: Artifact) -> list[Finding]:
    """Findings of *artifact* and of everything it was built on."""
    findings = check_one(root, artifact)
    predecessor = _link(root, artifact)[0]
    return findings + (_check_upstream(root, predecessor) if predecessor else [])


def _stamp(text: str, stamps: dict[str, str]) -> str:
    """Rewrite the approval lines only; every other byte stays."""
    lines, end = split_frontmatter(text)
    head: list[str] = []
    for line in lines[:end]:
        key = _key_of(line)
        if key == "status":
            head.append(re.sub(r"^(status:\s*)draft\b", r"\1approved", line))
            head += [f"{name}: {value}" for name, value in stamps.items()]
        elif key not in _APPROVAL_KEYS:
            head.append(line)
    return "\n".join(head + lines[end:])


def _self_test() -> int:
    report = SelfTest("check_artifact_approvals")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        slug = "2026-01-01-1-demo"
        paths = {stage: root / stage / f"{slug}.md" for stage in STAGES}
        for stage, path in paths.items():
            previous = _PREDECESSOR.get(stage)
            link = f"{previous}: {previous}/{slug}.md\n" if previous else ""
            path.parent.mkdir()
            path.write_text(f"---\nstatus: draft\n{link}---\n\nbody\n", encoding="utf-8")

        def rules() -> set[str]:
            return {f.rule for f in check(root)}

        report.req(approve(paths["plan"]) is not None, "plan over a draft spec is refused")
        refused = [approve(paths[stage]) for stage in STAGES]
        report.req(refused == [None] * 3 and not rules(), "approving in order passes")
        approved = paths["plan"].read_text(encoding="utf-8")
        paths["plan"].write_text(approved + "\n## Deviations\n\nnote\n", encoding="utf-8")
        report.req(not rules(), "a deviations section does not count")
        paths["plan"].write_text(approved + "more\n", encoding="utf-8")
        report.req(rules() == {"changed"}, "any other edit is reported as changed")
        paths["plan"].write_text(approved, encoding="utf-8")
        spec = paths["spec"].read_text(encoding="utf-8")
        paths["spec"].write_text(spec + "more\n", encoding="utf-8")
        report.req(approve(paths["spec"], backfill=True) is None, "backfill re-stamps")
        report.req(rules() == {"stale-base"}, "a re-approved spec makes the plan stale")
    return report.finish()


def main(argv: Sequence[str] | None = None) -> int:
    parser = gate_argparser(__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1], help="repo root"
    )
    parser.add_argument("--slug", help="check one slug only")
    parser.add_argument("--approve", type=Path, metavar="PATH", help="approve one artifact")
    parser.add_argument(
        "--backfill", action="store_true", help="with --approve: re-stamp an approved file"
    )
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.backfill and not args.approve:
        parser.error("--backfill needs --approve")
    try:
        if args.approve:
            return _run_approve(args.approve, args.backfill)
        return _run_check(args.root, args.slug)
    except (UnreadableError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)  # noqa: T201
        return EXIT_UNREADABLE


def _run_approve(path: Path, backfill: bool) -> int:
    refusal = approve(path, backfill)
    if refusal:
        print(f"REFUSED: {path}: {refusal}", file=sys.stderr)  # noqa: T201
        return EXIT_FINDINGS
    print(f"approved {path}")  # noqa: T201
    return EXIT_OK


def _run_check(root: Path, slug: str | None) -> int:
    artifacts, skipped = _collect(root, slug)
    findings = check(root, slug)
    for finding in findings:
        print(finding)  # noqa: T201
    if not findings:
        for artifact in map(parse, artifacts):
            draft = artifact.meta["status"] == "draft"
            verdict = "draft" if draft else artifact.meta["approved_digest"]
            print(f"{artifact.stage}/{artifact.slug}.md {verdict}")  # noqa: T201
    print(  # noqa: T201
        f"checked {len(artifacts)} artifact(s), skipped {skipped}, {len(findings)} finding(s)"
    )
    return EXIT_FINDINGS if findings else EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
