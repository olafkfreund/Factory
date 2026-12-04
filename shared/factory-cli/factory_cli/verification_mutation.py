"""Local mutation pilot for the approval checker's digest assertion."""

from __future__ import annotations

import ast
import fcntl
import hashlib
import json
import os
import stat
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Any

from factory_cli.verification import (
    LEDGER,
    OUTPUT_LIMIT,
    Tree,
    VerificationError,
    checkout,
    covered_hash,
    covers,
    git_bytes,
    ledger,
    read_regular,
    red_proof,
    run_check,
    time_left,
    vector,
)

KEY = "approved-artifact-integrity"
CHECKER = "scripts/check_artifact_approvals.py"
REPORTER = "scripts/selftest_report.py"
PROOF = f"verify/red/{KEY}.txt"
COMMAND = ["python3", "-I", CHECKER, "--self-test"]
LABELS = (
    "plan over a draft spec is refused",
    "approving in order passes",
    "a deviations section does not count",
    "any other edit is reported as changed",
    "backfill re-stamps",
    "a re-approved spec makes the plan stale",
)
EXCLUDED = {"_self_test", "main", "_run_check", "_run_approve"}
INVERT = {
    "Eq": "NotEq",
    "NotEq": "Eq",
    "Lt": "GtE",
    "LtE": "Gt",
    "Gt": "LtE",
    "GtE": "Lt",
    "Is": "IsNot",
    "IsNot": "Is",
    "In": "NotIn",
    "NotIn": "In",
}
MAX_BUDGET = 32
MAX_SEED = (1 << 32) - 1
PILOT_TIMEOUT = 60
SUMMARY = "check_artifact_approvals self-test: "


def classify(exit_code: int, stdout: bytes, stderr: bytes) -> str:
    if stderr or len(stdout) > OUTPUT_LIMIT:
        return "invalid"
    cases = [f"  PASS  {label}" for label in LABELS]
    if exit_code == 0 and stdout == ("\n".join([*cases, SUMMARY + "PASSED", ""])).encode():
        return "survived"
    cases[3] = f"  FAIL  {LABELS[3]}"
    if exit_code == 1 and stdout == ("\n".join([*cases, SUMMARY + "FAILED (1)", ""])).encode():
        return "killed"
    return "invalid"


@dataclass(frozen=True)
class Edit:
    line: int
    column: int
    end_line: int
    end_column: int
    operator: str
    replacement: str

    def location(self) -> dict[str, str | int]:
        return {
            "path": CHECKER,
            "line": self.line,
            "column": self.column,
            "end_line": self.end_line,
            "end_column": self.end_column,
            "operator": self.operator,
        }

    def apply(self, source: bytes) -> bytes:
        lines = source.splitlines(keepends=True)
        start = sum(map(len, lines[: self.line - 1])) + self.column
        end = sum(map(len, lines[: self.end_line - 1])) + self.end_column
        return source[:start] + self.replacement.encode() + source[end:]


def edit(node: ast.expr | ast.stmt, operator: str, replacement: str) -> Edit:
    if node.end_lineno is None or node.end_col_offset is None:
        raise VerificationError("missing mutation source span")
    return Edit(
        node.lineno, node.col_offset, node.end_lineno, node.end_col_offset, operator, replacement
    )


def edits(source: bytes, seed: int, budget: int) -> list[Edit]:
    tree = ast.parse(source)
    choices: set[Edit] = set()
    pilot = None
    digest_condition = ast.dump(ast.parse("recorded != digest(artifact)", mode="eval").body)
    for function in tree.body:
        if not isinstance(function, ast.FunctionDef) or function.name in EXCLUDED:
            continue
        for node in ast.walk(function):
            if isinstance(node, ast.Compare):
                if function.name == "check_one" and ast.dump(node) == digest_condition:
                    pilot = edit(node, "disable digest mismatch", "False")
                for index, original in enumerate(node.ops):
                    inverse = INVERT[type(original).__name__]
                    ops = list(node.ops)
                    ops[index] = getattr(ast, inverse)()
                    comparison = ast.Compare(left=node.left, ops=ops, comparators=node.comparators)
                    choices.add(
                        edit(node, f"invert comparison {index}", f"({ast.unparse(comparison)})")
                    )
            elif isinstance(node, ast.BoolOp):
                for index in range(len(node.values)):
                    values = node.values[:index] + node.values[index + 1 :]
                    expression = (
                        values[0] if len(values) == 1 else ast.BoolOp(op=node.op, values=values)
                    )
                    choices.add(
                        edit(
                            node, f"remove boolean operand {index}", f"({ast.unparse(expression)})"
                        )
                    )
            elif isinstance(node, ast.If):
                for statement in node.body + node.orelse:
                    if isinstance(statement, ast.Raise):
                        choices.add(edit(statement, "neutralize guarded raise", "pass"))

    def order(item: Edit) -> tuple[bytes, bytes]:
        location = json.dumps([seed, item.location()], sort_keys=True).encode()
        return hashlib.sha256(location).digest(), location

    ordered = sorted(choices, key=order)
    if pilot is not None:
        ordered.insert(0, pilot)
    return ordered[:budget]


def candidate_result(
    committed: Tree, row: dict[str, str], source: bytes, item: Edit, deadline: float
) -> tuple[str, bytes]:
    try:
        modified = item.apply(source)
        compile(modified, CHECKER, "exec")
        time_left(deadline, PILOT_TIMEOUT)
        result = run_check(
            committed, row, replacement=(CHECKER, modified), deadline=deadline, capture=True
        )
    except subprocess.TimeoutExpired:
        return "timed_out", b""
    except (OSError, SyntaxError, ValueError):
        return "invalid", b""
    return classify(*result), result[1]


def check_checkout(root: Path, committed: Tree, row: dict[str, str], proof: bytes | None) -> None:
    paths = [LEDGER, PROOF, CHECKER, REPORTER]
    working = Tree(root)
    if (
        git_bytes(root, "rev-parse", "HEAD").decode().strip() != committed.commit
        or any(working.entries.get(path) != committed.entries.get(path) for path in paths)
        or ledger(working).get(KEY) != row
        or covered_hash(working, row) != covered_hash(committed, row)
        or read_regular(root, PROOF, missing_ok=True) != proof
    ):
        raise VerificationError("the checkout changed or has uncommitted verification inputs")


def save_proof(
    root: Path,
    committed: Tree,
    row: dict[str, str],
    previous: bytes | None,
    payload: dict[str, Any],
) -> None:
    location = root / PROOF
    check_checkout(root, committed, row, previous)
    location.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=location.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write((json.dumps(payload, indent=2) + "\n").encode())
            out.close()
            temp.chmod(stat.S_IMODE(location.stat().st_mode) if previous is not None else 0o644)
            check_checkout(root, committed, row, previous)
            temp.replace(location)
        finally:
            temp.unlink(missing_ok=True)


def run_pilot(
    committed: Tree, row: dict[str, str], budget: int, seed: int
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    deadline = monotonic() + PILOT_TIMEOUT
    try:
        baseline = run_check(committed, row, deadline=deadline, capture=True)
    except subprocess.TimeoutExpired as exc:
        raise VerificationError("the unmodified mutation baseline timed out") from exc
    if classify(*baseline) != "survived":
        raise VerificationError(
            "the unmodified mutation baseline did not pass all expected assertions"
        )

    source = committed.read(CHECKER)
    if source is None:
        raise VerificationError("missing committed mutation source")
    try:
        candidates = edits(source, seed, budget)
    except SyntaxError as exc:
        raise VerificationError("the committed mutation source cannot be parsed") from exc
    counts = {"killed": 0, "survived": 0, "invalid": 0, "timed_out": 0}
    survivors = []
    proof = None
    truncated = False
    for item in candidates:
        if monotonic() >= deadline:
            truncated = True
            break
        outcome, output = candidate_result(committed, row, source, item, deadline)
        counts[outcome] += 1
        if outcome == "timed_out" and monotonic() >= deadline:
            truncated = True
            break
        if outcome == "survived":
            survivors.append(item.location())
        if outcome == "killed" and proof is None:
            proof = {
                "id": KEY,
                "command": COMMAND,
                "exit": 1,
                "output": output.decode("ascii"),
                "defect": f"{item.operator} at {CHECKER}:{item.line}",
                "commit": committed.commit,
                "seed": seed,
                "mutation": item.location(),
            }
    scored = counts["killed"] + counts["survived"]
    attempted = sum(counts.values())
    return {
        "id": KEY,
        "seed": seed,
        "budget": budget,
        "attempted": attempted,
        "truncated": truncated,
        **counts,
        "survivors": survivors,
        "score": counts["killed"] / scored if scored else None,
        "proof_written": proof is not None,
    }, proof


def mutate(root: Path, key: str, budget: int, seed: int) -> dict[str, Any]:
    if type(budget) is not int or not 1 <= budget <= MAX_BUDGET:
        raise VerificationError(f"mutation budget must be an integer from 1 to {MAX_BUDGET}")
    if type(seed) is not int or not 0 <= seed <= MAX_SEED:
        raise VerificationError(f"mutation seed must be an integer from 0 to {MAX_SEED}")
    git_dir = Path(os.fsdecode(git_bytes(root, "rev-parse", "--absolute-git-dir").rstrip(b"\n")))
    with (git_dir / "factory-verification.lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        committed = Tree(root, git_bytes(root, "rev-parse", "HEAD").decode().strip())
        row = ledger(committed).get(key)
        if (
            key != KEY
            or row is None
            or row["level"] != "sampled"
            or row["red"] != PROOF
            or vector(row["command"]) != COMMAND
            or set(covers(row)) != {CHECKER, REPORTER}
        ):
            raise VerificationError("unsupported mutation property or check definition")
        previous = red_proof(committed, row)
        check_checkout(root, committed, row, previous)
        result, proof = run_pilot(committed, row, budget, seed)
        if proof is not None:
            save_proof(root, committed, row, previous, proof)
    return result


def operate_mutation(
    cwd: Path, key: str, budget: int = 16, seed: int = 0
) -> tuple[dict[str, Any], int]:
    try:
        return mutate(checkout(cwd), key, budget, seed), 0
    except VerificationError as exc:
        return {"error": str(exc)}, 2
    except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired):
        return {"error": "unable to run the verification mutation pilot"}, 2
