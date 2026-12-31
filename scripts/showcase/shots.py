"""shots.py <out dir> [name ...]: take the showcase pictures from the copy that up.sh runs.

Every picture is one line in SHOTS: where to go, what to click, and what must be on the page.
A picture whose text is missing fails, so an empty or broken page never becomes a picture.
"""

import contextlib
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

CHROMIUM = "/run/current-system/sw/bin/chromium"
SIZE = {"width": 1440, "height": 900}
PLAN, CODE, TEST, BOARD = (f"http://127.0.0.1:{port}/" for port in (4114, 4101, 4103, 4110))
TASK = "p/pulseboard/tasks/001-pulseboard-an-uptime-monitor"
SETUP = re.compile("Git Repository Required|Setup Wizard|^Initialize [A-Z]Factory$")
RUN = ("button:Failed", "text:001-pulseboard")

# name: (address, clicks, text that must be visible)
SHOTS = {
    "cfactory-backlog": (
        BOARD + "p/pulseboard/backlog",
        ("text:▸",),
        "Pulseboard: an uptime monitor",
    ),
    "cfactory-board": (BOARD + "p/pulseboard/planning", ("text:▸",), "Pulseboard: an"),
    "pfactory-board": (PLAN + "p/pulseboard/planning", (), "Pulseboard: an uptime monitor"),
    "pfactory-plan": (
        PLAN + "p/pulseboard/planning",
        ("button:List", "text:Pulseboard: an uptime monitor", "button:Review", "tab:Review"),
        "Review",
    ),
    "aifactory-steps": (CODE + TASK, ("tab:Subtasks",), "13 of 13 completed"),
    "aifactory-usage": (CODE + TASK, ("tab:Observability",), "Token usage"),
    "aifactory-brief": (CODE + TASK, (), "Pulseboard calls each address"),
    "tfactory-status": (TEST + "p/pulseboard", RUN, "Tests generated"),
    "tfactory-verdicts": (TEST + "p/pulseboard", (*RUN, "button:Verdicts"), "Accept"),
    "tfactory-acceptance": (
        TEST + "p/pulseboard",
        (*RUN, "button:Acceptance"),
        "Acceptance-criteria fidelity",
    ),
    "tfactory-evidence": (TEST + "p/pulseboard", (*RUN, "button:Evidence"), "Recordings"),
}


def click(page: Page, step: str) -> None:
    """Click ``tab:``, ``button:`` or ``text:`` followed by the words on it."""
    kind, words = step.split(":", 1)
    if kind == "text":
        page.get_by_text(words).last.click(timeout=8000)
    else:
        name = re.compile("^" + re.escape(words))
        role = page.get_by_role("tab", name=name).or_(page.get_by_role("button", name=name))
        role.first.click(timeout=8000)
    page.wait_for_timeout(700)


def shoot(name: str, out: Path) -> str:
    """Take one picture; return an error line or an empty string."""
    address, steps, words = SHOTS[name]
    (out / f"{name}.png").unlink(missing_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROMIUM)
        context = browser.new_context(viewport=SIZE, reduced_motion="reduce", color_scheme="dark")
        page = context.new_page()
        page.goto(address, wait_until="domcontentloaded", timeout=20000)
        skip = page.get_by_role("button", name="Skip Setup")
        try:
            with contextlib.suppress(Exception):  # the first-visit wizard, only on some portals
                skip.first.click(timeout=4000)
                page.wait_for_timeout(500)
            for step in steps:
                click(page, step)
            page.get_by_text(re.compile(re.escape(words), re.I)).first.wait_for(timeout=8000)
            if page.get_by_text(SETUP).count():
                raise RuntimeError("a setup dialog covers the page")
        except Exception as error:  # noqa: BLE001 — reported per picture, the others go on
            (out / "failed").mkdir(exist_ok=True)
            page.screenshot(path=out / f"failed/{name}.png")
            return f"{name}: {str(error).splitlines()[0]}"
        page.mouse.move(720, 899)
        page.wait_for_timeout(300)
        page.screenshot(path=out / f"{name}.png")
        browser.close()
    return ""


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    names = sys.argv[2:] or list(SHOTS)
    with ThreadPoolExecutor(4) as pool:
        failed = [line for line in pool.map(lambda name: shoot(name, folder), names) if line]
    sys.stdout.write(("\n".join(failed) or f"{len(names)} pictures") + "\n")
    sys.exit(bool(failed))
