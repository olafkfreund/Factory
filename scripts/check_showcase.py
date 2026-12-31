#!/usr/bin/env python3
"""check_showcase.py [repo root]: keep the showcase pictures honest.

Every file in docs/assets/showcase must be shown on a page, be small enough, and have its source
(run, version, date) in sources.json. Everything a page shows must exist, and carry a text for
people who cannot see it.
"""

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

LIMIT_KB = {".webp": 250, ".mp4": 3000, ".gif": 5000}
TOTAL_KB = 25000
FIELDS = ("shows", "version", "run", "run_date", "taken", "how")
USE = re.compile(r"assets/showcase/([\w.-]+\.\w+)")
CODE = re.compile(r"^```.*?^```|`[^`\n]*`", re.S | re.M)
MARKDOWN = re.compile(r"!\[([^\]]*)\]\(([^)]*)\)")


class Shown(HTMLParser):
    """Collect the showcase files a page shows, and those shown without a text."""

    def __init__(self, page: str) -> None:
        """Read the page; comments and code do not count."""
        super().__init__()
        self.names: set[str] = set()
        self.silent: list[str] = []
        self.video_text: str | None = ""
        page = CODE.sub("", page)
        self.feed(page)
        for text, address in MARKDOWN.findall(page):
            self.note(address, text)

    def note(self, address: str | None, text: str | None) -> None:
        """Remember one shown file and whether it has a text."""
        for name in USE.findall(address or ""):
            self.names.add(name)
            if not (text or "").strip():
                self.silent.append(name)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Look at pictures and videos; a source belongs to the video around it."""
        found = dict(attrs)
        if tag == "img":
            self.note(found.get("src"), found.get("alt"))
        elif tag == "video":
            self.video_text = found.get("aria-label")
            self.note(found.get("poster"), self.video_text)
            self.note(found.get("src"), self.video_text)
        elif tag == "source":
            self.note(found.get("src"), self.video_text)


def problems(root: Path) -> list[str]:
    """Return one line per problem."""
    folder, docs = root / "docs/assets/showcase", root / "docs"
    sources = json.loads((folder / "sources.json").read_text(encoding="utf-8"))
    media = {f.name: f.stat().st_size for f in folder.iterdir() if f.name != "sources.json"}
    found, used = [] if media else ["docs/assets/showcase is empty"], set()
    for page in [root / "README.md", *sorted(docs.rglob("*.md")), *sorted(docs.rglob("*.html"))]:
        shown = Shown(page.read_text(encoding="utf-8"))
        used |= shown.names
        where = page.relative_to(root)
        found += [f"{where}: {n} does not exist" for n in sorted(shown.names - media.keys())]
        found += [f"{where}: no alt text or label for {name}" for name in shown.silent]
    for name, size in sorted(media.items()):
        limit = LIMIT_KB.get(Path(name).suffix)
        if limit is None:
            found.append(f"{name}: not a webp, mp4 or gif")
        elif size > limit * 1024:
            found.append(f"{name}: {size} bytes, at most {limit} KB")
        if name not in used:
            found.append(f"{name}: not shown on any page")
        missing = [f for f in FIELDS if not sources.get(name, {}).get(f)]
        if missing:
            found.append(f"{name}: sources.json lacks {', '.join(missing)}")
    gone = sorted(sources.keys() - media.keys())
    found += [f"sources.json: {name} does not exist" for name in gone]
    if sum(media.values()) > TOTAL_KB * 1024:
        found.append(f"{sum(media.values())} bytes together, at most {TOTAL_KB} KB")
    return found


def main(root: Path) -> int:
    """Print the problems, or the files that were checked."""
    lines = problems(root)
    names = sorted(json.loads((root / "docs/assets/showcase/sources.json").read_text("utf-8")))
    ok = f"showcase: {len(names)} file(s) exist, are shown and have a source: {', '.join(names)}"
    sys.stdout.write(("\n".join(lines) or ok) + "\n")
    return int(bool(lines))


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1] if len(sys.argv) > 1 else ".")))
