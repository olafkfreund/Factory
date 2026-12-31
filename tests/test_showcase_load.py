"""The capture copy holds no internal address and refuses a credential (#4096)."""

import importlib.util
from pathlib import Path

import pytest

_PATH = Path(__file__).parents[1] / "scripts/showcase/load.py"
_SPEC = importlib.util.spec_from_file_location("showcase_load", _PATH)
assert _SPEC and _SPEC.loader
load = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(load)


def test_neutral_rewrites_paths_and_addresses(tmp_path: Path) -> None:
    file = tmp_path / "a.json"
    file.write_text(
        "/home/alice/.x 10.1.2.3 http://portal.factory.svc.cluster.local "
        "plan.freundcloud.org.uk kept"
    )
    load.neutral(tmp_path)
    assert (
        file.read_text() == "/home/demo/.x 192.0.2.10 http://service.example plan.example.com kept"
    )


def test_neutral_leaves_binary_files_alone(tmp_path: Path) -> None:
    data = b"\x89PNG\0/home/nonroot"
    (tmp_path / "a.png").write_bytes(data)
    load.neutral(tmp_path)
    assert (tmp_path / "a.png").read_bytes() == data


@pytest.mark.parametrize(
    "secret", ["acw_" + "0a1b2c3d", "ghp_" + "a" * 24, "sk-ant-" + "x", "PRIVATE" + " KEY"]
)
def test_neutral_refuses_a_credential(tmp_path: Path, secret: str) -> None:
    (tmp_path / "a.log").write_text(f"token {secret} end")
    with pytest.raises(SystemExit, match="credential"):
        load.neutral(tmp_path)


def test_check_refuses_a_link(tmp_path: Path) -> None:
    (tmp_path / "a").symlink_to("/")
    with pytest.raises(SystemExit, match="link"):
        load.check(tmp_path)
