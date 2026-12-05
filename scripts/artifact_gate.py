#!/usr/bin/env python3
"""Does this PR implement an approved, intact plan? (Factory#3949)

Run by ``.github/workflows/artifact-gate.yml`` under ``pull_request_target``,
from a checkout of the BASE commit, so a PR cannot loosen the gate judging it.

The safe-``pull_request_target`` rules, all mandatory:

* the PR head is checked out only as data: nothing from it is executed,
  imported, sourced or installed;
* only base code runs, and it only runs ``git`` against the head checkout;
* PR-controlled strings arrive through environment variables only.

An implementation PR also gets a scope section: files and dependency changes
the plan does not declare (``artifact_scope.py``, #3950). With ``SCOPE_MODE``
``"block"`` a finding fails the PR and a scope-collection error exits 2; a plan
without ``files:`` is still "not checked".

WHAT IT CANNOT DO. It does not prove who approved a plan (agents act as the
owner, #611), or that a change within the declared scope is what the plan meant.

Usage:
    python3 -I base/scripts/artifact_gate.py

Environment: PR_BODY, PR_AUTHOR, HEAD_REF, BASE_SHA, HEAD_SHA, HEAD_DIR; the
summary is appended to GITHUB_STEP_SUMMARY when set.

Exit codes:
    0 - pass
    1 - the PR fails the gate
    2 - no verdict: bad input, unreadable artifact, git or API failure
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

# -I leaves the script's own directory off sys.path; the base checker lives there.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import artifact_scope
import check_artifact_approvals as approvals

# "report" lists scope findings; "block" fails the PR on them (#3950: block since 2026-11-30).
SCOPE_MODE = "block"
_SLUG = r"\d{4}-\d{2}-\d{2}-\d+-[a-z0-9-]+"
_ARTIFACT = re.compile(rf"(?:intent|spec|plan)/({_SLUG})\.md", re.ASCII)
_PLAN_LINK = re.compile(rf"(?<![A-Za-z0-9_-])plan/({_SLUG})\.md", re.ASCII)
_HEAD_REF = re.compile(r"[a-z]+/(\d+)-[a-z0-9-]+", re.ASCII)
_AUTHOR = re.compile(r"[A-Za-z0-9-]+(\[bot\])?")
_CODE_DIRS = ("scripts/", "shared/", "apis/", ".github/workflows/")
_DEPENDENCY_FILES = frozenset(
    [
        "flake.nix",
        "flake.lock",
        "pyproject.toml",
        "uv.lock",
        "poetry.lock",
        "package.json",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "go.mod",
        "go.sum",
        "Cargo.toml",
        "Cargo.lock",
    ]
)
_REQUIREMENTS = re.compile(r"requirements[^/]*\.txt")
_DEPENDENCY_DIRS = (".github/workflows/", ".github/actions/")
# A workflow/action change counts as a dependency bump only if every changed
# line is a `uses:` pin (Codex diff review round 2).
_USES_LINE = re.compile(r"[+-][ \t]*(?:-[ \t]*)?uses:[ \t]*\S+[ \t]*(?:#.*)?")
_FIX = "link exactly one plan/<date>-<issue>-<slug>.md in the PR body"


class GateError(Exception):
    """The PR fails the gate; the message says how to fix it."""


@dataclass(frozen=True)
class Change:
    status: str  # one letter of `git diff --name-status`; a rename is D + A
    path: str


def _git(head: Path, *args: str, errors: str = "replace") -> str:
    done = subprocess.run(  # noqa: S603 - list argv, no shell; args are validated SHAs
        ["git", "-C", str(head), *args],  # noqa: S607
        check=True,
        capture_output=True,
    )
    return done.stdout.decode("utf-8", errors=errors)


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


def uses_only(head: Path, base_sha: str, head_sha: str, paths: Sequence[str]) -> bool:
    """Every changed line in the workflow/action *paths* is a ``uses:`` pin."""
    pinned = [p for p in paths if p.startswith(_DEPENDENCY_DIRS)]
    if not pinned:
        return True
    diff = ("diff", "-U0", "--no-renames", "--no-ext-diff", "--no-textconv")
    out = _git(head, *diff, f"{base_sha}...{head_sha}", "--", *pinned)
    body = [
        line
        for line in out.splitlines()
        if line[:1] in "+-" and not line.startswith(("+++ ", "--- "))
    ]
    return bool(body) and all(_USES_LINE.fullmatch(line) for line in body)


def _is_link(head: Path, path: str) -> bool:
    return (head / path).is_symlink() or (head / path).parent.is_symlink()


def is_artifact(path: str, head: Path) -> bool:
    """A canonically named artifact that is a regular file in head, or deleted."""
    if not _ARTIFACT.fullmatch(path):
        return False
    target = head / path
    return not os.path.lexists(target) or (target.is_file() and not _is_link(head, path))


def _is_dependency_file(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return (
        name in _DEPENDENCY_FILES
        or bool(_REQUIREMENTS.fullmatch(name))
        or path.startswith(_DEPENDENCY_DIRS)
    )


def _is_mechanical(changed: Sequence[Change], counts: tuple[int, int] | None, head: Path) -> bool:
    """One modified regular file: flake.lock, or a one-line edit outside code and artifacts."""
    if [c.status for c in changed] != ["M"]:
        return False
    path = changed[0].path
    if not (head / path).is_file() or _is_link(head, path):
        return False
    if path == "flake.lock":
        return True
    return counts == (1, 1) and not (path.startswith(_CODE_DIRS) or _ARTIFACT.fullmatch(path))


def classify(
    author: str,
    changed: Sequence[Change],
    counts: tuple[int, int] | None,
    head: Path,
    pins_only: bool = True,
) -> str:
    """The first class, in the approved order, that the PR falls into."""
    paths = [c.path for c in changed]
    if author == "dependabot[bot]" and pins_only and all(map(_is_dependency_file, paths)):
        return "dependency-bot"
    if _is_mechanical(changed, counts, head):
        return "mechanical"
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
        if not own:
            raise GateError(
                f"the branch names issue {issue}, which has no plan: "
                f"add plan/<date>-{issue}-<slug>.md"
            )
        if links - set(own):
            raise GateError(
                f"the PR body links {', '.join(sorted(links - set(own)))}, but the branch "
                f"names issue {issue} (plans: {', '.join(own)}): {_FIX}"
            )
        # One issue may carry several plans; then the body says which one.
        chosen = links or set(own)
        if len(chosen) != 1:
            raise GateError(
                f"issue {issue} has {len(own)} plans ({', '.join(own)}): "
                "link the one this PR implements in the PR body"
            )
        return chosen.pop()
    if len(links) != 1:
        raise GateError(f"{len(links)} plan links in the PR body: {_FIX}")
    slug = links.pop()
    if slug not in plans:
        raise GateError(f"plan/{slug}.md is not a file in this PR's head: {_FIX}")
    return slug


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


def _scope_findings(
    env: Mapping[str, str], head: Path, slug: str, plan: str
) -> list[approvals.Finding]:
    span = f"{env['BASE_SHA']}...{env['HEAD_SHA']}"
    # Strict decoding: a replaced byte would name a file that does not exist.
    names = _git(head, "diff", "--name-status", "-M", "-z", span, "--", errors="strict")
    paths = artifact_scope.changed_paths(names)
    # --text: a .gitattributes in head must not hide a pin change as "binary".
    diff = ("diff", "--no-renames", "--no-ext-diff", "--no-textconv", "--text", span, "--")
    diffs = {
        p: _git(head, "--literal-pathspecs", *diff, p, errors="strict")
        for p in paths
        if p.startswith(_DEPENDENCY_DIRS)
    }
    return artifact_scope.scope_findings(plan, paths, diffs, head, slug)


def _scope(env: Mapping[str, str], head: Path, slug: str, plan: str) -> tuple[str, list[str]]:
    """The scope section of the summary: its heading and one line per finding."""
    title = f"Scope ({'blocking' if SCOPE_MODE == 'block' else 'report only'})"
    try:
        if artifact_scope.parse_scope(plan).files is None:
            return f"{title}: scope not declared; not checked", []
        found = _scope_findings(env, head, slug, plan)
    except (subprocess.SubprocessError, OSError, ValueError, KeyError) as exc:
        if SCOPE_MODE == "block":
            raise  # run() turns it into "no verdict"
        return f"{title}: unavailable — {exc}", []
    return f"{title}: {len(found)} finding(s)", [f"scope: {f}" for f in found]


_FINISH_CITES = 32


def _finish(env: Mapping[str, str], head: Path, slug: str) -> list[str]:
    """The finish section. Report only: whatever fails here, the verdict stands.

    Reads Git objects of HEAD_SHA only; no file under ``head/`` is opened.
    """
    title = "Finish (report only)"
    try:
        shared = str(Path(__file__).resolve().parents[1] / "shared" / "factory-cli")
        if shared not in sys.path:
            sys.path.insert(0, shared)
        # Lazy: a base without shared/ must still produce a verdict.
        import gate_evidence  # noqa: PLC0415
        from factory_cli import finish, verification  # noqa: PLC0415

        tree = verification.Tree(head, env["HEAD_SHA"])
        result = finish.check_tree(tree, slug)
        files = result["files"]
        # Bounded: the cited paths and their blobs are chosen by the pull request.
        cites = [
            f"finish: cites {path} {gate_evidence.digest_bytes(tree.read(path) or b'')}"
            if finish.blob_size(tree, path) <= finish.BLOB_LIMIT
            else f"finish: cites {path} not hashed (larger than 1 MiB)"
            for path in files[:_FINISH_CITES]
        ]
        if len(files) > _FINISH_CITES:
            cites.append(f"finish: {len(files) - _FINISH_CITES} more cited file(s) not hashed")
    except (ImportError, ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        return [f"{title}: unavailable — {type(exc).__name__}"]
    blockers, warnings = result["blockers"], result["warnings"]
    return [
        f"{title}: {len(blockers)} blocker(s), {len(warnings)} warning(s)",
        *(f"finish: {blocker}" for blocker in blockers),
        *(f"finish: warning: {warning}" for warning in warnings),
        *cites,
    ]


def _implementation(env: Mapping[str, str], head: Path) -> tuple[str, list[str], list[str]]:
    """Slug, summary lines and findings of a PR that must implement an approved plan."""
    slug = resolve_slug(env["PR_BODY"], env["HEAD_REF"], head)
    findings = _check_slug(head, slug)
    plan = approvals.parse(head / "plan" / f"{slug}.md")
    if plan.meta.get("status") != "approved":
        findings.append(f"plan/{slug}.md is not approved: get it approved before implementing")
    title, scope = _scope(env, head, slug, plan.text)
    lines = [f"plan: plan/{slug}.md", title]
    (findings if SCOPE_MODE == "block" else lines).extend(scope)
    lines += _finish(env, head, slug)
    return slug, lines, findings


def _validate(env: Mapping[str, str]) -> None:
    """Reject malformed input."""
    for name in ("BASE_SHA", "HEAD_SHA"):
        if not re.fullmatch(r"[0-9a-f]{40}", env[name]):
            raise ValueError(f"{name} is not a full commit SHA")
    if not _AUTHOR.fullmatch(env["PR_AUTHOR"]):
        raise ValueError("PR_AUTHOR is not a login")


def _judge(env: Mapping[str, str]) -> tuple[int, list[str]]:
    _validate(env)
    head = Path(env["HEAD_DIR"])
    base_sha, head_sha = env["BASE_SHA"], env["HEAD_SHA"]
    changed = changes(head, base_sha, head_sha)
    counts = line_counts(head, base_sha, head_sha)
    pins = uses_only(head, base_sha, head_sha, [c.path for c in changed])
    kind = classify(env["PR_AUTHOR"], changed, counts, head, pins)
    lines = [f"class: {kind}"]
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
                slug, info, problems = _implementation(env, head)
                lines += info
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
