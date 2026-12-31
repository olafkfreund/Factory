"""clips.py <out dir> [name ...]: record the showcase clips from the copy that up.sh runs.

A clip is a list of steps. Each step moves a visible pointer to one thing, clicks it and gives the
viewer time to read. A step that finds nothing fails the clip. Needs ffmpeg.
"""

import base64
import contextlib
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import Locator, Page, sync_playwright
from shots import BOARD, CHROMIUM, CODE, PLAN, RUN, SETUP, SIZE, TASK, TEST

POINTER = """addEventListener('DOMContentLoaded', () => {
  const dot = document.createElement('div');
  dot.style.cssText = 'position:fixed;z-index:2147483647;width:22px;height:22px;margin:-11px;' +
    'border-radius:50%;background:#fabd2f99;border:2px solid #fabd2f;pointer-events:none;' +
    'left:720px;top:450px;transition:transform .15s';
  document.documentElement.append(dot);
  addEventListener('mousemove', (e) => {
    dot.style.left = e.clientX + 'px'; dot.style.top = e.clientY + 'px';
  }, true);
  addEventListener('mousedown', () => { dot.style.transform = 'scale(.6)'; }, true);
  addEventListener('mouseup', () => { dot.style.transform = ''; }, true);
});"""

# name: (address, steps before the recording, steps in the recording)
# A step is "<tab|button|link|text>:<words>" (click), "scroll:<pixels>" or "wait:<milliseconds>".
CLIPS = {
    "plan": (
        PLAN + "p/pulseboard/planning",
        ("button:List", "text:Pulseboard: an uptime monitor", "button:Review", "tab:Review"),
        ("wait:1500", "tab:Pipeline", "tab:Review", "text:Architecture", "tab:Approval"),
    ),
    "code": (
        CODE + TASK,
        (),
        ("wait:1500", "tab:Subtasks", "scroll:500", "scroll:500", "tab:Observability"),
    ),
    "test": (
        TEST + "p/pulseboard",
        RUN,
        ("wait:1500", "button:Verdicts", "scroll:400", "button:Acceptance", "button:Evidence"),
    ),
    "board": (
        BOARD + "p/pulseboard/backlog",
        ("text:▸",),
        ("wait:1500", "button:+ New card", "wait:1500", "button:Cancel", "link:Planning board"),
    ),
}


def target(page: Page, step: str) -> Locator:
    """Find what a click step names."""
    kind, words = step.split(":", 1)
    if kind == "text":
        return page.get_by_text(words).last
    if kind == "link":
        return page.get_by_role("navigation").get_by_text(words).first
    name = re.compile("^" + re.escape(words))
    return page.get_by_role("tab", name=name).or_(page.get_by_role("button", name=name)).first


def play(page: Page, step: str, pause: int) -> None:
    """Do one step the way a person would: move, click, look."""
    kind, value = step.split(":", 1)
    if kind == "wait":
        page.wait_for_timeout(int(value))
        return
    if kind == "scroll":
        page.mouse.move(720, 500, steps=12)
        for _ in range(10):
            page.mouse.wheel(0, int(value) / 10)
            page.wait_for_timeout(40)
    else:
        spot = target(page, step)
        spot.wait_for(timeout=8000)
        spot.scroll_into_view_if_needed(timeout=8000)
        box = spot.bounding_box()
        if box is None:
            raise RuntimeError(f"nothing to click for {step}")
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=20)
        page.wait_for_timeout(250)
        spot.click(timeout=8000)
    page.wait_for_timeout(pause)


def encode(frames: list[tuple[float, bytes]], end: float, out: Path) -> None:
    """Write the frames, each shown for as long as it stood on screen, as MP4 with a poster."""
    with tempfile.TemporaryDirectory() as folder:
        times = [when for when, _ in frames] + [end]
        lines = []
        for i, (when, data) in enumerate(frames):
            Path(folder, f"{i:05}.jpg").write_bytes(data)
            lines += [f"file {i:05}.jpg", f"duration {max(times[i + 1] - when, 0.02):.3f}"]
        lines.append(f"file {len(frames) - 1:05}.jpg")
        Path(folder, "list").write_text("\n".join(lines) + "\n", encoding="utf-8")
        base = ["ffmpeg", "-loglevel", "error", "-y"]
        video = ["-vf", "fps=25,format=yuv420p", "-c:v", "libx264", "-crf", "27", "-preset", "slow"]
        read = ["-f", "concat", "-i", f"{folder}/list"]
        subprocess.run(  # noqa: S603 — fixed program, own file names
            [*base, *read, *video, "-movflags", "+faststart", f"{out}.mp4"], check=True
        )
        subprocess.run(  # noqa: S603
            [*base, "-i", f"{folder}/00000.jpg", "-quality", "85", f"{out}.webp"], check=True
        )


def record(name: str, out: Path) -> str:
    """Record one clip; return an error line or an empty string."""
    address, before, steps = CLIPS[name]
    frames: list[tuple[float, bytes]] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROMIUM)
        page = browser.new_context(viewport=SIZE, color_scheme="dark").new_page()
        page.add_init_script(POINTER)
        page.goto(address, wait_until="domcontentloaded", timeout=20000)
        try:
            with contextlib.suppress(Exception):  # the first-visit wizard, only on some portals
                page.get_by_role("button", name="Skip Setup").first.click(timeout=4000)
            for step in before:
                play(page, step, 700)
            if page.get_by_text(SETUP).count():
                raise RuntimeError("a setup dialog covers the page")
            devtools = page.context.new_cdp_session(page)

            def keep(event: dict) -> None:  # type: ignore[type-arg]
                frames.append((event["metadata"]["timestamp"], base64.b64decode(event["data"])))
                devtools.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})

            devtools.on("Page.screencastFrame", keep)
            devtools.send("Page.startScreencast", {"format": "jpeg", "quality": 95})
            for step in steps:
                play(page, step, 1800)
            end = time.time()
            devtools.send("Page.stopScreencast")
        except Exception as error:  # noqa: BLE001 — reported per clip, the others go on
            (out / "failed").mkdir(exist_ok=True)
            page.screenshot(path=out / f"failed/{name}.png")
            return f"{name}: {str(error).splitlines()[0]}"
        browser.close()
    encode(frames, end, out / name)
    return ""


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    names = sys.argv[2:] or list(CLIPS)
    with ThreadPoolExecutor(2) as pool:
        failed = [line for line in pool.map(lambda name: record(name, folder), names) if line]
    sys.stdout.write(("\n".join(failed) or f"{len(names)} clips") + "\n")
    sys.exit(bool(failed))
