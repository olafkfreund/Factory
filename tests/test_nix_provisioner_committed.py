"""An environment that is committed to the app's repository (#4091).

It holds the tools only, for four systems, in versions the pinned nixpkgs has.
Hub CI has no Nix, so the evaluation skips there: a skip proves nothing.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import nix_provisioner as np
import pytest
from _provisioner_helpers import flake_for, has_attr

COMMITTED = {"method": "nix", "committed": True}
BROWSER = ["npx playwright test"]
SHELLS: dict[str, dict[str, Any]] = {
    "python": {"language": "python", "toolchain": {"python": "3.12"}},
    "python-browser": {"toolchain": {"python": "3.11.15"}, "verify_commands": BROWSER},
    "node-browser": {
        "language": "typescript",
        "toolchain": {"node": "24"},
        "verify_commands": BROWSER,
    },
    "go": {"language": "go", "toolchain": {"go": "1.25"}, "system_packages": ["gotestsum"]},
    "rust": {"language": "rust", "system_packages": ["pkg-config", "openssl"]},
    "all": {
        "language": "python",
        "toolchain": {"python": "3.14", "node": "22", "go": "1.26", "rust": "1.95"},
    },
}
needs_nix = pytest.mark.skipif(
    shutil.which("nix") is None, reason="nix not on PATH: the shells were NOT evaluated"
)


def _committed(**env: Any) -> str:
    return flake_for(provisioning=COMMITTED, **env)


def _nix_eval(*args: str) -> Any:
    done = subprocess.run(  # noqa: S603 - fixed argv
        [
            *("nix", "--extra-experimental-features", "nix-command flakes"),
            *("eval", "--json", "--no-update-lock-file", *args),
        ],
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


def test_without_the_switch_the_text_is_the_same_as_before() -> None:
    manifests: list[dict[str, Any]] = [
        *SHELLS.values(),
        {},
        {"language": "java"},
        {"toolchain": {"python": "3.10"}},
    ]
    texts = "".join(flake_for(**dict(m)) for m in manifests)
    # Made with the generator from before #4091.
    assert (
        hashlib.sha256(texts.encode()).hexdigest()
        == "4b196dd0226c59be1694e0e4e9050647d67d53bdc446fb1f28d5ca29b4ee153a"
    )
    assert np.manifest_digest({"language": "go"}) == "b3ca1f6c81dc2d0f"
    assert np.manifest_digest({"language": "go", "provisioning": COMMITTED}) != "b3ca1f6c81dc2d0f"


def test_no_app_package_is_in_the_shell() -> None:
    flake = _committed(verify_commands=["pytest -q", "python -m uvicorn app:app"])
    assert "withPackages" not in flake
    assert has_attr(flake, "python313") and has_attr(flake, "uv")


def test_the_shell_has_one_version_of_a_tool() -> None:
    flake = _committed(**SHELLS["node-browser"], system_packages=["npm", "nodejs", "python"])
    assert has_attr(flake, "nodejs_24") and has_attr(flake, "python313")
    assert not has_attr(flake, "nodejs_22") and not has_attr(flake, "nodejs")
    flake = _committed(language="go", toolchain={"python": "3.12"}, system_packages=["python"])
    assert has_attr(flake, "python312") and not has_attr(flake, "python313")


def test_no_tool_downloads_another_version_of_itself() -> None:
    flake = _committed(**SHELLS["all"])
    assert 'UV_PYTHON = "${pkgs.python314}/bin/python3"' in flake
    assert 'UV_PYTHON_DOWNLOADS = "never"' in flake and 'GOTOOLCHAIN = "local"' in flake


@pytest.mark.parametrize(
    "env,message",
    [
        ({"toolchain": {"python": "3.10"}}, "3.13.13, 3.14.4, 3.12.13, 3.11.15"),
        ({"toolchain": {"python": "3.12.1"}}, "3.12.13"),
        ({"toolchain": {"python": "3"}}, "3.13.13"),
        ({"language": "node", "toolchain": {"node": "20"}}, "22.22.3, 24.15.0"),
        ({"language": "go", "toolchain": {"go": "1.24"}}, "1.26.3, 1.25.11"),
        ({"language": "rust", "toolchain": {"rust": "1.90"}}, "1.95.0"),
        ({"language": "rust", "toolchain": {"rust": "1.95", "cargo": "1.90"}}, "two versions"),
        ({"toolchain": {"poetry": "2"}}, "toolchain.poetry"),
        ({"language": "java"}, "Possible languages: python, node, go, rust"),
        ({"language": "swift"}, "cannot be locked"),
        ({"system_packages": ["jq ]; x = ["]}, "not a nixpkgs name"),
    ],
)
def test_what_cannot_be_locked_is_refused(env: dict[str, Any], message: str) -> None:
    with pytest.raises(np.ProvisionError, match="(?s)" + message.replace(".", r"\.")):
        _committed(**env)


def test_only_with_nix() -> None:
    with pytest.raises(np.ProvisionError, match="method nix"):
        flake_for(provisioning={"method": "image", "committed": True})


@needs_nix
def test_the_versions_are_those_of_nixpkgs() -> None:
    table = {a: v for tool in np._COMMITTED_TOOLS.values() for a, v in tool.items()}
    names = " ".join(f'"{a}"' for a in table)
    apply = f"p: p.lib.genAttrs [ {names} ] (n: p.${{n}}.version)"
    found = _nix_eval(f"{np.DEFAULT_NIXPKGS}#legacyPackages.x86_64-linux", "--apply", apply)
    assert found == table


@needs_nix
@pytest.mark.parametrize("name", SHELLS)
def test_every_shell_evaluates_for_every_system(tmp_path: Path, name: str) -> None:
    lock = np.generate_lock()
    assert lock
    (tmp_path / "flake.nix").write_text(_committed(**SHELLS[name]))
    (tmp_path / "flake.lock").write_text(lock)
    # The derivation, not its name: the name is there for a shell that cannot build.
    apply = "builtins.mapAttrs (_: s: s.default.drvPath)"
    shells = _nix_eval(f"path:{tmp_path}#devShells", "--apply", apply)
    assert set(shells) == set(np.COMMITTED_SYSTEMS)
    assert all(path.endswith(".drv") for path in shells.values())
    assert (tmp_path / "flake.lock").read_text() == lock


@needs_nix
def test_a_package_with_compiled_code_runs(tmp_path: Path) -> None:
    lock = np.generate_lock()
    assert lock
    (tmp_path / "flake.nix").write_text(_committed(**SHELLS["python"]))
    (tmp_path / "flake.lock").write_text(lock)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "t"\nversion = "0"\nrequires-python = ">=3.12"\n'
        'dependencies = ["numpy>=2,<3"]\n'
    )
    script = (
        f"cd {tmp_path} && uv lock -q && uv sync -q --locked && "
        ".venv/bin/python -c 'import sys, numpy; print(sys.version.split()[0])'"
    )
    done = subprocess.run(  # noqa: S603 - fixed argv
        [
            *("nix", "--extra-experimental-features", "nix-command flakes", "develop"),
            *("--ignore-environment", "--keep", "HOME", "--no-update-lock-file"),
            *(f"path:{tmp_path}", "-c", "bash", "-c", script),
        ],
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.strip() == np._COMMITTED_TOOLS["python"]["python312"]
