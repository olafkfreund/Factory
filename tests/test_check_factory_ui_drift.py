#!/usr/bin/env python3
"""Self-test for the factory-ui drift gate.

Behaviour-locking tests for the canonical factory-ui drift gate (portal UX
program, P3). The gate's own ``--self-test`` covers the core logic; these pytest
cases additionally lock its public surface and verify it against the real
checked-in canonical components under ``shared/factory-ui/``.
"""

from __future__ import annotations

import re
from pathlib import Path

# scripts/ is put on sys.path by tests/conftest.py.
import check_factory_ui_drift as gate
import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_canonical(root: Path) -> Path:
    canonical = root / "canonical"
    canonical.mkdir(parents=True)
    for module in gate.CANONICAL_MODULES:
        (canonical / module).write_text(f"// {module}\nexport const x = 1;\n")
    return canonical


def _make_service(canonical: Path, root: Path, service: str = "aifactory") -> Path:
    for module, rel in gate.SERVICE_LAYOUTS[service].items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((canonical / module).read_bytes())
    return root


def test_builtin_self_test_passes() -> None:
    assert gate.main(["--self-test"]) == 0


def test_byte_identical_copies_pass(tmp_path: Path) -> None:
    canonical = _make_canonical(tmp_path)
    service = _make_service(canonical, tmp_path / "svc")
    assert gate.check_service("aifactory", service, canonical) == []


@pytest.mark.parametrize("module", ["CommandPalette.tsx", "tokens.css", "tailwind-theme.css"])
def test_one_byte_drift_is_detected(tmp_path: Path, module: str) -> None:
    canonical = _make_canonical(tmp_path)
    service = _make_service(canonical, tmp_path / "svc")
    drifted = service / gate.SERVICE_LAYOUTS["aifactory"][module]
    drifted.write_text(drifted.read_text() + " ")
    problems = gate.check_service("aifactory", service, canonical)
    assert len(problems) == 1
    assert "drifted" in problems[0]


def test_missing_vendored_copy_is_reported(tmp_path: Path) -> None:
    canonical = _make_canonical(tmp_path)
    service = tmp_path / "empty"
    problems = gate.check_service("tfactory", service, canonical)
    assert any("missing" in p for p in problems)


def test_unknown_service_is_rejected(tmp_path: Path) -> None:
    canonical = _make_canonical(tmp_path)
    problems = gate.check_service("nope", tmp_path, canonical)
    assert problems and "unknown service" in problems[0]


def test_all_five_portals_are_listed() -> None:
    assert set(gate.SERVICE_LAYOUTS) == {
        "pfactory",
        "aifactory",
        "tfactory",
        "cfactory",
        "rfactory",
    }


@pytest.mark.parametrize("service", ["pfactory", "aifactory", "tfactory"])
def test_react_portal_styles_live_alongside_components(service: str) -> None:
    layout = gate.SERVICE_LAYOUTS[service]
    assert layout["tokens.css"] == "apps/frontend-web/src/styles/tokens.css"
    assert layout["tailwind-theme.css"] == "apps/frontend-web/src/styles/tailwind-theme.css"
    assert layout["PortalSwitcher.tsx"] == "apps/frontend-web/src/components/PortalSwitcher.tsx"


@pytest.mark.parametrize(
    ("service", "extras"),
    [
        ("pfactory", set()),
        ("aifactory", set()),
        ("tfactory", set()),
        ("cfactory", {"tailwind-theme.css"}),
        ("rfactory", set(gate.CANONICAL_MODULES) - {"tokens.css", "shell.css"}),
    ],
)
def test_required_subset_at_adoption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, service: str, extras: set[str]
) -> None:
    canonical = _make_canonical(tmp_path)
    layout = gate.SERVICE_LAYOUTS[service]
    assert layout.keys() == set(gate.CANONICAL_MODULES) - extras
    styles = "web/public" if service == "rfactory" else "apps/frontend-web/src/styles"
    assert layout["shell.css"] == f"{styles}/shell.css"
    assert layout["tokens.css"] == f"{styles}/tokens.css"
    for module in gate.NOT_YET_PINNED:
        if module.endswith(".tsx") and module in layout:
            assert layout[module] == f"apps/frontend-web/src/components/factory-ui/{module}"

    root = tmp_path / "portal"
    assert gate.check_service(service, root, canonical) == [
        f"{service}: vendored copy missing: {rel}" for rel in layout.values()
    ]
    _make_service(canonical, root, service)
    assert gate.check_service(service, root, canonical) == []
    monkeypatch.delitem(layout, "shell.css")
    assert "layout maps it nowhere" in gate.check_service(service, root, canonical)[0]


@pytest.mark.parametrize("service", list(gate.SERVICE_LAYOUTS))
def test_pre_shell_pin_keeps_passing(tmp_path: Path, service: str) -> None:
    canonical = _make_canonical(tmp_path)
    portal = _make_service(canonical, tmp_path / "svc", service)
    layout = gate.SERVICE_LAYOUTS[service]
    for module in gate.NOT_YET_PINNED:
        (canonical / module).unlink()
        if module in layout:
            (portal / layout[module]).unlink()
    assert gate.check_service(service, portal, canonical) == []


def test_canonical_files_exist_in_repo() -> None:
    canonical = _REPO_ROOT / "shared" / "factory-ui"
    for module in gate.CANONICAL_MODULES:
        assert (canonical / module).is_file(), module


def test_retired_module_in_pinned_canonical_is_tolerated(tmp_path: Path) -> None:
    """A portal pinned before the retirement still has the file in its canonical (#3869)."""
    canonical = _make_canonical(tmp_path)
    service = _make_service(canonical, tmp_path / "svc")
    (canonical / "ProjectBreadcrumb.tsx").write_text("// retired\n")
    assert gate.check_service("aifactory", service, canonical) == []


def test_hub_tree_no_longer_ships_retired_modules() -> None:
    canonical = _REPO_ROOT / "shared" / "factory-ui"
    assert [m for m in gate.RETIRED_MODULES if (canonical / m).exists()] == []


def test_the_contract_lists_every_canonical_component() -> None:
    """A .tsx in shared/factory-ui/ that CANONICAL_MODULES omits is unchecked.

    The inverse of test_canonical_files_exist_in_repo above: that one proves
    every LISTED file exists, which says nothing about a file that exists but is
    not listed. Factory#397 is exactly that failure in the sibling gate.
    """
    canonical = _REPO_ROOT / "shared" / "factory-ui"
    assert gate._missing_from_contract(canonical) == []


@pytest.mark.parametrize("name", ["BrandNew.tsx", "extra.css"])
def test_completeness_guard_is_wired_into_check_service(tmp_path: Path, name: str) -> None:
    """The guard must be CALLED by check_service(), not merely defined.

    Factory#397 shipped its guard as dead code - defined, tested directly, never
    invoked - so the gate stayed green on a canonical it had not looked at. A
    test that calls the helper itself cannot catch that; this one goes through
    check_service().
    """
    canonical = _make_canonical(tmp_path)
    service = _make_service(canonical, tmp_path / "svc")
    assert gate.check_service("pfactory", service, canonical) == []

    (canonical / name).write_text("/* unlisted */\n")
    problems = gate.check_service("pfactory", service, canonical)
    assert any(name in p for p in problems), (
        "check_service() ignored a canonical file that CANONICAL_MODULES "
        "does not list - the completeness guard is not wired in."
    )


@pytest.mark.parametrize("new", ["tokens.css", "tailwind-theme.css"])
def test_module_absent_from_pinned_canonical_is_tolerated_only_when_listed(
    tmp_path: Path, new: str
) -> None:
    """A portal pinned before a new file existed keeps passing; once the
    pinned canonical has it, the vendored copy is required (and byte-checked)."""
    canonical = _make_canonical(tmp_path)
    service = _make_service(canonical, tmp_path / "svc")
    layout = gate.SERVICE_LAYOUTS["aifactory"]
    assert new in gate.NOT_YET_PINNED
    # old pin: canonical lacks it, the portal has not vendored it -> pass
    (canonical / new).unlink()
    (service / layout[new]).unlink()
    assert gate.check_service("aifactory", service, canonical) == []
    # an unlisted module missing from canonical is still a hard failure
    (canonical / "PortalSwitcher.tsx").unlink()
    assert any(
        "canonical missing" in p for p in gate.check_service("aifactory", service, canonical)
    )
    # new pin: canonical has it -> vendored copy is now required
    (canonical / "PortalSwitcher.tsx").write_text("// PortalSwitcher.tsx\nexport const x = 1;\n")
    (service / layout["PortalSwitcher.tsx"]).write_bytes(
        (canonical / "PortalSwitcher.tsx").read_bytes()
    )
    (canonical / new).write_text("// new\n")
    assert any(
        "vendored copy missing" in p for p in gate.check_service("aifactory", service, canonical)
    )


def test_cfactory_partial_pin_requires_existing_controls(tmp_path: Path) -> None:
    canonical = _make_canonical(tmp_path)
    portal = _make_service(canonical, tmp_path / "svc", "cfactory")
    for module in ("shell.css", *gate._SHELL_COMPONENTS):
        (canonical / module).unlink()
        (portal / gate.SERVICE_LAYOUTS["cfactory"][module]).unlink()
    (portal / gate.SERVICE_LAYOUTS["cfactory"]["PortalSwitcher.tsx"]).unlink()
    assert any(
        "PortalSwitcher.tsx" in problem
        for problem in gate.check_service("cfactory", portal, canonical)
    )


def _media_blocks(css: str, query: str) -> list[str]:
    blocks = []
    for match in re.finditer(re.escape(f"@media {query}") + r"\s*\{", css):
        depth, end = 1, match.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(css[end], 0)
            end += 1
        blocks.append(css[match.end() : end - 1])
    return blocks


def _declarations(css: str, selector: str) -> dict[str, str]:
    """Merge every rule for ``selector`` in source order; the last value wins."""
    found: dict[str, str] = {}
    for body in re.findall(rf"(?m)^\s*{re.escape(selector)}\s*\{{([^}}]*)\}}", css):
        for declaration in body.split(";"):
            name, colon, value = declaration.partition(":")
            if colon:
                found[name.strip()] = value.strip()
    return found


def test_pipeline_strip_wraps_at_every_width() -> None:
    """An unwrapped strip scrolled the page sideways (Factory#3876, Factory#4059)."""
    raw = (_REPO_ROOT / "shared/factory-ui/shell.css").read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", "", raw, flags=re.DOTALL)
    queries = set(re.findall(r"@media ([^{]+?)\s*\{", css))
    media = [block for query in queries for block in _media_blocks(css, query)]
    top = css
    for block in media:
        top = top.replace(block, "")
    strip = _declarations(top, ".f-strip")
    assert strip.get("flex-wrap") == "wrap"
    assert strip.get("min-height") == "64px"
    assert strip.get("padding") == "var(--f-space-2) var(--f-space-4)"
    assert strip.get("overflow") == "visible"
    # A capped height, a shorthand or a scroll would undo the wrap this test reads.
    capped = {"height", "max-height", "flex-flow", "overflow-x"}
    assert not capped & strip.keys()
    # No breakpoint may change where the strip wraps or how tall it may be.
    banned = capped | {"flex-wrap", "min-height", "padding", "padding-block", "overflow"}
    sized = {"flex", "flex-basis", "flex-grow", "flex-shrink", "min-width", "max-width"}
    for block in media:
        assert not banned & _declarations(block, ".f-strip").keys()
        assert not sized & _declarations(block, ".f-strip__connector").keys()
    # Basis 0 keeps a strip that fits on one row, as before the wrap.
    connector = _declarations(top, ".f-strip__connector")
    assert connector.get("flex") == "1 1 0"
    assert connector.get("min-width") == "16px"
    assert connector.get("max-width") == "64px"
    narrow = "\n".join(_media_blocks(css, "(max-width: 639px)"))
    assert _declarations(narrow, ".f-strip__connector").get("display") == "none"


def test_pipeline_strip_stage_fits_a_phone() -> None:
    """One stage with its failure pill was wider than a 320px screen (Factory#4060)."""
    raw = (_REPO_ROOT / "shared/factory-ui/shell.css").read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", "", raw, flags=re.DOTALL)
    narrow = "\n".join(_media_blocks(css, "(max-width: 639px)"))
    item = _declarations(narrow, ".f-strip__item")
    assert item.get("flex") == "0 1 auto"
    assert item.get("flex-wrap") == "wrap"
    assert item.get("row-gap") == "var(--f-space-1)"
    assert not {"flex-flow", "flex-shrink", "gap"} & item.keys()
    # Same specificity as the base `flex: none`, so source order decides.
    assert _declarations(css, ".f-strip__item").get("flex") == "0 1 auto"
    names = _declarations(narrow, ".f-strip__label, .f-strip__service")
    assert names.get("overflow-wrap") == "anywhere"
    # The phone rules exist once, inside the block: nothing changes from 640px up.
    for rule in ("flex-wrap: wrap; row-gap: var(--f-space-1)", "overflow-wrap: anywhere"):
        assert css.count(rule) == narrow.count(rule) == 1


def test_collapsed_card_gives_its_title_the_room() -> None:
    """A narrow collapsed card showed one letter of its title (Factory#3873)."""
    raw = (_REPO_ROOT / "shared/factory-ui/shell.css").read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", "", raw, flags=re.DOTALL)
    assert _declarations(css, ".f-card--collapsed").get("container") == "f-card / inline-size"
    # The age goes first, then the status badge; the title and chevron stay.
    age = "\n".join(_media_blocks_for(css, "@container f-card (max-width: 360px)"))
    assert _declarations(age, ".f-card--collapsed .f-card__age").get("display") == "none"
    badge = "\n".join(_media_blocks_for(css, "@container f-card (max-width: 280px)"))
    # Hidden from sight only: a screen reader still hears the status.
    hidden = _declarations(badge, ".f-card--collapsed .f-card__badge")
    assert hidden.get("position") == "absolute"
    assert hidden.get("clip-path") == "inset(50%)"
    assert "display" not in hidden


def _media_blocks_for(css: str, at_rule: str) -> list[str]:
    return re.findall(rf"{re.escape(at_rule)}\s*\{{((?:[^{{}}]*\{{[^{{}}]*\}})*)\s*\}}", css)


def test_a_long_project_name_cannot_widen_the_top_bar() -> None:
    """A long name pushed the page sideways, and the bar overlapped itself (Factory#3873)."""
    raw = (_REPO_ROOT / "shared/factory-ui/shell.css").read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", "", raw, flags=re.DOTALL)
    trigger = _declarations(css, ".f-project-switcher__trigger")
    assert trigger.get("min-width") == "0"
    switcher = _declarations(css, ".f-topbar__crumbs .f-project-switcher")
    # Basis 0: the view name takes its width first, the project name the rest.
    assert switcher.get("flex") == "1 1 0"
    # Cut for the eye only: the text stays whole for a screen reader.
    assert _declarations(css, ".f-project-switcher__name").get("text-overflow") == "ellipsis"
    # The controls keep their width; the bar takes two rows before they collide.
    assert _declarations(css, ".f-topbar__right").get("flex-shrink") == "0"
    two_rows = re.search(r"@media \(max-width: (\d+)px\) \{\s*\.f-topbar \{\s*display: grid;", css)
    # 1280px, a common laptop, is one row.
    assert two_rows is not None and int(two_rows[1]) == 1139
    # One row is bought with words only: the version and every control stay.
    one_row = "\n".join(
        block
        for width in (1359, 1299, 1219)
        for block in _media_blocks_for(css, f"@media (max-width: {width}px)")
    )
    assert ".f-topbar__version" not in one_row
    assert _declarations(one_row, ".f-topbar__search").get("font-size") == "0"
    # Two rows right-align the switcher: its open menu must not hang off the screen.
    two_row_block = "\n".join(_media_blocks_for(css, "@media (max-width: 1139px)"))
    assert _declarations(two_row_block, ".f-project-switcher__popover").get("right") == "0"
