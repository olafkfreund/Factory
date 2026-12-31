#!/usr/bin/env python3
"""check_showcase.py [repo root]: keep the showcase pictures honest.

Every file in docs/assets/showcase must be used on a page, be small enough, and have its source
(run, version, date) in sources.json. Every use must name a file that exists, and carry a text for
people who cannot see it.
"""

import json
import re
import sys
from pathlib import Path

LIMIT_KB = {".webp": 250, ".mp4": 3000, ".gif": 5000}
TOTAL_KB = 25000
FIELDS = ("shows", "version", "run", "run_date", "taken", "how")
USE = re.compile(r"assets/showcase/([\w.-]+\.\w+)")
TAG = re.compile(r"<(?:img|video)\b.*?>(?=\s*(?:<|$))", re.S)
TEXT = re.compile(r'\b(?:alt|aria-label)="[^"]+"')


def problems(root: Path) -> list[str]:
    """Return one line per problem."""
    folder = root / "docs/assets/showcase"
    sources = json.loads((folder / "sources.json").read_text(encoding="utf-8"))
    media = {f.name: f.stat().st_size // 1024 for f in folder.iterdir() if f.name != "sources.json"}
    found, used = [], set()
    for page in [root / "README.md", *sorted((root / "docs").rglob("*.md"))]:
        text = page.read_text(encoding="utf-8")
        names = set(USE.findall(text)) - {"sources.json"}
        used |= names
        where = page.relative_to(root)
        found += [f"{where}: {name} does not exist" for name in sorted(names - media.keys())]
        for tag in TAG.findall(text):
            if "assets/showcase/" in tag and not TEXT.search(tag):
                found.append(f"{where}: no alt text or label for {USE.findall(tag)[0]}")
    for name, size in sorted(media.items()):
        limit = LIMIT_KB.get(Path(name).suffix)
        if limit is None:
            found.append(f"{name}: not a webp, mp4 or gif")
        elif size > limit:
            found.append(f"{name}: {size} KB, at most {limit}")
        if name not in used:
            found.append(f"{name}: not used on any page")
        missing = [f for f in FIELDS if not sources.get(name, {}).get(f)]
        if missing:
            found.append(f"{name}: sources.json lacks {', '.join(missing)}")
    found += [
        f"sources.json: {name} does not exist" for name in sorted(sources.keys() - media.keys())
    ]
    if sum(media.values()) > TOTAL_KB:
        found.append(f"{sum(media.values())} KB together, at most {TOTAL_KB}")
    return found


if __name__ == "__main__":
    lines = problems(Path(sys.argv[1] if len(sys.argv) > 1 else "."))
    sys.stdout.write("\n".join(lines) + "\n" if lines else "showcase: ok\n")
    sys.exit(bool(lines))
