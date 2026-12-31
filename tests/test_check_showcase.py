"""Tests for scripts/check_showcase.py."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_showcase import FIELDS, problems

IMG = '<img src="{{ \'/assets/showcase/a.webp\' | relative_url }}" alt="A board">\n'


@pytest.fixture
def site(tmp_path: Path) -> Path:
    folder = tmp_path / "docs/assets/showcase"
    folder.mkdir(parents=True)
    (folder / "a.webp").write_bytes(b"x")
    (folder / "sources.json").write_text(json.dumps({"a.webp": dict.fromkeys(FIELDS, "x")}))
    (tmp_path / "README.md").write_text(IMG)
    return tmp_path


def test_clean(site: Path) -> None:
    assert problems(site) == []


def test_missing_and_unused(site: Path) -> None:
    (site / "README.md").write_text(IMG.replace("a.webp", "b.webp"))
    assert problems(site) == ["README.md: b.webp does not exist", "a.webp: not shown on any page"]


@pytest.mark.parametrize("hidden", [f"<!-- {IMG} -->", f"```\n{IMG}```\n"])
def test_comment_and_code_do_not_show(site: Path, hidden: str) -> None:
    (site / "README.md").write_text(hidden)
    assert problems(site) == ["a.webp: not shown on any page"]


def test_layout_shows(site: Path) -> None:
    (site / "README.md").write_text("")
    (site / "docs/_layouts").mkdir()
    (site / "docs/_layouts/default.html").write_text(IMG)
    assert problems(site) == []


@pytest.mark.parametrize(
    "silent",
    [
        IMG.replace(' alt="A board"', ' alt=""'),
        IMG.replace(' alt="A board"', "") + " text",
        "![](docs/assets/showcase/a.webp)",
        '<video controls><source src="/assets/showcase/a.webp"></video>',
    ],
)
def test_no_text(site: Path, silent: str) -> None:
    (site / "README.md").write_text(silent)
    assert problems(site) == ["README.md: no alt text or label for a.webp"]


def test_too_large(site: Path) -> None:
    (site / "docs/assets/showcase/a.webp").write_bytes(b"x" * (250 * 1024 + 1))
    assert problems(site) == ["a.webp: 256001 bytes, at most 250 KB"]


def test_no_source(site: Path) -> None:
    (site / "docs/assets/showcase/sources.json").write_text('{"gone.webp": {}}')
    assert len(problems(site)) == 2


def test_this_repository() -> None:
    assert problems(Path(__file__).resolve().parents[1]) == []
