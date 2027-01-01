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
def test_no_note_when_nothing_stands_in(env: dict[str, object]) -> None:
    assert nix_provisioner.python_version_note(env) is None


@pytest.mark.parametrize("version", ["3.9", "3.10", "3.10.2", "3.15", "3", "3.12.*"])
def test_other_versions_are_refused_with_the_ones_that_work(version: str) -> None:
    with pytest.raises(ProvisionError) as exc:
        _python(version)

    for works in ("3.11", "3.12", "3.13", "3.14"):
        assert works in str(exc.value)


OTHER_PIN = "github:NixOS/nixpkgs/" + "0" * 40
COMMITTED_NIX = {"method": "nix", "generated": True, "committed": True}


@pytest.mark.parametrize("version", ["", None, False, 3.12])
def test_a_present_but_malformed_version_is_refused_not_defaulted(version: object) -> None:
    with pytest.raises(ProvisionError) as exc:
        _flake(language="python", toolchain={"python": version})

    assert "3.11, 3.12, 3.13, 3.14" in str(exc.value)


@pytest.mark.parametrize("asked", ["3.12.4", "3.12.13"])
def test_another_nixpkgs_revision_gets_no_patch_claim(
    asked: str, caplog: pytest.LogCaptureFixture
) -> None:
    env = {"toolchain": {"python": asked}, "provisioning": {"method": "nix"}}
    with caplog.at_level(logging.WARNING):
        nix_provisioner.generate_flake(env, nixpkgs=OTHER_PIN)
    note = nix_provisioner.python_version_note(env, nixpkgs=OTHER_PIN)

    assert note and asked in note and note in caplog.text
    assert "3.12.13, which" not in note and "has 3.12.13" not in caplog.text


@pytest.mark.parametrize(
    "env",
    [
        {"toolchain": {"python": "3.12.4"}, "provisioning": COMMITTED_NIX},
        {"toolchain": {"python": False}},
        {"toolchain": {"python": ""}},
        {"language": "cobol", "toolchain": {"python": "3.12.4"}},
    ],
)
def test_the_note_refuses_what_the_flake_refuses(env: dict[str, object]) -> None:
    with pytest.raises(ProvisionError):
        nix_provisioner.generate_flake(dict(env))
    with pytest.raises(ProvisionError):
        nix_provisioner.python_version_note(env)


@pytest.mark.parametrize("committed", [False, True])
@pytest.mark.parametrize(
    ("asked", "attr"),
    [
        (">=3.10", "python313"),
        (">=3.11", "python313"),
        (">=3.10,<3.13", "python312"),
        (" >= 3.11 , < 3.12 ", "python311"),
        (">=3.14", "python314"),
        (">3.13.13", "python314"),
        ("<=3.12.13", "python312"),
        ("<=3.12", "python311"),  # 3.12.13 is above 3.12
        ("==3.11.*", "python311"),
        ("~=3.12", "python313"),
        ("!=3.9", "python313"),
        (">=3.11,!=3.13.*", "python314"),
        (">=3.11,!=3.13.13", "python314"),
        ("^3.11", "python313"),
        ("^3.11,<3.13", "python312"),
        ("==3.12", "python312"),
        (" == 3.11 ", "python311"),
        ("==3.14.4", "python314"),
        ("==3.12,>=3.11", "python312"),
        (">=3.11,", "python313"),
        ("~=3.12.0", "python312"),
        ("^3.11.4", "python313"),
        ("~3.11", "python311"),
        ("~3.12.3,", "python312"),
    ],
)
def test_a_range_picks_the_first_python_that_meets_it(
    asked: str, attr: str, committed: bool
) -> None:
    env: dict[str, object] = {"language": "python", "toolchain": {"python": asked}}
    if committed:
        env["provisioning"] = COMMITTED_NIX
    flake = nix_provisioner.generate_flake(env)

    assert _has_attr(flake, attr)
    assert asked not in flake
    assert nix_provisioner.python_version_note(env) is None


@pytest.mark.parametrize("committed", [False, True])
@pytest.mark.parametrize(
    "asked",
    [
        "<3.11",
        ">=3.15",
        ",",
        ">=3.11,,<3.13",
        ">=" + "9" * 5000,
        ">=3.*",
        "===3.12.13",
        "==3",
        "==3.9",
        "==3.12,>=3.13",
        "~=3",
        "!=3.11.*,<3.12",
        "^2.7",
        "^3.15",
        ">=3.10 || <3",
        "latest",
        '>=3.11"; ${builtins.exec ["sh"]}',
        ">=3.11\n  evil = 1;",
    ],
)
def test_a_range_nothing_meets_and_other_text_are_refused(asked: str, committed: bool) -> None:
    env: dict[str, object] = {"language": "python", "toolchain": {"python": asked}}
    if committed:
        env["provisioning"] = COMMITTED_NIX

    with pytest.raises(ProvisionError) as exc:
        nix_provisioner.generate_flake(env)

    assert "3.11" in str(exc.value)


def test_an_exact_pin_behaves_as_the_plain_version() -> None:
    env = {"toolchain": {"python": "==3.12.4"}}

    assert _has_attr(nix_provisioner.generate_flake(env), "python312")
    assert nix_provisioner.python_version_note(env) == NOTE
