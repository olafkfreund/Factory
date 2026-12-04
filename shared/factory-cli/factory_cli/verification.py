"""Factory's Git-backed verification ledger and read-only PR check."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from time import monotonic
from typing import Any

from factory_cli.model_report import (
    BY_ID,
    DEFAULT_LIMITS,
    RegisteredModel,
    read_descriptor,
    validate_report,
)

LEDGER = "verify/ledger.tsv"
HISTORY = "verify/history.tsv"
ROW_FIELDS = [
    "id",
    "kind",
    "property",
    "covers",
    "covers_hash",
    "command",
    "level",
    "red",
    "status",
    "checked_at",
    "commit",
]
LOG_FIELDS = ["id", "rule_hash", "covers_hash", "commit", "checked_at", "status", "note"]
KINDS = {"state", "transition", "precondition", "postcondition", "invariant", "liveness"}
LEVELS = {"sampled", "bounded", "exhaustive"}
STATUS = {"unchecked", "holds", "broken"}
REGULAR = {"100644", "100755"}
FULL_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
DIGEST = re.compile(r"[0-9a-f]{64}")
ID = re.compile(r"[a-z0-9][a-z0-9-]*")
OUTPUT_LIMIT = 1024 * 1024
TIMEOUT = 60
MIN_NOTE = 12
BLOB_HEADER_FIELDS = 3
Row = dict[str, str]


class VerificationError(ValueError):
    """Invalid or conflicting ledger data."""


def git_bytes(root: Path, *args: str, data: bytes | None = None) -> bytes:
    result = subprocess.run(  # noqa: S603 - fixed Git invocation, validated inputs
        ["git", "-C", str(root), *args],  # noqa: S607 - trusted tool path
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=60,
        check=False,
    )
    if result.returncode:
        raise VerificationError(f"Git {args[0]} failed")
    return result.stdout


def checkout(cwd: Path) -> Path:
    return Path(os.fsdecode(git_bytes(cwd, "rev-parse", "--show-toplevel").rstrip(b"\n")))


def path_key(raw: str) -> str:
    path = PurePosixPath(raw)
    if (
        not raw
        or path.is_absolute()
        or raw != path.as_posix()
        or raw == "."
        or any(part in {"..", ".git"} for part in path.parts)
        or any(char in raw for char in "\x00\t\n\r\\")
    ):
        raise VerificationError("expected a normalized repository-relative path")
    return raw


def read_regular(root: Path, name: str, *, missing_ok: bool = False) -> bytes | None:
    location = root
    for part in PurePosixPath(path_key(name)).parts:
        location /= part
        if location.is_symlink():
            raise VerificationError(f"symbolic link in {name}")
    if not location.exists() and missing_ok:
        return None
    if not location.is_file():
        raise VerificationError(f"missing regular file {name}")
    return location.read_bytes()


class Tree:
    """Read working files indexed by Git, or immutable objects from a commit."""

    def __init__(self, root: Path, commit: str | None = None) -> None:
        self.root = root
        self.commit = commit
        if commit is not None and not FULL_SHA.fullmatch(commit):
            raise VerificationError("expected an exact commit SHA")
        args = ("ls-files", "--stage", "-z") if commit is None else ("ls-tree", "-r", "-z", commit)
        self.entries: dict[str, tuple[str, str]] = {}
        for item in git_bytes(root, *args).split(b"\0"):
            if not item:
                continue
            meta, name = item.split(b"\t", 1)
            mode, second, third = meta.decode("ascii").split()
            if commit is None and third != "0":
                raise VerificationError("resolve index conflicts before checking the ledger")
            self.entries[os.fsdecode(name)] = mode, second if commit is None else third

    def read(self, name: str, *, missing_ok: bool = False) -> bytes | None:
        path_key(name)
        if self.commit is None:
            if name in self.entries and self.entries[name][0] not in REGULAR:
                raise VerificationError(f"tracked path is not a regular file: {name}")
            return read_regular(self.root, name, missing_ok=missing_ok)
        if name not in self.entries and missing_ok:
            return None
        if self.entries.get(name, ("", ""))[0] not in REGULAR:
            raise VerificationError(f"missing regular file {name}")
        return git_bytes(self.root, "cat-file", "blob", self.entries[name][1])


def table(raw: bytes | None, columns: list[str]) -> list[Row]:
    if raw is None:
        return []
    lines = raw.decode("utf-8").split("\n")
    if lines[0].split("\t") != columns or lines[-1]:
        raise VerificationError("invalid TSV header or missing final newline")
    rows = []
    for line in lines[1:-1]:
        cells = line.split("\t")
        if len(cells) != len(columns) or any("\r" in cell or "\0" in cell for cell in cells):
            raise VerificationError("invalid TSV row")
        rows.append(dict(zip(columns, cells, strict=True)))
    return rows


def vector(raw: str) -> list[str]:
    data = json.loads(raw)
    if (
        not isinstance(data, list)
        or not data
        or not all(isinstance(item, str) and item and "\0" not in item for item in data)
    ):
        raise VerificationError("expected a nonempty array of nonempty strings")
    return [str(item) for item in data]


def covers(row: Row) -> list[str]:
    paths = [path_key(path) for path in vector(row["covers"])]
    if any(not contains(["scripts", "shared", "apps/backend/cfactory"], path) for path in paths):
        raise VerificationError(
            "coverage must be inside scripts/, shared/ or apps/backend/cfactory/"
        )
    return paths


def contains(paths: list[str], name: str) -> bool:
    return any(name == path or name.startswith(path + "/") for path in paths)


def ledger(tree: Tree) -> dict[str, Row]:
    indexed: dict[str, Row] = {}
    for row in table(tree.read(LEDGER, missing_ok=True), ROW_FIELDS):
        key = row["id"]
        if (
            not ID.fullmatch(key)
            or key in indexed
            or row["kind"] not in KINDS
            or not row["property"].strip()
            or row["level"] not in LEVELS
            or row["status"] not in STATUS
        ):
            raise VerificationError("invalid or duplicate ledger property")
        covers(row)
        vector(row["command"])
        if row["red"] and not path_key(row["red"]).startswith("verify/red/"):
            raise VerificationError("red evidence must be under verify/red/")
        if row["status"] == "unchecked":
            if any(row[k] not in {"", "-"} for k in ("covers_hash", "commit", "checked_at")):
                raise VerificationError("unchecked property has run metadata")
        elif not (
            DIGEST.fullmatch(row["covers_hash"])
            and FULL_SHA.fullmatch(row["commit"])
            and row["checked_at"]
        ):
            raise VerificationError("recorded result is missing run metadata")
        indexed[key] = row
    return indexed


def history(tree: Tree) -> dict[str, Row]:
    latest = {}
    for row in table(tree.read(HISTORY, missing_ok=True), LOG_FIELDS):
        if (
            not ID.fullmatch(row["id"])
            or not DIGEST.fullmatch(row["rule_hash"])
            or not DIGEST.fullmatch(row["covers_hash"])
            or not FULL_SHA.fullmatch(row["commit"])
            or row["status"] not in {"holds", "broken"}
            or not row["note"].strip()
            or not row["checked_at"]
        ):
            raise VerificationError("invalid verification history entry")
        latest[row["id"]] = row
    return latest


def red_proof(tree: Tree, row: Row) -> bytes | None:
    path = row["red"]
    raw = tree.read(path, missing_ok=True) if path and path in tree.entries else None
    if raw is None:
        return None
    data = json.loads(raw)
    if not (
        isinstance(data, dict)
        and data.get("id") == row["id"]
        and data.get("command") == vector(row["command"])
        and type(data.get("exit")) is int
        and data["exit"] > 0
        and all(
            isinstance(data.get(key), str) and data[key].strip() for key in ("defect", "output")
        )
    ):
        raise VerificationError("red evidence does not match the recorded check")
    return raw


def rule_hash(row: Row, proof: bytes | None) -> str:
    definition = [row[k] for k in ("id", "kind", "property", "covers", "command", "level", "red")]
    return hashlib.sha256(json.dumps(definition).encode() + b"\0" + (proof or b"")).hexdigest()


def covered_hash(tree: Tree, row: Row) -> str:
    files: set[str] = set()
    for path in covers(row):
        matched = [name for name in tree.entries if contains([path], name)]
        if not matched:
            raise VerificationError(f"no tracked coverage at {path}")
        files.update(matched)
    digest = hashlib.sha256()
    for name in sorted(files):
        data = tree.read(name)
        if data is None:
            raise VerificationError(f"covered file is missing: {name}")
        for payload in (os.fsencode(name), data):
            digest.update(len(payload).to_bytes(8, "big"))
            digest.update(payload)
    return digest.hexdigest()


def row_state(tree: Tree, row: Row, latest: Row | None) -> str:
    try:
        hash_now = covered_hash(tree, row)
        proof = red_proof(tree, row)
    except VerificationError:
        return "stale"
    if row["status"] == "unchecked":
        return "unchecked"
    if (
        latest is None
        or latest["rule_hash"] != rule_hash(row, proof)
        or hash_now != row["covers_hash"]
        or any(row[k] != latest[k] for k in ("covers_hash", "commit", "checked_at", "status"))
    ):
        return "stale"
    if row["status"] == "broken":
        return "broken"
    return "holds" if proof else "never-red"


def check_pr(root: Path, base: str, head: str) -> list[str]:
    if not FULL_SHA.fullmatch(base) or not FULL_SHA.fullmatch(head):
        raise VerificationError("expected exact base and head commit SHAs")
    fork = git_bytes(root, "merge-base", base, head).decode().strip()
    before, after = Tree(root, fork), Tree(root, head)
    old, new = ledger(before), ledger(after)
    log = history(after)
    prior_log = history(before)
    original = before.read(HISTORY, missing_ok=True) or b""
    proposed = after.read(HISTORY, missing_ok=True) or b""
    if not proposed.startswith(original):
        return ["verification history was rewritten"]
    changed = [
        os.fsdecode(path)
        for path in git_bytes(
            root, "diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", fork, head, "--"
        ).split(b"\0")
        if path
    ]
    if any(path.startswith("verify/") for path in changed):
        base_history = Tree(root, base).read(HISTORY, missing_ok=True) or b""
        if not proposed.startswith(base_history):
            return ["base history advanced; synchronize the branch"]
    problems = [f"{key}: rule removed" for key in sorted(old.keys() - new.keys())]
    for key, row in new.items():
        prior = old.get(key)
        paths = covers(row) + (covers(prior) if prior else [])
        if (
            row == prior
            and row["red"] not in changed
            and log.get(key) == prior_log.get(key)
            and not any(contains(paths, path) for path in changed)
        ):
            continue
        model = BY_ID.get(key)
        if model is not None:
            try:
                model_definition(after, row, model)
            except (ValueError, OSError):
                problems.append(f"{key}: invalid model definition")
                continue
        state = row_state(after, row, log.get(key))
        if state != "holds":
            problems.append(f"{key}: {state}")
    return problems


def write_snapshot_entry(path: Path, destination: Path, mode: str, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if mode == "120000":
        target = Path(os.fsdecode(content))
        if target.is_absolute() or not (path.parent / target).resolve().is_relative_to(destination):
            raise VerificationError("snapshot symlink escapes the checkout")
        path.symlink_to(target)
    elif mode in REGULAR:
        path.write_bytes(content)
        if mode == "100755":
            path.chmod(0o755)
    else:
        raise VerificationError("unsupported Git file mode")


def time_left(deadline: float | None, limit: float) -> float:
    remaining = limit if deadline is None else min(limit, deadline - monotonic())
    if remaining <= 0:
        raise subprocess.TimeoutExpired("verification snapshot or checker", limit)
    return remaining


def snapshot(tree: Tree, destination: Path, deadline: float | None = None) -> None:
    """Copy the exact tracked blobs and safe links without Git export transforms."""
    with tempfile.TemporaryFile() as request, tempfile.TemporaryFile() as response:
        for _, oid in tree.entries.values():
            time_left(deadline, TIMEOUT)
            request.write(oid.encode("ascii") + b"\n")
        request.seek(0)
        result = subprocess.run(  # noqa: S603 - read exact Git blob objects
            ["git", "-C", str(tree.root), "cat-file", "--batch"],  # noqa: S607
            stdin=request,
            stdout=response,
            stderr=subprocess.DEVNULL,
            timeout=time_left(deadline, TIMEOUT),
            check=False,
        )
        if result.returncode:
            raise VerificationError("Git snapshot failed")
        response.seek(0)
        for name, (mode, oid) in tree.entries.items():
            time_left(deadline, TIMEOUT)
            path = destination / path_key(name)
            header = response.readline().split()
            if len(header) != BLOB_HEADER_FIELDS or header[:2] != [oid.encode("ascii"), b"blob"]:
                raise VerificationError("snapshot contains a non-blob Git entry")
            size = int(header[2])
            content = response.read(size)
            if len(content) != size or response.read(1) != b"\n":
                raise VerificationError("incomplete Git snapshot")
            write_snapshot_entry(path, destination, mode, content)
        for name, (mode, _) in tree.entries.items():
            time_left(deadline, TIMEOUT)
            if mode == "120000" and not (destination / name).resolve().is_relative_to(destination):
                raise VerificationError("snapshot symlink escapes the checkout")


def exhaustive_output(raw: bytes) -> bool:
    try:
        report = json.loads(raw)
    except (ValueError, UnicodeError):
        return False
    return isinstance(report, dict) and report.get("exhaustive") is True


def run_check(  # noqa: PLR0913 - shared checker execution controls
    tree: Tree,
    row: Row,
    *,
    replacement: tuple[str, bytes] | None = None,
    deadline: float | None = None,
    capture: bool = False,
    timeout: float | None = None,
) -> tuple[int, bytes, bytes]:
    with (
        tempfile.TemporaryDirectory(prefix="factory-verify-") as directory,
        tempfile.TemporaryFile() as output,
        tempfile.TemporaryFile() as errors,
    ):
        scratch = Path(directory).resolve()
        source = scratch / "source"
        source.mkdir()
        snapshot(tree, source, deadline)
        if replacement is not None:
            name, content = replacement
            (source / name).write_bytes(content)
        home = scratch / "home"
        home.mkdir()
        search_path = os.pathsep.join(
            entry for entry in os.get_exec_path() if Path(entry).is_absolute()
        )
        env = {"PATH": search_path, "HOME": str(home), "TMPDIR": directory, "LANG": "C.UTF-8"}
        try:
            result = subprocess.run(  # noqa: S603 - explicit trusted-checkout ledger run
                vector(row["command"]),
                cwd=source,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=errors if capture else subprocess.DEVNULL,
                timeout=time_left(
                    deadline, timeout if timeout is not None else (5 if capture else TIMEOUT)
                ),
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            if capture:
                raise
            return -1, b"", b""
        if not capture and (result.returncode or row["level"] != "exhaustive"):
            return result.returncode, b"", b""

        output.seek(0)
        errors.seek(0)
        return result.returncode, output.read(OUTPUT_LIMIT + 1), errors.read(1)


def model_definition(tree: Tree, row: Row, model: RegisteredModel) -> str | None:
    paths = covers(row)
    if (
        row["id"] != model.property_id
        or row["level"] != "exhaustive"
        or vector(row["command"]) != model.argv
        or not all(contains(paths, path) for path in model.required_coverage)
    ):
        raise VerificationError("ledger property does not match the registered model")
    raw = tree.read(model.descriptor)
    if raw is None:
        raise VerificationError("missing registered model descriptor")
    try:
        descriptor = read_descriptor(model, raw)
    except ValueError as exc:
        raise VerificationError("invalid registered model descriptor") from exc
    engine_commit = descriptor.get("engine_commit")
    return engine_commit if isinstance(engine_commit, str) else None


def execute(tree: Tree, row: Row) -> bool:
    model = BY_ID.get(row["id"])
    if model is not None:
        engine_commit = model_definition(tree, row, model)
        try:
            code, raw, errors = run_check(tree, row, capture=True, timeout=TIMEOUT)
            if errors or len(raw) > OUTPUT_LIMIT:
                return False
            validate_report(raw, model, DEFAULT_LIMITS, code, engine_commit)
        except (ValueError, OSError, subprocess.TimeoutExpired):
            return False
        return code == 0
    exit_code, report, _ = run_check(tree, row)
    return exit_code == 0 and (
        row["level"] != "exhaustive" or (len(report) <= OUTPUT_LIMIT and exhaustive_output(report))
    )


def save_result(root: Path, rows: dict[str, Row], event: Row) -> None:
    original = read_regular(root, HISTORY, missing_ok=True)
    location = root / HISTORY
    with location.open("ab") as log:
        if original is None:
            log.write(("\t".join(LOG_FIELDS) + "\n").encode())
        log.write(("\t".join(event[field] for field in LOG_FIELDS) + "\n").encode())
        log.flush()
        os.fsync(log.fileno())
    with tempfile.NamedTemporaryFile(dir=location.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(("\t".join(ROW_FIELDS) + "\n").encode())
            for row in rows.values():
                out.write(("\t".join(row[field] for field in ROW_FIELDS) + "\n").encode())
            out.close()
            temp.chmod(stat.S_IMODE((root / LEDGER).stat().st_mode))
            temp.replace(root / LEDGER)
        finally:
            temp.unlink(missing_ok=True)


def run_property(root: Path, key: str, note: str) -> str:
    cleaned = " ".join(note.split())
    if len(cleaned) < MIN_NOTE or "\0" in cleaned:
        raise VerificationError("include a note explaining what was checked")
    git_dir = Path(os.fsdecode(git_bytes(root, "rev-parse", "--absolute-git-dir").rstrip(b"\n")))
    with (git_dir / "factory-verification.lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        commit = git_bytes(root, "rev-parse", "HEAD").decode().strip()
        committed, working = Tree(root, commit), Tree(root)
        row = ledger(committed).get(key)
        rows = ledger(working)
        if row is None or rows.get(key) != row:
            raise VerificationError("commit the selected property before running it")
        covered = covered_hash(committed, row)
        proof = red_proof(committed, row)
        history(working)
        original_log = working.read(HISTORY, missing_ok=True)
        if covered_hash(working, row) != covered or red_proof(working, row) != proof:
            raise VerificationError("commit the covered changes and red evidence first")
        outcome = "holds" if execute(committed, row) else "broken"
        current = Tree(root)
        if (
            git_bytes(root, "rev-parse", "HEAD").decode().strip() != commit
            or ledger(current) != rows
            or current.read(HISTORY, missing_ok=True) != original_log
            or covered_hash(current, row) != covered
            or red_proof(current, row) != proof
        ):
            raise VerificationError("the checkout changed during verification")
        event = {
            "id": key,
            "rule_hash": rule_hash(row, proof),
            "covers_hash": covered,
            "commit": commit,
            "checked_at": datetime.now(UTC).isoformat(),
            "status": outcome,
            "note": cleaned,
        }
        rows[key].update({k: event[k] for k in ("covers_hash", "commit", "checked_at", "status")})
        save_result(root, rows, event)
    return "never-red" if outcome == "holds" and proof is None else outcome


def operate(
    cwd: Path,
    operation: str,
    target: str = "",
    note: str = "",
) -> tuple[dict[str, Any], int]:
    try:
        root = checkout(cwd)
        if operation == "run":
            state = run_property(root, target, note)
            return {"id": target, "status": state}, 0 if state == "holds" else 1
        tree = Tree(root)
        rows = ledger(tree)
        log = history(tree)
        if operation == "cover":
            path_key(target)
            rows = {
                key: row
                for key, row in rows.items()
                if contains(covers(row), target)
                or any(contains([target], path) for path in covers(row))
            }
            if not rows:
                return {"path": target, "status": "NO RULE", "properties": []}, 0
        return {
            "properties": [
                {
                    "id": key,
                    "property": row["property"],
                    "status": row_state(tree, row, log.get(key)),
                }
                for key, row in rows.items()
            ]
        }, 0
    except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        # JSON parser errors do not include input, and raw check output never enters this path.
        message = (
            str(exc) if isinstance(exc, VerificationError) else "unable to read verification data"
        )
        return {"error": message}, 2


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["check"])
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--base-sha", required=True)
    parser.add_argument("--head-sha", required=True)
    args = parser.parse_args()
    try:
        problems = check_pr(args.root, args.base_sha, args.head_sha)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        sys.stderr.write("Invalid verification ledger or Git input\n")
        return 2
    sys.stdout.write(("\n".join(problems) if problems else "Verification ledger passed") + "\n")
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
