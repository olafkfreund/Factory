#!/usr/bin/env python3
"""Does this PR implement an approved, intact plan? (Factory#3949)

Run by ``.github/workflows/artifact-gate.yml`` under ``pull_request_target``,
from a checkout of the BASE commit, so a PR cannot loosen the gate judging it.

The safe-``pull_request_target`` rules, all mandatory:

* the PR head is checked out only as data: nothing from it is executed,
  imported, sourced or installed;
* only base code runs, and it only runs ``git`` against the head checkout;
* PR-controlled strings arrive through environment variables only.

WHAT IT CANNOT DO. It does not prove who approved a plan, or who set the
``artifact:exempt`` label: agents act as the owner (#611).

Usage:
    python3 -I base/scripts/artifact_gate.py

Environment: PR_BODY, PR_LABELS (JSON array), PR_AUTHOR, PR_NUMBER, HEAD_REF,
BASE_SHA, HEAD_SHA, HEAD_DIR; for the label exemption also GITHUB_TOKEN and
GITHUB_REPOSITORY; the summary is appended to GITHUB_STEP_SUMMARY when set.

Exit codes:
    0 - pass
    1 - the PR fails the gate
    2 - no verdict: bad input, unreadable artifact, git or API failure
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# -I leaves the script's own directory off sys.path; the base checker lives there.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_artifact_approvals as approvals
from gate_evidence import GITHUB_API, fetch_github_json

LABEL = "artifact:exempt"
_SLUG = r"\d{4}-\d{2}-\d{2}-\d+-[a-z0-9-]+"
_ARTIFACT = re.compile(rf"(?:intent|spec|plan)/({_SLUG})\.md", re.ASCII)
_PLAN_LINK = re.compile(rf"(?<![A-Za-z0-9_-])plan/({_SLUG})\.md", re.ASCII)
_HEAD_REF = re.compile(r"[a-z]+/(\d+)-[a-z0-9-]+", re.ASCII)
_AUTHOR = re.compile(r"[A-Za-z0-9-]+(\[bot\])?")
_CODE_DIRS = ("scripts/", "shared/", "apis/", ".github/workflows/")
_PER_PAGE = 100
_FIX = f"link exactly one plan/<date>-<issue>-<slug>.md in the PR body, or add {LABEL}"


class GateError(Exception):
    """The PR fails the gate; the message says how to fix it."""


@dataclass(frozen=True)
class Change:
    status: str  # one letter of `git diff --name-status`; a rename is D + A
    path: str


def _git(head: Path, *args: str) -> str:
    done = subprocess.run(  # noqa: S603 - list argv, no shell; args are validated SHAs
        ["git", "-C", str(head), *args],  # noqa: S607
        check=True,
        capture_output=True,
    )
    return done.stdout.decode("utf-8", errors="replace")


def changes(head: Path, base_sha: str, head_sha: str) -> list[Change]:
    out = _git(head, "diff", "--name-status", "-M", "-z", f"{base_sha}...{head_sha}", "--")
    fields = iter(out.split("\0"))
    found: list[Change] = []
    for status in fields:
        if not status:
            continue
        if status.startswith("R"):
            found += [Change("D", next(fields)), Change("A", next(fields))]
        else:
            found.append(Change(status[0], next(fields)))
    return found


def line_counts(head: Path, base_sha: str, head_sha: str) -> tuple[int, int] | None:
    """Total added and removed lines, or ``None`` when a binary file changed."""
    diff = ("diff", "--numstat", "--no-renames", "--no-ext-diff", "--no-textconv", "-z")
    out = _git(head, *diff, f"{base_sha}...{head_sha}", "--")
    rows = [row.split("\t", 2) for row in out.split("\0") if row]
    if any(row[0] == "-" for row in rows):
        return None
    return sum(int(row[0]) for row in rows), sum(int(row[1]) for row in rows)


def _is_link(head: Path, path: str) -> bool:
    return (head / path).is_symlink() or (head / path).parent.is_symlink()


def is_artifact(path: str, head: Path) -> bool:
    """A canonically named artifact that is a regular file in head, or deleted."""
    if not _ARTIFACT.fullmatch(path):
        return False
    target = head / path
    return not os.path.lexists(target) or (target.is_file() and not _is_link(head, path))


def classify(
    author: str,
    changed: Sequence[Change],
    counts: tuple[int, int] | None,
    label_ok: bool,
    head: Path,
) -> str:
    """The first class, in the approved order, that the PR falls into."""
    paths = [c.path for c in changed]
    one_line = (
        counts == (1, 1)
        and [c.status for c in changed] == ["M"]
        and not (paths[0].startswith(_CODE_DIRS) or _ARTIFACT.fullmatch(paths[0]))
    )
    if author == "dependabot[bot]":
        return "dependency-bot"
    if paths == ["flake.lock"] or one_line:
        return "mechanical"
    if label_ok:
        return "label"
    if all(is_artifact(p, head) for p in paths):
        return "artifact"
    return "implementation"


def _plans(head: Path) -> list[str]:
    return sorted(
        p.stem
        for p in (head / "plan").glob("*.md")
        if _ARTIFACT.fullmatch(f"plan/{p.name}")
        and p.is_file()
        and not _is_link(head, f"plan/{p.name}")
    )


def resolve_slug(body: str, head_ref: str, head: Path) -> str:
    """The slug of the plan this PR implements. The body is only searched."""
    links: set[str] = set(_PLAN_LINK.findall(body))
    plans = _plans(head)
    ref = _HEAD_REF.fullmatch(head_ref)
    if ref:
        issue = ref.group(1)
        own = [s for s in plans if s.split("-")[3] == issue]
        if len(own) != 1:
            raise GateError(
                f"the branch names issue {issue}, which needs exactly one plan; "
                f"found {len(own)}: add plan/<date>-{issue}-<slug>.md or add {LABEL}"
            )
        if links - set(own):
            raise GateError(
                f"the PR body links {', '.join(sorted(links - set(own)))}, but the branch "
                f"names issue {issue} (plan {own[0]}): {_FIX}"
            )
        return own[0]
    if len(links) != 1:
        raise GateError(f"{len(links)} plan links in the PR body: {_FIX}")
    slug = links.pop()
    if slug not in plans:
        raise GateError(f"plan/{slug}.md is not a file in this PR's head: {_FIX}")
    return slug


def label_exempt_ok(events_json: str, head_commit_time: str) -> tuple[bool, str]:
    """Was ``artifact:exempt`` set after the head commit? Returns (ok, reason)."""
    labelled = [
        (datetime.fromisoformat(e["created_at"]), (e.get("actor") or {}).get("login", "unknown"))
        for e in json.loads(events_json)
        if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == LABEL
    ]
    if not labelled:
        return False, f"{LABEL} is present but has no label event"
    when, actor = max(labelled)
    # shortcut: the commit date is set by whoever commits, so a backdated push keeps
    # the label; compare against a server-side push time if that is ever abused.
    if when <= datetime.fromisoformat(head_commit_time):
        return False, f"{LABEL} is older than the head commit: re-apply the label"
    return True, f"{LABEL} set by {actor} after the latest commit"


def _fetch_events(repo: str, number: str) -> str:
    url = f"{GITHUB_API}/repos/{repo}/issues/{number}/events?per_page={_PER_PAGE}"
    events: list[object] = []
    page = 1
    while True:
        batch = fetch_github_json(f"{url}&page={page}")
        if not isinstance(batch, list):
            raise ValueError("the issue events API did not return a list")
        events += batch
        if len(batch) < _PER_PAGE:
            return json.dumps(events)
        page += 1


def _deleted_approved(head: Path, base_sha: str, head_sha: str, path: str) -> bool:
    start = _git(head, "merge-base", base_sha, head_sha).strip()
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / Path(path).name
        copy.write_text(_git(head, "show", f"{start}:{path}"), encoding="utf-8")
        return approvals.parse(copy).meta.get("status") == "approved"


def _check_slug(head: Path, slug: str) -> list[str]:
    paths = [f"{stage}/{slug}.md" for stage in approvals.STAGES]
    # The checker follows symlinks, so a linked artifact is refused before it reads one.
    linked = [f"{p}: symlinked artifact" for p in paths if _is_link(head, p)]
    if linked:
        return linked
    if not any((head / p).is_file() for p in paths):
        return []  # every file of the slug was deleted; deletions are judged separately
    return [str(f) for f in approvals.check(head, slug)]


def _implementation(env: Mapping[str, str], head: Path) -> tuple[str, list[str]]:
    slug = resolve_slug(env["PR_BODY"], env["HEAD_REF"], head)
    findings = _check_slug(head, slug)
    plan = approvals.parse(head / "plan" / f"{slug}.md")
    if plan.meta.get("status") != "approved":
        findings.append(f"plan/{slug}.md is not approved: get it approved before implementing")
    return slug, findings


def _validated(env: Mapping[str, str]) -> list[str]:
    """Reject malformed input; returns the PR's labels."""
    for name in ("BASE_SHA", "HEAD_SHA"):
        if not re.fullmatch(r"[0-9a-f]{40}", env[name]):
            raise ValueError(f"{name} is not a full commit SHA")
    if not _AUTHOR.fullmatch(env["PR_AUTHOR"]):
        raise ValueError("PR_AUTHOR is not a login")
    labels = json.loads(env["PR_LABELS"])
    if not isinstance(labels, list) or not all(isinstance(x, str) for x in labels):
        raise ValueError("PR_LABELS is not a JSON array of strings")
    return labels


def _judge(env: Mapping[str, str]) -> tuple[int, list[str]]:
    labels = _validated(env)
    head = Path(env["HEAD_DIR"])
    base_sha, head_sha = env["BASE_SHA"], env["HEAD_SHA"]
    changed = changes(head, base_sha, head_sha)
    label_ok, label_note = False, ""
    if LABEL in labels:
        if not re.fullmatch(r"\d+", env["PR_NUMBER"]):
            raise ValueError("PR_NUMBER is not a number")
        label_ok, label_note = label_exempt_ok(
            _fetch_events(env["GITHUB_REPOSITORY"], env["PR_NUMBER"]),
            _git(head, "log", "-1", "--format=%cI", head_sha, "--").strip(),
        )
    counts = line_counts(head, base_sha, head_sha)
    kind = classify(env["PR_AUTHOR"], changed, counts, label_ok, head)
    lines = [f"class: {kind}"] + ([label_note] if label_note else [])
    findings = [
        f"{c.path}: an approved artifact is deleted or renamed"
        for c in changed
        if c.status == "D"
        and _ARTIFACT.fullmatch(c.path)
        and _deleted_approved(head, base_sha, head_sha, c.path)
    ]
    if kind in ("artifact", "implementation"):
        slugs = {m.group(1) for c in changed if (m := _ARTIFACT.fullmatch(c.path))}
        if kind == "implementation":
            try:
                slug, problems = _implementation(env, head)
                lines.append(f"plan: plan/{slug}.md")
                findings += problems
                slugs.discard(slug)
            except GateError as exc:
                findings.append(str(exc))
        for slug in sorted(slugs):
            findings += _check_slug(head, slug)
    return (1 if findings else 0), lines + findings


def run(env: Mapping[str, str]) -> tuple[int, list[str]]:
    try:
        code, lines = _judge(env)
    except KeyError as exc:
        code, lines = 2, [f"ERROR: missing input {exc}"]
    except (approvals.UnreadableError, subprocess.CalledProcessError, OSError, ValueError) as exc:
        code, lines = 2, [f"ERROR: {exc}"]
    verdict = {0: "pass", 1: "fail", 2: "no verdict"}[code]
    # File names and frontmatter values come from the PR: one printable line each.
    clean = ["".join(c if c.isprintable() else "?" for c in line) for line in lines]
    return code, [f"artifact gate: {verdict}", *clean]


def main() -> int:
    code, lines = run(os.environ)
    text = "\n".join([lines[0], *(f"- {line}" for line in lines[1:])])
    print(text)  # noqa: T201
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write(text + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
