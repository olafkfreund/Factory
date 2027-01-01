"""A generated environment runs the Python it was asked for, or says why not (#4106)."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

import nix_provisioner
from _provisioner_helpers import flake_for as _flake, has_attr as _has_attr
from nix_provisioner import ProvisionError

PYTEST = ["pytest -q"]
NOTE = "Python 3.12.4 was asked for; the pinned nixpkgs has 3.12.13, which is used."


def _python(version: str, **extra: object) -> str:
    return _flake(language="python", toolchain={"python": version}, **extra)


def test_311_comes_from_the_pin_with_its_packages() -> None:
    f = _python("3.11", verify_commands=PYTEST)

    assert _has_attr(f, "python311") and _has_attr(f, "uv")
    assert "uv venv --python ${pkgs.python311}/bin/python" in f
    assert "uv pip install" in f and "pytest" in f


def test_311_never_downloads_and_stops_when_the_install_fails() -> None:
    f = _python("3.11", verify_commands=PYTEST)

    assert "export UV_PYTHON_DOWNLOADS=never" in f
    uv_lines = [line for line in f.splitlines() if line.strip().startswith("uv ")]
    assert len(uv_lines) == 2 and all(line.endswith("|| exit 1") for line in uv_lines)


@pytest.mark.parametrize(("asked", "attr"), [("3.12.4", "python312"), ("3.11.2", "python311")])
def test_a_patch_pin_runs_the_pinned_patch_and_says_so(
    asked: str, attr: str, caplog: pytest.LogCaptureFixture
) -> None:
    env = {"language": "python", "toolchain": {"python": asked}}
    with caplog.at_level(logging.WARNING):
        f = _python(asked)

    assert _has_attr(f, attr)
    note = nix_provisioner.python_version_note(env)
    assert note and asked in note and note in caplog.text


def test_the_note_names_both_versions() -> None:
    assert nix_provisioner.python_version_note({"toolchain": {"python": "3.12.4"}}) == NOTE


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"toolchain": {"python": "3.12"}},
        {"toolchain": {"python": "3.12.13"}},
        {"language": "rust", "toolchain": {"python": "3.12.4"}},
    ],
)
def test_no_note_when_nothing_stands_in(env: dict) -> None:
    assert nix_provisioner.python_version_note(env) is None


@pytest.mark.parametrize("version", ["3.9", "3.10", "3.10.2", "3.15", "3", ">=3.11", "3.12.*"])
def test_other_versions_are_refused_with_the_ones_that_work(version: str) -> None:
    with pytest.raises(ProvisionError) as exc:
        _python(version)

    for works in ("3.11", "3.12", "3.13", "3.14"):
        assert works in str(exc.value)
