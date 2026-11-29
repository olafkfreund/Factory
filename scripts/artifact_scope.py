"""Does a PR stay inside the files and dependencies its plan declares? (Factory#3950)

A plan declares its scope in two frontmatter lists, both covered by the approval
digest: ``files:`` (repo-relative paths the PR may change) and ``dependencies:``
(manifests, lockfiles and pins it may change). In the last segment of an entry
``*`` and ``?`` are wildcards; nowhere else, ``*`` never crosses ``/``, and
``**``, a segment that is only ``*``, a leading ``/`` and ``..`` are refused as
``bad-scope-entry``. A deviation section widens ``files:`` (never
``dependencies:``) with a ``files:`` line followed directly by ``- <path>``
items, outside fenced code.

Findings: ``out-of-plan`` for a changed path no ``files:`` entry matches (the
plan's own intent/spec/plan files and ``CHANGELOG.md`` are always allowed), and
``undeclared-dependency`` for a dependency change no ``dependencies:`` entry
names. A plan without a ``files:`` key is not checked at all.

WHAT IT CANNOT DO. It checks what the plan declares, not what it means: a
declared file may still be changed for an undeclared reason, a lockfile is not
parsed, and deviation sections are outside the digest, so whoever edits one
widens the scope.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

from check_artifact_approvals import (
    STAGES,
    Finding,
    deviation_lines,
    split_frontmatter,
    strip_comment,
)

_MANIFESTS = (
    "flake.nix",
    "flake.lock",
    "pyproject.toml",
    "uv.lock",
    "poetry.lock",
    "requirements*.txt",
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "go.mod",
    "go.sum",
    "Cargo.toml",
    "Cargo.lock",
)
_PIN_FILE = ".hub-sha"
_AUTOMATION = (".github/workflows/", ".github/actions/")
# Deliberately broad: flow-style YAML and multiline scalars hide an action ref
# from a ``uses:`` match, so any changed line that could carry one counts.
_PIN_LINE = re.compile(r"[+-].*(?:\buses\b|@|\bHUB_SHA\b)")
_LIST_KEY = re.compile(r"(files|dependencies):(.*)")
_ITEM = re.compile(r"\s*-\s+(.*)")
_DEVIATION_FILES = re.compile(r" {0,3}files:\s*")
_OUT_OF_PLAN_FIX = "add it to the plan's `files:` (or a deviation's `files:`) or revert it"
_DEPENDENCY_FIX = "declare it under `dependencies:`"


@dataclass(frozen=True)
class Scope:
    """``files`` is ``None`` when the plan declares no scope."""

    files: tuple[str, ...] | None
    dependencies: tuple[str, ...]
    errors: tuple[str, ...]


def _valid(entry: str) -> bool:
    parts = entry.split("/")
    last = parts[-1]
    return not (
        re.search(r"\s", entry)
        or "**" in entry
        or any(part in ("", ".", "..") for part in parts)
        or any("*" in part or "?" in part for part in parts[:-1])
        or ("*" in last and not last.strip("*?"))
    )


def _entry(value: str) -> str:
    return strip_comment(value).strip("\"'`")


def _frontmatter_lists(lines: Sequence[str]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in lines:
        key = _LIST_KEY.fullmatch(line)
        item = _ITEM.fullmatch(line)
        if key:
            current = found.setdefault(key.group(1), [])
            inline = strip_comment(key.group(2))
            if inline not in ("", "[]"):
                current.append(inline)  # flow style: refused as an entry, never dropped
        elif item and current is not None:
            current.append(_entry(item.group(1)))
        elif line.strip() and not line.lstrip().startswith("#"):
            current = None
    return found


def _deviation_files(lines: Sequence[str]) -> list[str]:
    found: list[str] = []
    listing = False
    for line in lines:
        item = _ITEM.fullmatch(line)
        if listing and item:
            found.append(_entry(item.group(1)))
        else:
            listing = bool(_DEVIATION_FILES.fullmatch(line))
    return found


def parse_scope(plan_text: str) -> Scope:
    lines, end = split_frontmatter(plan_text)
    lists = _frontmatter_lists(lines[1:end])
    declared = "files" in lists
    files = lists.get("files", []) + _deviation_files(deviation_lines(lines[end:]))
    dependencies = lists.get("dependencies", [])
    errors = [e for e in files + dependencies if not _valid(e)]
    return Scope(
        tuple(filter(_valid, files)) if declared else None,
        tuple(filter(_valid, dependencies)),
        tuple(errors) if declared else (),
    )


def matches(entry: str, path: str) -> bool:
    """Does the valid scope *entry* cover *path*?"""
    *dirs, last = entry.split("/")
    *path_dirs, name = path.split("/")
    # ``[`` is literal in a path (``[id].tsx``), not an fnmatch character class.
    return dirs == path_dirs and fnmatchcase(name, last.replace("[", "[[]"))


def changed_paths(name_status: str) -> list[str]:
    """Every path in ``git diff --name-status -M -z`` output, both sides of a rename."""
    fields = iter(name_status.split("\0"))
    paths: list[str] = []
    for status in fields:
        if status:
            sides = 2 if status[0] in "RC" else 1
            paths += [next(fields) for _ in range(sides)]
    return paths


def _changes_pin(diff: str) -> bool:
    lines = diff.split("\n")
    hunks = next((i for i, line in enumerate(lines) if line.startswith("@@")), len(lines))
    return any(_PIN_LINE.match(line) for line in lines[hunks:])


def dependency_paths(changed: Iterable[str], diffs: Mapping[str, str], head: Path) -> set[str]:
    """The changed paths that change a dependency.

    *diffs* must hold the unified diff of every changed workflow and action file
    (a missing one raises ``KeyError``); *head* is the PR's tree.
    """
    paths = set(changed)
    # A pin file the PR removes still marks its directory as vendored.
    removed = {PurePosixPath(p).parent for p in paths if PurePosixPath(p).name == _PIN_FILE}

    def is_dependency(path: str) -> bool:
        pure = PurePosixPath(path)
        return (
            pure.name == _PIN_FILE
            or any(fnmatchcase(pure.name, pattern) for pattern in _MANIFESTS)
            or any(d in removed or (head / d / _PIN_FILE).is_file() for d in pure.parents)
            or (path.startswith(_AUTOMATION) and _changes_pin(diffs[path]))
        )

    return set(filter(is_dependency, paths))


def scope_findings(
    plan_text: str, changed: Iterable[str], diffs: Mapping[str, str], head: Path, slug: str
) -> list[Finding]:
    """Findings for the *changed* paths of the PR implementing plan *slug*."""
    scope = parse_scope(plan_text)
    if scope.files is None:
        return []
    paths = sorted(set(changed))
    allowed = {"CHANGELOG.md", *(f"{stage}/{slug}.md" for stage in STAGES)}
    findings = [
        Finding(f"plan/{slug}.md", "bad-scope-entry", f"{entry!r} is not a valid scope entry")
        for entry in scope.errors
    ]
    findings += [
        Finding(path, "out-of-plan", _OUT_OF_PLAN_FIX)
        for path in paths
        if path not in allowed and not any(matches(e, path) for e in scope.files)
    ]
    findings += [
        Finding(path, "undeclared-dependency", _DEPENDENCY_FIX)
        for path in sorted(dependency_paths(paths, diffs, head))
        if not any(matches(e, path) for e in scope.dependencies)
    ]
    return findings
