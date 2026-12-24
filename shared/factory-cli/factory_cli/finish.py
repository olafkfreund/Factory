"""Finish check: is every plan step closed by evidence made for this change? (Factory#3985)

Everything is read from Git objects of one commit; nothing is written or run.
Evidence is a verification ledger row or a commit of the change. Commands and
numbers in the plan are claims: they are quoted, and close nothing.
Standard library only: the artifact gate imports this under ``python3 -I``.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from factory_cli import verification
from factory_cli.verification import Row, Tree, VerificationError, git_bytes

SLUG = re.compile(r"\d{4}-\d{2}-\d{2}-\d+-[a-z0-9-]+", re.ASCII)
_ARTIFACTS = ("intent/", "spec/", "plan/", "verify/")
_LEDGER = re.compile(r"`?ledger ([a-z0-9][a-z0-9-]*)`?")
_SHA = re.compile(r"`?([0-9a-f]{7,40})`?")
# Starts like a citation: refused unless _LEDGER or _SHA takes it whole.
_CITATION = re.compile(r"`*(ledger(\s|`|$)|(?=\d*[a-f])[0-9a-f]{7,40}\b)", re.I)
_ROUND = re.compile(r"- ([\w-]+) r(\d{1,4}): (?:(\d{1,4}) findings?|not obtained \(\s*[^\s)].*\))")
_STEP = re.compile(r"(\d{1,4})\. (.*)")
# Looks like a step: refused unless _STEP takes it.
_STEP_LIKE = re.compile(r"\d+[.)]|[-*+](\s|$)|#+\s+(step\s+)?\d", re.I)
_FINDING = re.compile(r"- ([\w-]+) r(\d{1,4}) F(\d{1,4})\s+(\S.*)")
_QUOTE = 160
# shortcut: caps Git processes on PR-controlled text; raise if a real plan hits it
_CITE_LIMIT = 64


def _quote(text: str) -> str:
    """PR-controlled text, as one printable and bounded line."""
    return "".join(c if c.isprintable() else "?" for c in text)[:_QUOTE]


def _sections(text: str) -> tuple[list[str], dict[str, list[str]], bool]:
    """Frontmatter lines, body lines by section, and whether a code fence never closes."""
    lines = text.splitlines()
    front: list[str] = []
    if lines[:1] == ["---"] and "---" in lines[1:]:
        end = lines.index("---", 1)
        front, lines = lines[1:end], lines[end + 1 :]
    sections: dict[str, list[str]] = {
        name: [] for name in ("steps", "evidence", "review triage", "post-merge")
    }
    open_headings: list[tuple[int, str]] = []  # (level, section) of each enclosing heading
    current, fence = "", ""
    for line in lines:
        mark = line.lstrip()[:3]
        if mark in ("```", "~~~") and (not fence or mark == fence):
            fence = "" if fence else mark
        elif fence:
            continue
        elif heading := re.match(r" {0,3}(#{1,6}) +(.*)", line):
            level, title = len(heading[1]), heading[2].rstrip(" #").lower()
            while open_headings and open_headings[-1][0] >= level:
                open_headings.pop()
            parent = open_headings[-1][1] if open_headings else ""
            named = next((name for name in sections if title.endswith(name)), "")
            if level == 1:  # the plan's title may end with a section's name
                named = ""
            # a heading inside a section never moves its lines to another one
            current = parent or named
            open_headings.append((level, current))
            if parent == "steps" or (parent and named not in ("", parent)):
                sections[parent].append(line.strip())  # finish() refuses what it hides
        elif current:
            sections[current].append(line.rstrip())
    return front, sections, bool(fence)


def _reviewers(front: list[str], blockers: list[str]) -> Counter[str]:
    keys: Counter[str] = Counter()
    inside = False
    for line in front:
        item = re.fullmatch(r"\s*-\s+(.+)", line)
        if re.match(r"reviewers\s*:", line):
            inside = True
            if line.partition(":")[2].split("#", 1)[0].strip() not in ("", "[]"):
                blockers.append("reviewers must be a block list, one '- ' line each")
        elif inside and item:
            name = item[1].split(" #", 1)[0].strip()
            keys[re.sub(r" \((\w+)\)", r"-\1", name)] += 1
        elif line[:1].strip() and not line.startswith("#"):
            inside = False
        elif inside and line.strip() and not line.lstrip().startswith("#"):
            blockers.append(f"unrecognized reviewers line: {_quote(line)}")
    return keys


class _Change:
    """What the commits between the fork point and the head changed."""

    def __init__(self, root: Path, base: str, head: str) -> None:
        self.root = root
        self.tree = Tree(root, head)
        fork = git_bytes(root, "merge-base", base, head).decode().strip()
        self.commits = set(git_bytes(root, "rev-list", f"{fork}..{head}").decode().split())
        self.files = self._work("diff", "--no-renames", "--name-only", "-z", fork, head)
        self.rows: dict[str, Row] = verification.ledger(self.tree)
        self.history = verification.history(self.tree)

    def _work(self, *args: str) -> set[str]:
        out = git_bytes(self.root, *args, "--").decode("utf-8", "replace")
        return {p for p in out.split("\0") if p and not p.startswith(_ARTIFACTS)}

    def ledger_refusal(self, key: str) -> tuple[str, str]:
        row = self.rows.get(key)
        if row is None:
            return "no such ledger row", ""
        state = verification.row_state(self.tree, row, self.history.get(key))
        if state != "holds":
            return f"ledger row is {state}", ""
        if row["commit"] not in self.commits:
            return "ledger row was not run on a commit of this change", ""
        paths = verification.covers(row)
        if not any(verification.contains(paths, name) for name in self.files):
            return "ledger row covers nothing this change touches", ""
        return "", f"ledger holds at {row['commit'][:12]}: {row['command']}"

    def commit_refusal(self, sha: str) -> tuple[str, str]:
        try:
            full = git_bytes(self.root, "rev-parse", "--verify", "-q", f"{sha}^{{commit}}")
        except VerificationError:
            return "no such commit", ""
        commit = full.decode().strip()
        if commit not in self.commits:
            return "commit is not part of this change", ""
        touched = self._work("diff-tree", "-r", "--no-commit-id", "--name-only", "-z", commit)
        if not touched & self.files:
            return "commit changes no file that this change still changes", ""
        subject = git_bytes(self.root, "log", "-1", "--format=%s", commit)
        return "", f"commit: {subject.decode('utf-8', 'replace').strip()}"


def _evidence(
    change: _Change, lines: list[str], blockers: list[str]
) -> tuple[dict[str, list[str]], set[str]]:
    """Quoted lines by step or outcome id, and the ids closed. Refuses bad citations."""
    shown: dict[str, list[str]] = {}
    closed: set[str] = set()
    cited = 0
    for line in lines:
        match = re.fullmatch(r"- (\d{1,4}|O\d{1,4})( red)?: *(.+)", line)
        if not match:
            continue
        key, red, item = match[1], match[2], match[3]
        row, sha = _LEDGER.fullmatch(item), _SHA.fullmatch(item)
        note = "as written, not checked"
        if not red and not (row or sha) and _CITATION.match(item):
            blockers.append(f"evidence {key}: malformed citation: {_quote(item)}")
        elif not red and (row or sha):
            cited += 1
            if cited > _CITE_LIMIT:
                blockers.append(f"more than {_CITE_LIMIT} citations")
                break
            refusal, note = (
                change.ledger_refusal(row[1]) if row else change.commit_refusal(sha[1])  # type: ignore[index]
            )
            if refusal:
                blockers.append(f"evidence {key}: {refusal}: {_quote(item)}")
            else:
                closed.add(key)
        label = f"{'red: ' if red else ''}{_quote(item)}"
        shown.setdefault(key, []).append(f"{label} [{_quote(note)}]")
    return shown, closed


def _triage(lines: list[str], reviewers: Counter[str], blockers: list[str]) -> list[str]:
    rounds: dict[tuple[str, str], int] = {}
    findings: dict[tuple[str, str], list[int]] = {}
    shown = []
    for line in filter(str.strip, lines):
        if match := _ROUND.fullmatch(line):
            if (match[1], match[2]) in rounds:
                blockers.append(f"{_quote(match[1])} r{_quote(match[2])}: round recorded twice")
            rounds[match[1], match[2]] = int(match[3] or 0)
        elif match := _FINDING.fullmatch(line):
            findings.setdefault((match[1], match[2]), []).append(int(match[3]))
            text, arrow, outcome = match[4].rpartition(" => ")
            blocker = text.startswith("[blocker]")
            if not arrow or not (
                re.fullmatch(r"fixed \(\s*[^\s)].*\)|rejected: \S.*", outcome)
                or (not blocker and re.fullmatch(r"deferred: #\d+", outcome))
            ):
                blockers.append(f"untriaged finding: {_quote(line[2:])}")
            note = " [fix as written, not checked]" if outcome.startswith("fixed (") else ""
            # cut the text, never the outcome: "Still open" is read from it
            label = f"{match[1]} r{match[2]} F{match[3]} {text}"
            shown.append(f"{_quote(label)} => {_quote(outcome)}{note}")
        else:
            blockers.append(f"unrecognized triage line: {_quote(line)}")
    for key in reviewers - Counter(name for name, _ in rounds):
        blockers.append(f"no review round recorded for {_quote(key)}")
    for name, number in sorted(rounds.keys() | findings.keys()):
        ids = sorted(findings.get((name, number), []))
        # compare lengths first: the declared count is PR text and may be huge
        declared = rounds.get((name, number))
        if len(ids) != declared or ids != list(range(1, len(ids) + 1)):
            blockers.append(
                f"{_quote(name)} r{_quote(number)}: findings do not match the declared count"
            )
    return shown


def finish(root: Path, slug: str, base: str, head: str) -> tuple[list[str], str]:
    """``(blockers, summary)`` for one commit. The summary is empty if anything blocks."""
    if not SLUG.fullmatch(slug):
        raise VerificationError("invalid slug")
    change = _Change(root, base, head)
    raw = change.tree.read(f"plan/{slug}.md", missing_ok=True)
    if raw is None:
        return [f"plan/{slug}.md is not committed"], ""
    front, sections, unclosed = _sections(raw.decode("utf-8", "replace"))
    blockers = ["plan has a code fence that never closes"] if unclosed else []
    if not front:
        blockers.append("plan has no frontmatter")
    steps = [m for line in sections["steps"] if (m := _STEP.match(line))]
    numbers = [m[1] for m in steps]
    if not steps:
        blockers.append("plan has no recognised step under Steps")
    elif numbers != [str(n) for n in range(1, len(steps) + 1)]:
        blockers.append("plan has no steps numbered 1 to n")
    blockers += [
        f"unrecognized step line: {_quote(line)}"
        for line in sections["steps"]
        if _STEP_LIKE.match(line) and not _STEP.match(line)
    ]
    blockers += [
        f"HTML comment under {name}"
        for name in ("steps", "evidence", "review triage")
        if any("<!--" in line for line in sections[name])
    ]
    blockers += [
        f"section heading under {name}: {_quote(line)}"
        for name in ("steps", "evidence", "post-merge")
        for line in sections[name]
        if re.match(r"#+ ", line) and line.rstrip(" #").lower().endswith(tuple(sections))
    ]
    evidence, closed = _evidence(change, sections["evidence"], blockers)
    for number in numbers:
        if number not in closed:
            blockers.append(f"step {number} has no ledger row or commit as evidence")
    findings = _triage(sections["review triage"], _reviewers(front, blockers), blockers)
    blockers += [f"ledger: {_quote(p)}" for p in verification.check_pr(root, base, head)]
    if blockers:
        return blockers, ""
    out = [
        f"## Finish: {slug} @ {head[:12]}",
        "",
        "- Limit: only ledger rows go stale; a cited commit is not checked for staleness.",
        "- Limit: `O<n>` outcomes are not gated.",
        "",
        "### Asks closed",
    ]
    for step in steps:
        out.append(f"- Step {step[1]}: {_quote(step[2])}")
        out += [f"  - {line}" for line in evidence.get(step[1], [])]
    other = [key for key in evidence if key.startswith("O")]
    if other:
        out += ["", "### Outcomes (not gated)"]
        out += [f"- {key}: {line}" for key in other for line in evidence[key]]
    out += ["", "### Review findings", *([f"- {line}" for line in findings] or ["- none"])]
    still_open = [f for f in findings if re.search(r" => deferred: #\d+$", f)]
    still_open += [_quote(line.lstrip("- ")) for line in sections["post-merge"] if line.strip()]
    out += ["", "### Still open", *([f"- {line}" for line in still_open] or ["- nothing recorded"])]
    return [], "\n".join(out) + "\n"


def check(cwd: Path, slug: str, base: str = "origin/main") -> tuple[int, list[str], str]:
    """``(exit code, blockers, summary)`` for the checkout's HEAD: 0 ready, 1 refused, 2 error."""
    try:
        root = verification.checkout(cwd)
        base_sha, head_sha = (
            git_bytes(root, "rev-parse", "--verify", "-q", "--end-of-options", f"{ref}^{{commit}}")
            .decode()
            .strip()
            for ref in (base, "HEAD")
        )
        blockers, summary = finish(root, slug, base_sha, head_sha)
        # The check reads HEAD. graphify-out is left out: Git hooks rewrite it.
        status = ("--no-optional-locks", "status", "--porcelain", "--untracked-files=no")
        if git_bytes(root, *status, "--", ".", ":(exclude)graphify-out"):
            blockers, summary = [*blockers, "working tree has uncommitted changes"], ""
    except (ValueError, OSError) as exc:
        return 2, [str(exc)], ""
    except Exception as exc:  # noqa: BLE001 - any failure is "no verdict", never "ready"
        return 2, [f"{type(exc).__name__}: {_quote(str(exc))}"], ""
    return int(bool(blockers)), blockers, summary
