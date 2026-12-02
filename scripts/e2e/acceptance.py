"""Private acceptance bundles and revision-bound pytest outcomes."""

import hashlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import tempfile
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scripts.e2e.cost import measured_cost

SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"[0-9a-f]{64}")
BASE_FILE = re.compile(r"(?!\.)(?:[\w-]+/)*[\w-]+\.py", re.ASCII)
TEST_FILE = re.compile(r"test_[A-Za-z0-9_]+\.py")
NODE = re.compile(
    r"test_[a-zA-Z0-9_]+\.py::(?:[a-zA-Z_]\w*::)*test_\w+(?:\[[^\s/\\\[\]]+\])?", re.ASCII
)
IDENTITY = re.compile(r"[A-Za-z0-9][A-Za-z0-9. _:/-]{0,127}")
CLAUDE_MODEL = re.compile(r"claude-(?:[0-9]+-)*(?:sonnet|opus|haiku)(?:-[0-9]+)+", re.ASCII)
MAX_BYTES = 512 * 1024
MAX_FILE_BYTES = 64 * 1024
MAX_FILES = 32
MAX_TESTS = 128
MAX_REASON_CHARS = 1000
MIN_CONTRADICTING_CRITERIA = 2
DESIGNER_API_KEY_ENV = "ANTHROPIC_API_KEY"
DESIGNER_OAUTH_ENV = "CLAUDE_CODE_OAUTH_TOKEN"
DESIGNER_RUNTIME_ENV = {
    "PATH",
    "LANG",
    "LANGUAGE",
    "LC_ALL",
    "LC_COLLATE",
    "LC_CTYPE",
    "LC_MESSAGES",
    "LC_MONETARY",
    "LC_NUMERIC",
    "LC_TIME",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    "NIX_SSL_CERT_FILE",
    "REQUESTS_CA_BUNDLE",
    "CURL_CA_BUNDLE",
    "NODE_EXTRA_CA_CERTS",
}


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def git(work: Path, *args: str) -> bytes:
    executable = shutil.which("git")
    if executable is None:
        raise RuntimeError("git unavailable")
    result = subprocess.run(  # noqa: S603
        [executable, "-C", str(work), *args],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=30,
    )
    if result.returncode:
        raise RuntimeError("acceptance git read failed")
    return result.stdout


def clean_revision(checkout: Path) -> str:
    if Path(git(checkout, "rev-parse", "--show-toplevel").decode().strip()) != checkout:
        raise ValueError("acceptance checkout must be the repository root")
    if git(checkout, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("acceptance checkout must be clean")
    return git(checkout, "rev-parse", "HEAD").decode().strip()


def tracked(work: Path, sha: str) -> dict[str, tuple[str, str]]:
    if not SHA.fullmatch(sha):
        raise ValueError("invalid acceptance source SHA")
    entries = {}
    for line in git(work, "ls-tree", "-rz", sha).split(b"\0"):
        if not line:
            continue
        metadata, name = line.decode().split("\t", 1)
        mode, kind, oid = metadata.split()
        if (
            kind != "blob"
            or mode not in {"100644", "100755"}
            or any(part.lower() in {"", ".", "..", ".git"} for part in name.split("/"))
        ):
            raise ValueError("unsupported entry in acceptance snapshot")
        entries[name] = (oid, mode)
    return entries


def snapshot(work: Path, sha: str, target: Path) -> str:
    actual = (
        git(work, "rev-parse", "--verify", f"{sha}^{{commit}}").decode().strip()
        if SHA.fullmatch(sha)
        else ""
    )
    if actual != sha:
        raise ValueError("acceptance snapshot SHA mismatch")
    for name, (oid, mode) in tracked(work, actual).items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(git(work, "cat-file", "blob", oid))
        if mode == "100755":
            path.chmod(0o755)
    return actual


def fixture_inputs(work: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    sha = git(work, "rev-parse", "HEAD").decode().strip()
    tree = git(work, "rev-parse", f"{sha}^{{tree}}").decode().strip()
    entries = tracked(work, sha)
    artifacts = {}
    spec = b""
    for stage in ("intent", "spec", "plan"):
        paths = [name for name in entries if re.fullmatch(rf"{stage}/[^/]+\.md", name)]
        if len(paths) != 1:
            raise ValueError("expected one approved artifact per stage")
        source = git(work, "cat-file", "blob", entries[paths[0]][0])
        if not source.startswith(b"---\nstatus: approved\n"):
            raise ValueError("acceptance artifact is not approved")
        artifacts[stage] = digest(source)
        if stage == "spec":
            spec = source
    excerpts = {
        name: git(work, "cat-file", "blob", oid)[:MAX_FILE_BYTES].decode(errors="replace")
        for name, (oid, _mode) in entries.items()
        if BASE_FILE.fullmatch(name) and not name.startswith("tests/")
    }
    return {
        "base_sha": sha,
        "base_tree": tree,
        "artifact_digests": artifacts,
        "execution_profile_digest": digest(
            git(work, "cat-file", "blob", entries["execution.json"][0])
        ),
    }, {"base_sha": sha, "spec_text": spec.decode(), "files": excerpts}


def criteria_in(spec: str) -> list[str]:
    heading = re.search(r"^## (?:Verification|Acceptance Criteria)[ \t]*$", spec, re.MULTILINE)
    if heading is None:
        return []
    section = re.split(r"^#{1,6} ", spec[heading.end() :], maxsplit=1, flags=re.MULTILINE)[0]
    return [line.strip() for line in re.findall(r"^- (.+)$", section, re.MULTILINE)]


def preflight_inputs(max_budget_usd: float) -> dict[str, Any]:
    fixture = {
        "spec_text": "# Addition\n\n## Acceptance Criteria\n\n- add(2, 3) returns 5.\n",
        "files": {"addition.py": "def add(a, b):\n    raise NotImplementedError\n"},
    }
    return {
        **fixture,
        "base_sha": digest(json.dumps(fixture, sort_keys=True).encode())[:40],
        "max_budget_usd": max_budget_usd,
    }


def normalized_usage(value: object) -> dict[str, int | float] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("invalid acceptance usage")
    allowed = {
        "input_tokens",
        "output_tokens",
        "cache_read_tokens",
        "cache_creation_tokens",
        "total_tokens",
        "cost_usd",
        "duration_ms",
    }
    for key, number in value.items():
        if (
            key not in allowed
            or type(number) not in {float, int}
            or not math.isfinite(number)
            or number < 0
            or (key.endswith("_tokens") and type(number) is not int)
        ):
            raise ValueError("invalid acceptance usage")
    return value or None


def suite_digest(files: dict[str, bytes]) -> str:
    return digest(
        json.dumps(
            {name: digest(content) for name, content in files.items()}, sort_keys=True
        ).encode()
    )


class InvalidDesignBundleError(ValueError):
    def __init__(self, cost_usd: float | None) -> None:
        super().__init__("acceptance designer returned an invalid bundle")
        self.cost_usd = cost_usd


class DesignerLaunchError(RuntimeError):
    """A fixed diagnostic safe to report from the designer launcher."""


def _metered_credential() -> str:
    if os.environ.get(DESIGNER_OAUTH_ENV, "").strip():
        raise DesignerLaunchError("acceptance designer refuses CLAUDE_CODE_OAUTH_TOKEN")
    api_key = os.environ.get(DESIGNER_API_KEY_ENV, "").strip()
    if not api_key:
        raise DesignerLaunchError("acceptance designer requires ANTHROPIC_API_KEY")
    return api_key


@dataclass(frozen=True)
class Design:
    checkout: Path
    python: Path
    revision: str

    def invoke(self, inputs: dict[str, Any], timeout: float) -> dict[str, Any]:
        api_key = _metered_credential()
        if clean_revision(self.checkout) != self.revision:
            raise ValueError("TFactory designer checkout revision changed")
        request = json.dumps(inputs, ensure_ascii=False).encode()
        if len(request) > MAX_BYTES:
            raise ValueError("acceptance designer input too large")
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as diagnostics:
            try:
                with subprocess.Popen(  # noqa: S603
                    [str(self.python), "-m", "agents.acceptance_design"],
                    cwd=self.checkout / "apps" / "backend",
                    stdin=subprocess.PIPE,
                    stdout=output,
                    stderr=diagnostics,
                    start_new_session=True,
                    env={key: os.environ[key] for key in DESIGNER_RUNTIME_ENV if key in os.environ}
                    | {DESIGNER_API_KEY_ENV: api_key},
                ) as result:
                    try:
                        result.communicate(request, timeout=timeout)
                    except subprocess.TimeoutExpired:
                        with suppress(ProcessLookupError):
                            os.killpg(result.pid, signal.SIGKILL)
                        raise
            except subprocess.TimeoutExpired:
                raise DesignerLaunchError("acceptance designer timed out") from None
            except OSError:
                raise DesignerLaunchError("acceptance designer did not complete") from None
            if result.returncode:
                diagnostics.seek(0)
                error = re.search(
                    rb"^acceptance design: (provider (?:authentication_failed|billing_error|"
                    rb"rate_limit|invalid_request|server_error|HTTP [45][0-9]{2}|"
                    rb"reached the turn limit))$",
                    diagnostics.read(4096),
                    re.MULTILINE,
                )
                reason = f": {error[1].decode()}" if error else ""
                raise DesignerLaunchError(f"acceptance designer exited unsuccessfully{reason}")
            output.seek(0)
            payload = output.read(MAX_BYTES + 1)
        if len(payload) > MAX_BYTES:
            raise ValueError("acceptance designer output too large")
        cost = None
        try:
            value = json.loads(payload, object_pairs_hook=_unique_keys)
            if isinstance(value, dict):
                cost = measured_cost(value.get("usage"))
            # Inspect decoded strings so JSON escapes cannot hide the credential.
            if json.dumps(api_key)[1:-1] in json.dumps(value):
                raise ValueError("credential in acceptance bundle")
            design = validate_design(value, inputs)
            model = design["model"]
            if design["provider"] != "claude" or not CLAUDE_MODEL.fullmatch(model):
                raise ValueError("invalid metered designer identity")
            return design
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            raise InvalidDesignBundleError(cost) from None


def _unique_keys(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate acceptance JSON key")
    return result


def _reason(value: object) -> bool:
    return isinstance(value, str) and 0 < len(value) <= MAX_REASON_CHARS and bool(value.strip())


def validate_design(value: Any, inputs: dict[str, Any]) -> dict[str, Any]:  # noqa: PLR0912
    if not isinstance(value, dict) or set(value) != {
        "base_sha",
        "criteria",
        "files",
        "contradictions",
        "provider",
        "model",
        "elapsed_seconds",
        "usage",
    }:
        raise ValueError("invalid acceptance designer fields")
    if value["base_sha"] != inputs["base_sha"] or not SHA.fullmatch(value["base_sha"]):
        raise ValueError("acceptance design base mismatch")
    for key in ("provider", "model"):
        if not isinstance(value[key], str) or not IDENTITY.fullmatch(value[key]):
            raise ValueError("invalid acceptance designer identity")
    elapsed = value["elapsed_seconds"]
    if type(elapsed) not in {float, int} or not math.isfinite(elapsed) or elapsed < 0:
        raise ValueError("invalid acceptance designer elapsed time")
    value["usage"] = normalized_usage(value["usage"])
    files = value["files"]
    if (
        not isinstance(files, dict)
        or len(files) > MAX_FILES
        or any(
            not TEST_FILE.fullmatch(name)
            or not isinstance(source, str)
            or not 0 < len(source.encode()) <= MAX_FILE_BYTES
            or "\0" in source
            for name, source in files.items()
        )
    ):
        raise ValueError("invalid acceptance test files")
    criteria = value["criteria"]
    expected = criteria_in(inputs["spec_text"])
    if not isinstance(criteria, list) or not expected or len(criteria) != len(expected):
        raise ValueError("acceptance criteria incomplete")
    allowed_ids = {f"AC-{index}" for index in range(1, len(expected) + 1)}
    contradicted = set()
    if not isinstance(value["contradictions"], list):
        raise ValueError("invalid acceptance contradictions")
    for row in value["contradictions"]:
        if (
            not isinstance(row, dict)
            or set(row) != {"ac_ids", "reason"}
            or not _reason(row["reason"])
        ):
            raise ValueError("invalid acceptance contradiction")
        ids = row["ac_ids"]
        if (
            not isinstance(ids, list)
            or len(ids) < MIN_CONTRADICTING_CRITERIA
            or len(set(ids)) != len(ids)
            or not set(ids) <= allowed_ids
        ):
            raise ValueError("invalid acceptance contradiction IDs")
        contradicted.update(ids)
    mapped = set()
    for index, (row, source) in enumerate(zip(criteria, expected, strict=True), 1):
        if not isinstance(row, dict) or set(row) - {"ac_id", "text", "test_ids", "reason"}:
            raise ValueError("invalid acceptance criterion")
        ac_id = f"AC-{index}"
        if row["ac_id"] != ac_id or row["text"] != source:
            raise ValueError("acceptance criterion ID or text mismatch")
        ids = row["test_ids"]
        if (
            not isinstance(ids, list)
            or len(ids) > MAX_TESTS
            or len(set(ids)) != len(ids)
            or any(
                not isinstance(node, str)
                or not NODE.fullmatch(node)
                or node.split("::", 1)[0] not in files
                for node in ids
            )
        ):
            raise ValueError("invalid acceptance node IDs")
        if ("reason" in row and not _reason(row["reason"])) or (
            not ids and ac_id not in contradicted and "reason" not in row
        ):
            raise ValueError("uncovered criterion has no reason")
        mapped.update(ids)
    if len(mapped) > MAX_TESTS or {node.split("::", 1)[0] for node in mapped} != set(files):
        raise ValueError("acceptance bundle has unmapped test files")
    return value


def bundle_identity(path: Path) -> str:
    files: dict[str, bytes] = {}
    for entry in path.iterdir():
        if entry.is_symlink() or not entry.is_file() or not TEST_FILE.fullmatch(entry.name):
            raise ValueError("invalid frozen acceptance file")
        if entry.stat().st_size > MAX_FILE_BYTES or len(files) >= MAX_FILES:
            raise ValueError("frozen acceptance suite too large")
        files[entry.name] = entry.read_bytes()
    return suite_digest(files)


# The runner reports pytest's call phase separately from collection, setup and teardown.
# Only the fixture's own explicitly unimplemented operations qualify as a starter error.
PYTEST_RUNNER = """
import contextlib, json, os, resource, sys
import pytest

resource.setrlimit(resource.RLIMIT_FSIZE, (512 * 1024, 512 * 1024))

reports = {}
messages = {
    'count_words is not implemented yet',
    'format_table is not implemented yet',
    'main is not implemented yet',
}

class Results:
    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item, call):
        result = (yield).get_result()
        outcome = result.outcome
        if getattr(result, 'wasxfail', None) is not None:
            outcome = 'skipped'
        elif result.when == 'call' and result.failed and call.excinfo:
            exc = call.excinfo.value
            if type(exc) is AssertionError or (
                type(exc) is NotImplementedError and str(exc) in messages
                and str(call.excinfo.traceback[-1].path) == '/work/wordfreq/cli.py'
            ):
                outcome = 'assertion_failed'
        reports.setdefault(item.nodeid, {})[result.when] = outcome

sys.path.insert(0, '/work')
# Give child Python processes the fixture even when they change directory.
os.environ['PYTHONPATH'] = '/work'
with (open(os.devnull, 'w') as quiet, contextlib.redirect_stdout(quiet),
      contextlib.redirect_stderr(quiet)):
    status = pytest.main(
        ['-c', '/dev/null', '--rootdir=/suite', '--noconftest', '-p', 'no:cacheprovider',
         '-p', 'no:terminal', *['/suite/' + node for node in sys.argv[1:]]],
        plugins=[Results()],
    )
print(json.dumps({'status': int(status), 'reports': reports}))
"""


def runner_outcomes(output: str, ids: list[str]) -> dict[str, str]:
    if len(output) > MAX_BYTES:
        raise ValueError("acceptance runner output too large")
    try:
        doc = json.loads(output, object_pairs_hook=_unique_keys)
        reports = doc["reports"]
        if (
            set(doc) != {"status", "reports"}
            or type(doc["status"]) is not int
            or (doc["status"] not in {0, 1} or set(reports) != set(ids))
        ):
            raise ValueError("acceptance runner did not complete all mapped tests")
        outcomes = {}
        for node, phases in reports.items():
            if phases == {"setup": "skipped", "teardown": "passed"}:
                outcomes[node] = "skipped"
            elif (
                set(phases) == {"setup", "call", "teardown"}
                and phases["setup"] == phases["teardown"] == "passed"
                and phases["call"] in {"passed", "failed", "assertion_failed", "skipped"}
            ):
                outcomes[node] = phases["call"]
            else:
                raise ValueError("acceptance test setup or teardown failed")
        failed = any(value in {"failed", "assertion_failed"} for value in outcomes.values())
        if doc["status"] != int(failed):
            raise ValueError("acceptance runner exit disagrees with results")
        return outcomes
    except (TypeError, KeyError, AttributeError, json.JSONDecodeError, RecursionError):
        raise ValueError("invalid acceptance runner result") from None


def verify_outcome(
    design: dict[str, Any],
    dispatch: dict[str, str],
    runner: dict[str, Any],
    criteria: list[dict[str, Any]],
) -> dict[str, Any]:
    for key, pattern in (
        ("spec_digest", DIGEST),
        ("base_sha", SHA),
        ("bundle_digest", DIGEST),
        ("merge_sha", SHA),
    ):
        binding = dispatch.get(key)
        actual = runner.get("tested_sha" if key == "merge_sha" else key)
        if not isinstance(binding, str) or not pattern.fullmatch(binding) or actual is None:
            raise ValueError(f"missing acceptance binding: {key}")
        if actual != binding or (key != "merge_sha" and design.get(key) != binding):
            raise ValueError(f"acceptance binding mismatch: {key}")
    outcomes = runner.get("outcomes")
    mapped = {node for row in criteria for node in row["test_ids"]}
    if (
        not isinstance(outcomes, dict)
        or set(outcomes) != mapped
        or any(
            value not in {"passed", "failed", "assertion_failed", "skipped"}
            for value in outcomes.values()
        )
    ):
        raise ValueError("acceptance runner outcomes are incomplete")
    traceability = []
    for row in criteria:
        tests = row["test_ids"]
        statuses = {outcomes[node] for node in tests}
        level = "VAL-1"
        if not tests:
            status, level = "not_run", "VAL-0"
            reason = row.get("reason") or "criterion implicated in a design contradiction"
        elif statuses & {"failed", "assertion_failed"}:
            status, reason = "failed", "one or more mapped tests failed"
        elif "skipped" in statuses:
            status, reason = "skipped", "one or more mapped tests skipped"
            if statuses == {"skipped"}:
                level = "VAL-0"
        else:
            status, reason = "passed", None
        traceability.append(
            {
                "ac_id": row["ac_id"],
                "ac_text": row["text"],
                "tests": tests,
                "val_level": level,
                "status": status,
                **({"reason": reason} if reason else {}),
            }
        )
    return {
        "traceability": traceability,
        "outcome_reasons": {
            node: "pytest skipped or marked the test xfail"
            for node, status in outcomes.items()
            if status == "skipped"
        },
    }
