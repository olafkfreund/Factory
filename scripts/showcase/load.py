"""load.py <recording> <home dir>: turn a recording of record.sh into homes for a local copy.

Paths and internal addresses become neutral ones; the project keeps its data and gets a short name.
"""

import json
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

APPS = ("aifactory", "pfactory", "tfactory")
NEUTRAL = (
    (re.compile(rb"/home/nonroot"), b"/home/demo"),
    (re.compile(rb"[a-z0-9.-]+\.svc\.cluster\.local"), b"service.example"),
    (re.compile(rb"([a-z0-9-]+)\.freundcloud\.org\.uk"), rb"\1.example.com"),
)
SECRET = re.compile(
    rb"acw_[0-9a-f]{8}|gh[pousr]_\w{20}|github_pat_|sk-ant-|PRIVATE KEY|eyJ\w{20,}\.eyJ"
)


def neutral(folder: Path) -> None:
    """Rewrite text files in *folder*; refuse anything that looks like a credential."""
    for path in (p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()):
        data = path.read_bytes()
        if SECRET.search(data):
            raise SystemExit(f"looks like a credential, not loaded: {path}")
        if b"\0" in data[:4096]:
            continue
        new = data
        for pattern, value in NEUTRAL:
            new = pattern.sub(value, new)
        if new != data:
            path.write_bytes(new)


def insert(db: sqlite3.Connection, table: str, row: dict) -> None:
    """Insert the fields of *row* that *table* has; table names come from this file only."""
    known = {column[1] for column in db.execute(f"pragma table_info({table})")}
    names = [name for name in row if name in known]
    marks = ",".join("?" * len(names))
    db.execute(
        f"insert into {table} ({','.join(names)}) values ({marks})",  # noqa: S608
        [row[name] for name in names],
    )


def load_cards(rows: Path, database: Path, name: str) -> None:
    """Put the recorded cards into an empty CFactory database, without any connection secret."""
    data = json.loads(rows.read_text())
    db = sqlite3.connect(database)
    for table in ("cards", "work_items", "git_repository", "git_connection"):
        db.execute(f"delete from {table}")  # noqa: S608
    for repo in data["repos"]:
        at = {
            "created_at": data["cards"][0]["created_at"],
            "updated_at": data["cards"][0]["updated_at"],
        }
        base = {"tenant_id": "default", **at}
        connection = {"id": 1, "provider": "github", "base_url": "https://api.github.com"}
        insert(
            db,
            "git_connection",
            {**connection, "label": "GitHub", "credential_rejected": 0, **base},
        )
        short = {**repo, "project": f"demo/{name}", "connection_id": 1, "default_for_tenant": 1}
        insert(db, "git_repository", {**short, **base})
    for table in ("cards", "work_items"):
        for row in data[table]:
            insert(db, table, row)
    db.commit()


def main(recording: Path, home: Path, name: str = "pulseboard") -> None:
    """Build ``<home>/<app>/.<app>`` for the three portals and keep the card rows for load_cards."""
    rows = json.loads((recording / "cfactory/rows.json").read_text())
    repo = rows["repos"][0]
    slug = repo["project"].replace("/", "-")
    for app in APPS:
        target = home / app / f".{app}"
        shutil.rmtree(home / app, ignore_errors=True)
        source = recording / app
        shutil.copytree(source, target, symlinks=True) if source.is_dir() else target.mkdir(
            parents=True
        )
        work = target / "workspaces" / slug
        (work / f".{app}").mkdir(parents=True, exist_ok=True)
        ids = {"aifactory": repo["aifactory_project_id"], "pfactory": slug}
        others = [p.name for p in (target / "workspaces").iterdir() if p.name != slug]
        project = {
            "name": name,
            "aliases": [slug],
            "path": f"/home/demo/.{app}/workspaces/{slug}",
            "created_at": rows["cards"][0]["created_at"]
            if rows["cards"]
            else "2026-01-01T00:00:00",
            "updated_at": rows["cards"][0]["updated_at"]
            if rows["cards"]
            else "2026-01-01T00:00:00",
        }
        project_id = ids.get(app) or (others[0] if others else slug)
        (target / "projects.json").write_text(json.dumps({project_id: project}))
        (target / "settings.json").write_text(
            json.dumps({"theme": "dark", "onboardingCompleted": True, "uiScale": 100})
        )
        neutral(target)
        # The portals ask to set up git for a project without a commit.
        who = ["-c", "user.name=demo", "-c", "user.email=demo@example.com"]
        for command in (
            ["init", "-q", "-b", "main"],
            [*who, "commit", "-q", "--allow-empty", "-m", "Start"],
        ):
            subprocess.run(["git", *command], cwd=work, check=True)  # noqa: S603, S607
    for session in (home / "pfactory/.pfactory/plan-sessions").glob("*.json"):
        plan = json.loads(session.read_text())
        session.write_text(json.dumps({**plan, "org_id": "default"}))


if __name__ == "__main__":
    if sys.argv[1] == "cards":
        load_cards(Path(sys.argv[2]), Path(sys.argv[3]), "pulseboard")
    else:
        main(Path(sys.argv[1]), Path(sys.argv[2]))
