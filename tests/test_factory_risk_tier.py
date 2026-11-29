"""Risk-triggered factory:hard (Factory#3951)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import factory_risk_tier as rt

TRIGGERS = rt.load_triggers(rt._TRIGGERS)
HEADINGS = rt.form_headings()
CREATE = "create (new functionality)"
MIGRATION = "migration (rewrite / port — forces Hard)"


def form(
    context: str = "Add a button.",
    difficulty: str = "Low",
    mode: str = CREATE,
    target: str = "owner/repo",
) -> str:
    fields = [
        ("Title", "A task"),
        ("Context", context),
        ("Acceptance criteria", "- it works"),
        ("Target repository", target),
        ("Difficulty", difficulty),
        ("Change mode", mode),
    ]
    return "\n\n".join(f"### {label}\n\n{value}" for label, value in fields)


def decide(body: str, labels: tuple[str, ...] = (), title: str = "[task] a task") -> rt.Decision:
    issue = {"title": title, "body": body, "labels": list(labels)}
    return rt.decide_tier(issue, TRIGGERS, HEADINGS)


def test_form_headings_match_the_template_order() -> None:
    assert HEADINGS == [
        "title",
        "context",
        "acceptance criteria",
        "target repository",
        "difficulty",
        "change mode",
    ]


def test_every_category_loads() -> None:
    assert set(TRIGGERS) == {"auth", "secrets", "money", "personal_data", "schema", "infra"}


@pytest.mark.parametrize("difficulty", ["Low", "Medium", "Hard"])
def test_no_trigger_keeps_declared_tier(difficulty: str) -> None:
    got = decide(form(difficulty=difficulty))
    assert (got.tier, got.raised) == (difficulty.lower(), False)


def test_trigger_raises_low_to_hard() -> None:
    got = decide(form("rotate the OIDC client secret"))
    assert (got.tier, got.raised) == ("hard", True)
    assert got.matches == {"auth": ["oidc"], "secrets": ["secret"]}


def test_hard_stays_hard_without_raising() -> None:
    got = decide(form("fix login", difficulty="Hard"))
    assert (got.tier, got.raised) == ("hard", False)


@pytest.mark.parametrize("labels", [(), ("factory:risk-reviewed",)])
def test_migration_is_hard_even_with_override(labels: tuple[str, ...]) -> None:
    assert decide(form(difficulty="Medium", mode=MIGRATION), labels).tier == "hard"


def test_override_gives_declared_tier() -> None:
    got = decide(form("rotate the OIDC secret"), ("factory:risk-reviewed",))
    assert (got.tier, got.raised) == ("low", False)


def test_not_a_factory_task() -> None:
    assert decide("the login is broken").tier is None


def test_no_difficulty_and_no_trigger_is_no_change() -> None:
    assert decide(form(difficulty="_No response_"), ("pfactory",)).tier is None


@pytest.mark.parametrize("difficulty", ["_No response_", "dunno"])
def test_trigger_raises_without_valid_difficulty(difficulty: str) -> None:
    got = decide(form("reset the password", difficulty=difficulty), ("factory:low",))
    assert (got.tier, got.raised) == ("hard", True)


def test_target_repository_is_not_scanned() -> None:
    assert decide(form(target="owner/production")).tier == "low"


def test_issue_title_is_scanned() -> None:
    assert decide(form(), title="[task] new billing page").tier == "hard"


def test_trigger_on_a_later_line_and_crlf() -> None:
    body = form("one\ntwo\nthen drop table users").replace("\n", "\r\n")
    assert decide(body).tier == "hard"


def test_no_response_is_empty() -> None:
    assert rt.sections(form("_No response_"), HEADINGS)["context"] == ""


def test_user_typed_heading_stays_in_context() -> None:
    body = form("intro\n\n### Notes\n\ntouches the vault")
    assert "vault" in rt.sections(body, HEADINGS)["context"]
    assert decide(body).tier == "hard"


def test_duplicated_form_label_scans_whole_body() -> None:
    body = form("x\n\n### Difficulty\n\nLow", target="owner/production")
    assert decide(body).matches == {"infra": ["production"]}


def test_reordered_form_scans_whole_body_and_raises() -> None:
    # Context moved below Difficulty by an edit: its text must not hide inside
    # the Difficulty value, and an existing factory:low must not survive.
    body = (
        "### Title\n\nA task\n\n### Difficulty\n\nLow\n\n"
        "### Context\n\nrotate the OIDC client secret\n\n### Change mode\n\ncreate"
    )
    decision = decide(body, labels=("pfactory", "factory:low"))
    assert decision.tier == "hard"
    assert decision.raised


@pytest.mark.parametrize(
    "text",
    ["refunds", "Migrations", "API-Key", "oAuTh", "private\nkey", "two api keys"],
)
def test_matching_variants(text: str) -> None:
    assert decide(form(text)).tier == "hard"


@pytest.mark.parametrize("text", ["authority", "author", "sessions", "tokens", "reproduce"])
def test_lookalikes_do_not_match(text: str) -> None:
    assert decide(form(text)).tier == "low"


def run(tmp_path: Path, issue: object) -> tuple[int, list[str]]:
    src, out = tmp_path / "issue.json", tmp_path / "out"
    src.write_text(json.dumps(issue), encoding="utf-8")
    code = rt.main(["--issue", str(src), "--output", str(out)])
    return code, out.read_text(encoding="utf-8").splitlines() if out.exists() else []


def test_output_has_four_single_line_keys(tmp_path: Path) -> None:
    issue = {"title": "t", "body": form("private\nkey and a password"), "labels": []}
    assert run(tmp_path, issue) == (
        0,
        [
            "tier=hard",
            "raised=true",
            "reason=risk trigger",
            "matches=auth: password; secrets: private key",
        ],
    )


def test_null_body_is_a_decision(tmp_path: Path) -> None:
    code, lines = run(tmp_path, {"title": "t", "body": None, "labels": []})
    assert (code, lines[0]) == (0, "tier=")


def test_unreadable_input_exits_2(tmp_path: Path) -> None:
    assert rt.main(["--issue", str(tmp_path / "missing.json")]) == 2
    assert run(tmp_path, ["not", "an", "object"])[0] == 2
    empty = tmp_path / "empty.toml"
    empty.write_text("[auth]\nterms = []\n", encoding="utf-8")
    (tmp_path / "ok.json").write_text("{}", encoding="utf-8")
    assert rt.main(["--issue", str(tmp_path / "ok.json"), "--triggers", str(empty)]) == 2
