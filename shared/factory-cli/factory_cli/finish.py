"""Read-only finish check: is every plan step closed by checkable evidence?

Parses the committed ``plan/<slug>.md`` of one commit and reports blockers,
warnings and a markdown summary built only from the parsed lines. Nothing is
written or posted. Standard library only: the artifact gate imports this module
under ``python3 -I``.
"""

from __future__ import annotations

import contextlib
import itertools
import re
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from factory_cli import verification
from factory_cli.verification import Tree, VerificationError, git_bytes

SLUG = re.compile(r"\d{4}-\d{2}-\d{2}-\d+-[a-z0-9-]+", re.ASCII)
_HEADING = re.compile(r"(#{1,6}) +(.+)")
_STEP = re.compile(r"(\d+)\. (.*)")
_EVIDENCE = re.compile(r"- (\d+)( red)?: (.+)")
_ROUND = re.compile(r"- (\S+) r(\d+): (?:(\d+) findings?|not obtained \(.+\))")
_FINDING = re.compile(r"- (\S+) r(\d+) F(\d+) (.+)")
_DEFERRED = re.compile(r"deferred: #\d+")
_FENCE = re.compile(r"(`{3,}|~{3,})(.*)")
_COMMAND = re.compile(r"`([^`]+)`\s*(?:→|->)\s*\S")
_HEX = re.compile(r"[0-9a-f]{7,40}")
_NUMBER = re.compile(r"(?<![\w./-])\d+(?:\.\d+)?(?:%(?!\w))?(?![\w/%-]|\.\w)")
_REVIEWER = re.compile(r"(\S+) \((\S+)\)")
_SECTION_LEVELS = 3
_MISSING_SHOWN = 5
BLOB_LIMIT = 1024 * 1024
_COMMIT_LOOKUPS = 64
_STEP_QUOTE = 120


def _tokens(text: str) -> Iterator[str]:
    for raw in text.split():
        token = raw.strip("`()").rstrip(".,;:").strip("`()")
        if token:
            yield token


def _outcome(tail: str) -> str:
    """The outcome kind that ends a finding, or "".

    String tests, not one backtracking pattern: the gate runs this on text a
    pull request controls, so it has to stay linear.
    """
    # A deferral that ends the line wins, so earlier outcome text cannot mask it.
    last = tail.rfind(" => ")
    if last >= 0 and _DEFERRED.fullmatch(tail, last + len(" => ")):
        return "deferred"
    at = tail.find(" => ")
    while at >= 0:
        start = at + len(" => ")
        if (
            tail.startswith("fixed (", start)
            and tail.endswith(")")
            and len(tail) > start + len("fixed ()")
        ):
            return "fixed"
        if tail.startswith("rejected: ", start) and len(tail) > start + len("rejected: "):
            return "rejected"
        at = tail.find(" => ", start)
    return ""


def _reviewers(front: list[str]) -> list[str]:
    keys, inside = [], False
    for line in front:
        item = re.fullmatch(r"\s+- (.+)", line)
        if line.startswith("reviewers:"):
            inside = True
        elif inside and item:
            name = item[1].split(" #", 1)[0].strip()
            pair = _REVIEWER.fullmatch(name)
            keys.append(f"{pair[1]}-{pair[2]}" if pair else name)
        else:
            inside = False
    return keys


def _section(title: str) -> str:
    lowered = title.lower()
    if lowered.endswith("review triage"):
        return "triage"
    return "evidence" if lowered.endswith("evidence") else ""


def _split(text: str) -> tuple[list[str], list[tuple[str, str]]]:
    """Frontmatter lines, then each body line outside fenced code with its section."""
    lines = text.splitlines()
    front: list[str] = []
    if lines and lines[0] == "---" and "---" in lines[1:]:
        end = lines.index("---", 1)
        front, lines = lines[1:end], lines[end + 1 :]
    body: list[tuple[str, str]] = []
    top = section = fence = ""
    for raw in lines:
        line, stripped = raw.rstrip(), raw.lstrip()
        mark = _FENCE.match(stripped)
        if fence:
            # Only a bare run of the opening character, at least as long, closes it.
            if mark and mark[1].startswith(fence) and not mark[2].strip():
                fence = ""
            continue
        if mark:
            fence = mark[1]
            continue
        heading = _HEADING.fullmatch(line)
        if heading is None:
            body.append(("steps" if top == "steps" and _STEP.match(line) else section, line))
        elif len(heading[1]) <= _SECTION_LEVELS:
            section = _section(heading[2])
            if len(heading[1]) < _SECTION_LEVELS:
                top = heading[2].lower() if heading[1] == "##" else ""
    return front, body


def _triage(
    lines: list[str], reviewers: list[str]
) -> tuple[list[dict[str, str]], list[str], list[str]]:
    findings: list[dict[str, str]] = []
    blockers: list[str] = []
    warnings: list[str] = []
    rounds: dict[tuple[str, str], int] = {}
    seen: dict[tuple[str, str], set[int]] = {}
    for line in lines:
        declared, finding = _ROUND.fullmatch(line), _FINDING.fullmatch(line)
        if declared:
            if (declared[1], declared[2]) in rounds:
                blockers.append(f"{declared[1]} r{declared[2]}: duplicate round line")
            rounds[declared[1], declared[2]] = int(declared[3] or 0)
        elif finding:
            kind = _outcome(finding[4])
            findings.append({"line": line, "outcome": kind})
            seen.setdefault((finding[1], finding[2]), set()).add(int(finding[3]))
            name = f"{finding[1]} r{finding[2]} F{finding[3]}"
            if not kind:
                blockers.append(f"{name}: no valid outcome")
            elif kind == "deferred" and "[blocker]" in finding[4]:
                blockers.append(f"{name}: a [blocker] finding cannot be deferred")
        elif line.startswith("- "):
            warnings.append(f"unrecognized triage line: {line}")
    for (key, number), count in rounds.items():
        have = seen.get((key, number), set())
        # Lazy and capped: the declared count is text a pull request controls.
        missing = list(
            itertools.islice(
                (f"F{i}" for i in range(1, count + 1) if i not in have), _MISSING_SHOWN + 1
            )
        )
        if missing:
            shown = ", ".join(missing[:_MISSING_SHOWN]) + (", …" * (len(missing) > _MISSING_SHOWN))
            blockers.append(f"{key} r{number}: {count} finding(s) declared, missing {shown}")
    blockers += [
        f"{key} r{number}: findings without a round line"
        for key, number in seen
        if (key, number) not in rounds
    ]
    declared_keys = {key for key, _ in rounds}
    warnings += [f"reviewer {key}: no round line" for key in reviewers if key not in declared_keys]
    return findings, blockers, warnings


def check_plan(
    text: str, is_file: Callable[[str], bool], is_commit: Callable[[str], bool]
) -> dict[str, Any]:
    """Judge plan *text*; the callbacks answer for the commit being judged."""
    front, body = _split(text)
    order: list[int] = []
    steps: dict[int, str] = {}
    evidence: dict[int, list[str]] = {}
    closing: dict[int, list[tuple[str, bool]]] = {}
    commands: list[str] = []
    files: list[str] = []
    for section, line in body:
        step, item = _STEP.match(line), _EVIDENCE.fullmatch(line)
        if section == "steps" and step:
            order.append(int(step[1]))
            steps[int(step[1])] = step[2]
        elif section == "evidence" and item:
            number, content = int(item[1]), item[3]
            ran = _COMMAND.findall(content)
            cited = []
            for token in _tokens(content):
                with contextlib.suppress(VerificationError):
                    cited += [token] if is_file(verification.path_key(token)) else []
            commands += ran
            files += cited
            evidence.setdefault(number, []).append(line)
            if not item[2]:
                # Commits are asked last: check_tree's lookup budget is spent only on
                # lines that nothing else closes.
                checkable = bool(ran or cited or _NUMBER.search(content)) or any(
                    _HEX.fullmatch(token) and is_commit(token) for token in _tokens(content)
                )
                closing.setdefault(number, []).append((content, checkable))
    blockers: list[str] = []
    warnings: list[str] = []
    if not order:
        blockers.append("no steps under ## Steps")
    elif order != list(range(1, len(order) + 1)):
        blockers.append(f"steps are not numbered 1 to n: {', '.join(map(str, order))}")
    for number in sorted(steps):
        lines = closing.get(number, [])
        refused = [f'"{content}"' for content, checkable in lines if not checkable]
        if not lines:
            blockers.append(f"step {number}: no evidence line")
        elif len(refused) == len(lines):
            blockers.append(f"step {number}: no checkable evidence: {'; '.join(refused)}")
        else:
            warnings += [f"step {number}: evidence is not checkable: {text}" for text in refused]
    warnings += [
        f"evidence for unknown step {number}: {line}"
        for number, lines in evidence.items()
        if number not in steps
        for line in lines
    ]
    findings, triage_blockers, triage_warnings = _triage(
        [line for section, line in body if section == "triage"], _reviewers(front)
    )
    return {
        "steps": steps,
        "evidence": evidence,
        "findings": findings,
        "commands": list(dict.fromkeys(commands)),
        "files": list(dict.fromkeys(files)),
        "blockers": blockers + triage_blockers,
        "warnings": warnings + triage_warnings,
    }


def blob_size(tree: Tree, path: str) -> int:
    """Size of a committed regular file, asked of Git without reading the blob."""
    mode, blob = tree.entries.get(path, ("", ""))
    if mode not in verification.REGULAR:
        raise VerificationError(f"missing regular file {path}")
    return int(git_bytes(tree.root, "cat-file", "-s", blob))


def check_tree(tree: Tree, slug: str) -> dict[str, Any]:
    """Judge ``plan/<slug>.md`` as committed in *tree*; reads Git objects only."""
    if tree.commit is None:
        raise VerificationError("the finish check judges a commit, not working files")
    if blob_size(tree, f"plan/{slug}.md") > BLOB_LIMIT:
        raise VerificationError(f"plan/{slug}.md is larger than 1 MiB")
    raw = tree.read(f"plan/{slug}.md")
    if raw is None:
        raise VerificationError(f"missing regular file plan/{slug}.md")
    asked: dict[str, bool] = {}

    def is_commit(sha: str) -> bool:
        # One Git process per distinct token, and a cap: the plan is PR-controlled text.
        if sha not in asked:
            if len(asked) >= _COMMIT_LOOKUPS:
                return False  # shortcut: fails closed past the cap; raise it if real plans hit it
            try:
                git_bytes(tree.root, "cat-file", "-e", f"{sha}^{{commit}}")
            except VerificationError:
                asked[sha] = False
            else:
                asked[sha] = True
        return asked[sha]

    result = check_plan(
        raw.decode("utf-8"),
        lambda path: tree.entries.get(path, ("", ""))[0] in verification.REGULAR,
        is_commit,
    )
    result["blobs"] = {path: tree.entries[path][1] for path in result["files"]}
    return result


def summary(slug: str, head: str, result: dict[str, Any], ledger_problems: list[str]) -> str:
    """The fixed-layout markdown summary; evidence and finding lines are verbatim."""
    blobs: dict[str, str] = result.get("blobs", {})
    out = [f"## Finish check: {slug} @ {head[:12]}", "", "### Asks closed"]
    for number, step in sorted(result["steps"].items()):
        out.append(f"- Step {number}: {step[:_STEP_QUOTE]}")
        for line in result["evidence"].get(number, []):
            out.append(f"  {line}")
            out += [
                f"    - {path} (blob {blobs[path][:12]})"
                for path in dict.fromkeys(_tokens(line))
                if path in blobs
            ]
    out += ["", "### Checks run", *(f"- `{command}`" for command in result["commands"])]
    out += [f"- verification ledger: {problem}" for problem in ledger_problems] or [
        "- verification ledger: touched rows hold"
    ]
    kinds = [finding["outcome"] for finding in result["findings"]]
    out += [
        "",
        "### Review findings",
        "- "
        + ", ".join(f"{kind} {kinds.count(kind)}" for kind in ("fixed", "rejected", "deferred")),
        *(finding["line"] for finding in result["findings"]),
    ]
    still = [
        *result["blockers"],
        *(f"ledger: {problem}" for problem in ledger_problems),
        *(f"warning: {warning}" for warning in result["warnings"]),
        *(f["line"].removeprefix("- ") for f in result["findings"] if f["outcome"] == "deferred"),
    ]
    out += ["", "### Still open", *(f"- {line}" for line in still or ["Nothing."])]
    return "\n".join(out) + "\n"


def operate_finish(
    cwd: Path, slug_or_plan: str, base: str = "origin/main"
) -> tuple[dict[str, Any], int]:
    """Judge HEAD of the checkout at *cwd*: 0 clean, 1 blockers, 2 unreadable input."""
    try:
        slug = slug_or_plan.removeprefix("plan/").removesuffix(".md")
        if not SLUG.fullmatch(slug):
            raise VerificationError("expected an artifact slug or plan/<slug>.md")
        if base.startswith("-"):
            raise VerificationError("invalid base reference")
        root = verification.checkout(cwd)
        head, base_sha = (
            git_bytes(root, "rev-parse", "--verify", f"{ref}^{{commit}}").decode().strip()
            for ref in ("HEAD", base)
        )
        result = check_tree(Tree(root, head), slug)
        ledger_problems = verification.check_pr(root, base_sha, head)
        # --no-optional-locks: status must not refresh, and so write, the index.
        if git_bytes(root, "--no-optional-locks", "status", "--porcelain"):
            result["warnings"].append("uncommitted changes are not judged")
        blockers = result["blockers"] + [f"ledger: {problem}" for problem in ledger_problems]
        return {
            "slug": slug,
            "head": head,
            "base": base_sha,
            "blockers": blockers,
            "warnings": result["warnings"],
            "summary": summary(slug, head, result, ledger_problems),
        }, int(bool(blockers))
    except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        message = (
            str(exc) if isinstance(exc, VerificationError) else "unable to read verification data"
        )
        return {"error": message}, 2
