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
    assert problems(site) == ["README.md: b.webp does not exist", "a.webp: not used on any page"]


@pytest.mark.parametrize("bad", [' alt=""', ""])
def test_no_alt_text(site: Path, bad: str) -> None:
    (site / "README.md").write_text(IMG.replace(' alt="A board"', bad))
    assert problems(site) == ["README.md: no alt text or label for a.webp"]


def test_too_large(site: Path) -> None:
    (site / "docs/assets/showcase/a.webp").write_bytes(b"x" * 300 * 1024)
    assert problems(site) == ["a.webp: 300 KB, at most 250"]


def test_no_source(site: Path) -> None:
    (site / "docs/assets/showcase/sources.json").write_text('{"gone.webp": {}}')
    assert len(problems(site)) == 2


def test_this_repository() -> None:
    assert problems(Path(__file__).resolve().parents[1]) == []
