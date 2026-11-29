#!/usr/bin/env python3
"""Decide a Factory task issue's difficulty tier, raising it on risk (Factory#3951).

The declared Difficulty can be too low for what the task touches. A risk trigger
(.github/factory-risk-triggers.toml) in the title, context or acceptance criteria
raises the tier to ``hard``; nothing here ever lowers it below the declaration.

Precedence: not a Factory task -> no change; ``Change mode`` migration -> hard;
label ``factory:risk-reviewed`` -> declared tier; any trigger -> hard; otherwise
the declared tier, and no change when there is none.

Usage:
    python3 -I scripts/factory_risk_tier.py --issue issue.json
    # issue.json: {"title": str, "body": str | null, "labels": [str, ...]}

Writes ``tier`` (low|medium|hard, empty = no change), ``raised``, ``reason`` and
``matches`` as key=value lines to --output (default $GITHUB_OUTPUT, else stdout).

Exit codes:
    0 - a decision was made
    2 - the issue, trigger file or issue form could not be read
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tomllib
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

_GITHUB = Path(__file__).resolve().parent.parent / ".github"
_FORM = _GITHUB / "ISSUE_TEMPLATE" / "factory-task.yml"
_TRIGGERS = _GITHUB / "factory-risk-triggers.toml"
_SCANNED = ("title", "context", "acceptance criteria")
_TIERS = ("low", "medium", "hard")

Triggers = dict[str, re.Pattern[str]]


@dataclass(frozen=True)
class Decision:
    tier: str | None
    raised: bool
    reason: str
    matches: dict[str, list[str]] = field(default_factory=dict)


def form_headings(path: Path = _FORM) -> list[str]:
    """The issue form's field labels, lower-cased, in form order."""
    text = path.read_text(encoding="utf-8")
    found = re.findall(r"^[ \t]+label:[ \t]*(.+?)[ \t]*$", text, re.MULTILINE)
    if not found:
        raise ValueError(f"no field labels in {path}")
    return [label.strip("\"'").lower() for label in found]


def _cuts(body: str, headings: Sequence[str]) -> list[tuple[str, int, int]]:
    """(label, heading start, value start) for every line that is a form heading."""
    cuts = []
    for m in re.finditer(r"^###[ \t]+(.+?)[ \t]*$", body, re.MULTILINE):
        name = m.group(1).lower()
        if name in headings:
            cuts.append((name, m.start(), m.end()))
    return cuts


def _duplicated(body: str, headings: Sequence[str]) -> bool:
    names = [name for name, _, _ in _cuts(body, headings)]
    return len(names) != len(set(names))


def sections(body: str, headings: Sequence[str]) -> dict[str, str]:
    """Split a rendered issue form into label -> value.

    Only the form's own headings cut, in form order, so a ``###`` the filer typed
    stays inside its field. With a repeated form heading the order is unusable:
    every one cuts and the last wins (the form renders the dropdowns last).
    """
    cuts = _cuts(body, headings)
    if not _duplicated(body, headings):
        ordered: list[tuple[str, int, int]] = []
        for cut in cuts:
            if not ordered or headings.index(cut[0]) > headings.index(ordered[-1][0]):
                ordered.append(cut)
        cuts = ordered
    ends = [start for _, start, _ in cuts[1:]] + [len(body)]
    out = {}
    for (name, _, begin), end in zip(cuts, ends, strict=False):
        value = body[begin:end].strip()
        out[name] = "" if value == "_No response_" else value
    return out


def _term_pattern(term: str) -> str:
    return r"[\s-]+".join(re.escape(word) for word in re.split(r"[\s-]+", term.strip()))


def load_triggers(path: Path) -> Triggers:
    """One pattern per category; an empty or malformed table is an error."""
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    out: Triggers = {}
    for category, table in data.items():
        terms = table.get("terms") if isinstance(table, dict) else None
        if not isinstance(terms, list) or not terms:
            raise ValueError(f"[{category}] needs a non-empty terms list")
        if not all(isinstance(t, str) and t.strip() for t in terms):
            raise ValueError(f"[{category}] has a blank or non-string term")
        alternatives = "|".join(_term_pattern(t) for t in terms)
        out[category] = re.compile(rf"\b(?:{alternatives})(?:es|s)?\b", re.IGNORECASE)
    if not out:
        raise ValueError(f"no trigger tables in {path}")
    return out


def _find(texts: Sequence[str], triggers: Mapping[str, re.Pattern[str]]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for category, pattern in triggers.items():
        words = [" ".join(w.lower().split()) for text in texts for w in pattern.findall(text)]
        if words:
            found[category] = list(dict.fromkeys(words))
    return found


def decide_tier(
    issue: Mapping[str, object], triggers: Triggers, headings: Sequence[str]
) -> Decision:
    title = str(issue.get("title") or "")
    body = str(issue.get("body") or "").replace("\r\n", "\n")
    raw_labels = issue.get("labels")
    labels: Collection[object] = raw_labels if isinstance(raw_labels, list) else []
    parts = sections(body, headings)

    if "difficulty" not in parts and "### Difficulty" not in body and "pfactory" not in labels:
        return Decision(None, False, "not a Factory task")

    difficulty = parts.get("difficulty", "").lower()
    declared = next((t for t in _TIERS if difficulty.startswith(t)), None)

    if parts.get("change mode", "").lower().startswith("migration"):
        return Decision("hard", False, "change mode is migration")
    if "factory:risk-reviewed" in labels:
        return Decision(declared, False, "factory:risk-reviewed: declared difficulty")

    if _duplicated(body, headings):
        texts = [title, body]
    else:
        texts = [title, *(parts.get(name, "") for name in _SCANNED)]
    matches = _find(texts, triggers)
    if matches:
        return Decision("hard", declared != "hard", "risk trigger", matches)
    reason = "declared difficulty" if declared else "no recognisable difficulty"
    return Decision(declared, False, reason)


def _render(decision: Decision) -> str:
    matches = "; ".join(f"{cat}: {', '.join(words)}" for cat, words in decision.matches.items())
    values = {
        "tier": decision.tier or "",
        "raised": "true" if decision.raised else "false",
        "reason": decision.reason,
        "matches": matches,
    }
    if any("\n" in v or "\r" in v for v in values.values()):
        raise ValueError("output values must be single lines")
    return "".join(f"{key}={value}\n" for key, value in values.items())


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--issue", type=Path, required=True, help="issue JSON file")
    parser.add_argument("--triggers", type=Path, default=_TRIGGERS)
    parser.add_argument("--output", type=Path, help="default: $GITHUB_OUTPUT, else stdout")
    args = parser.parse_args(argv)

    try:
        issue = json.loads(args.issue.read_text(encoding="utf-8"))
        if not isinstance(issue, dict):
            raise ValueError("issue JSON is not an object")
        triggers = load_triggers(args.triggers)
        headings = form_headings()
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"factory_risk_tier: {exc}\n")
        return 2

    text = _render(decide_tier(issue, triggers, headings))
    output = args.output or os.environ.get("GITHUB_OUTPUT")
    if output:
        with Path(output).open("a", encoding="utf-8") as handle:
            handle.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
