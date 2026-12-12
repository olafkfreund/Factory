"""Guarded stage callables for the P1 and P5 campaign journeys.

The driver supplies service-specific operations. Unknown live routes are deliberately
left unbound rather than inferred from a similar portal's API.
"""

import functools
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Set as AbstractSet
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, Protocol, cast
from urllib.error import HTTPError
from urllib.parse import quote

from scripts.e2e import acceptance
from scripts.e2e.cost import (
    TF_TERMINAL,
    CumulativeUsage,
    PilotObservation,
    Resource,
    measured_cost,
    scoped_usage_cost,
)
from scripts.e2e.github import GitHub, is_commit_sha
from scripts.e2e.guard import Guard
from scripts.e2e.journey import Journey
from scripts.e2e.probes import verify
from scripts.e2e.services import (
    CFactoryReadUnavailableError,
    Services,
    aif_usage_observed,
    matches_task,
)
from scripts.e2e.surfaces.cli import CLI, CLI_ROOT
from scripts.e2e.surfaces.mcp import answer_question as mcp_answer_question, invoke

Stage = Callable[[float, Callable[..., object]], dict[str, Any]]
FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "e2e" / "fixtures"


def _p1_test_paths(paths: object) -> set[str] | None:
    if not isinstance(paths, list) or not paths:
        return None
    valid = set()
    for path in paths:
        if (
            not isinstance(path, str)
            or not path.startswith("tests/")
            or "\\" in path
            or "\0" in path
            or {"", ".", ".."}.intersection(path.split("/"))
            or path in valid
        ):
            return None
        filename = path.rsplit("/", 1)[-1]
        if not (fnmatchcase(filename, "test_*.py") or fnmatchcase(filename, "*_test.py")):
            return None
        valid.add(path)
    return valid


def p1_writeback_matches(
    github: GitHub, full_name: str, source: str, head: str, status: object
) -> bool:
    if not isinstance(status, dict) or status.get("status") != "triaged":
        return False
    writer = status.get("git_writer")
    if not (
        isinstance(writer, dict)
        and writer.get("ok") is True
        and writer.get("skipped") is False
        and writer.get("dry_run") is False
        and writer.get("commit_sha") == head
    ):
        return False
    paths = _p1_test_paths(writer.get("committed_paths"))
    if paths is None:
        return False

    commit = github.read_commit(full_name, head)
    if commit is None:
        return False
    parents = commit.get("parents")
    if not (
        isinstance(parents, list)
        and len(parents) == 1
        and isinstance(parents[0], dict)
        and parents[0].get("sha") == source
    ):
        return False
    files = commit["files"]
    return all(isinstance(row, dict) and row.get("status") == "added" for row in files) and (
        _p1_test_paths([row.get("filename") for row in files]) == paths
    )


class LiveOperations:
    def __init__(
        self,
        journey: Journey,
        guard: Guard,
        services: Services,
        github: GitHub,
        workspace: Path,
    ) -> None:
        self.journey = journey
        self.services = services
        self.github = github
        self.workspace = workspace
        self.cli = CLI(guard)
        self.projects: dict[str, str] = {}
        self.probes: dict[str, dict[str, Any]] = {}
        self.hidden_skip_reason: str | None = None
        self.designer: acceptance.Design | None = None
        self.fixture_pairs: dict[str, Any] = {}
        self.pilot: dict[str, Any] = {}
        self._design: dict[str, Any] | None = None
        self._bundle = workspace.parent / "acceptance-suite"
        self._merge_sha: str | None = None
        self._tf_sources: dict[str, str] = {}
        self._costs = CumulativeUsage()
        self._terminal_usage: set[str] = set()
        self._terminal_aif: set[str] = set()
        self._pending_tf: dict[str, str] = {}
        self._handoff_expected = False
        self._task_id: str | None = None
        self._correlation_key: str | None = None
        self._dispatch_pending = False
        self._tf_dispatch_pending = False
        self._registered_tf: set[str] = set()
        self._terminal_tf: set[str] = set()
        self._build_head: str | None = None
        self._build_finished = False

    def _surface(
        self,
        command: list[str],
        tool: str,
        arguments: dict[str, object],
        *,
        allow_rejected: bool = False,
    ) -> dict[str, Any]:
        if self.journey.surface == "cli":
            return self.cli.execute(command, cwd=self.workspace, allow_rejected=allow_rejected)
        return invoke(tool, arguments, cwd=self.workspace, allow_rejected=allow_rejected)

    def create_repo(self, name: str) -> dict[str, Any]:
        return self.github.create_repo(name)

    def set_topics(self, full_name: str, topics: list[str]) -> object:
        return self.github.set_topics(full_name, topics)

    def push_starter(self, project: str, full_name: str) -> None:
        fixture = FIXTURES / project
        self.github.push_starter(fixture / "starter", fixture / "triple", full_name, self.workspace)

    def protect_main(self, full_name: str) -> object:
        return self.github.protect_main(full_name)

    def create_issue(self, full_name: str, title: str) -> dict[str, Any]:
        return self.github.create_issue(full_name, title)

    def create_card(self, full_name: str, card_key: str, issue_number: int) -> dict[str, Any]:
        return self.services.create_card(card_key, full_name, issue_number)

    def register_cf_repository(self, full_name: str, aif_project_id: str) -> dict[str, Any]:
        return self.services.register_cf_repository(full_name, aif_project_id)

    def enable_pr_endgame(self, aif_project_id: str) -> object:
        return self.services.enable_pr_endgame(aif_project_id)

    def onboard(self, service: str, full_name: str, _surface: str) -> dict[str, Any]:
        url = f"https://github.com/{full_name}.git"
        registry = self.cli.guard.registry
        repo = next(
            row
            for row in registry.active()
            if row["kind"] == "repo" and row["full_name"] == full_name
        )
        registry.append(
            "resource_intent", full_name, repo["id"], service=service, target_kind="project"
        )
        output = self._surface(
            ["project", "add", service, url],
            "factory_project_add",
            {"portal": service, "git_url": url},
        )
        row = output.get("result", output)
        if not isinstance(row, dict) or not row.get("id"):
            raise RuntimeError(f"{service} project add returned no ID")
        identity = str(row["id"])
        self.projects[service] = identity
        registry.append("project", identity, repo["id"], service=service, unverified=True)
        return self.services.read_resource(service, "project", identity) or {}

    def submit(self, project: str, _full_name: str, _surface: str) -> dict[str, Any]:
        slug = next((self.workspace / "plan").glob("*.md")).stem
        output = self._surface(
            ["submit", slug, "--project", self.projects["pfactory"]],
            "factory_submit",
            {"slug": slug, "project_id": self.projects["pfactory"], "dry_run": False},
            allow_rejected=project == "P5",
        )
        session_id = str(output.get("session_id") or "").removeprefix("pf:")
        task_id = str(output.get("aifactory_task_id") or "").removeprefix("af:")
        return {
            "session_id": session_id,
            "task_id": task_id,
            "correlation_key": output.get("correlation_key"),
            "outcome": output.get("outcome", "ok"),
        }

    def _approved_payload(self, full_name: str) -> dict[str, Any]:
        # PF mcp_stdio/router.py:559-567,598-608,719-748.
        sys.path.insert(0, str(CLI_ROOT))
        from factory_cli.gitartifacts import verify_and_load_artifacts  # noqa: PLC0415

        slug = next((self.workspace / "plan").glob("*.md")).stem
        artifacts = [item.to_payload() for item in verify_and_load_artifacts(self.workspace, slug)]
        git = shutil.which("git")
        if git is None:
            raise RuntimeError("git unavailable")
        head = subprocess.run(  # noqa: S603
            [git, "rev-parse", "HEAD"],
            cwd=self.workspace,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        return {
            "slug": slug,
            "provider": "github",
            "repo": full_name,
            "base_ref": "main",
            "branch": "main",
            "head_sha": head,
            "project_id": self.projects["pfactory"],
            "artifacts": artifacts,
        }

    def probe_c(self, full_name: str) -> dict[str, Any]:
        # PF mcp_stdio/router.py:741-748 verifies the original blob SHA.
        payload = self._approved_payload(full_name)
        payload["artifacts"][0]["content"] += "\n"
        outcome = self.services.probe_request(
            "pfactory",
            "POST",
            "/api/mcp-stdio/plan/sessions/ingest-approved",
            payload,
        )
        body = outcome["body"]
        created = body.get("session_id")
        if created:
            project = self.cli.guard.registry.find("pfactory", "project", self.projects["pfactory"])
            if project is None:
                raise RuntimeError("PFactory project missing from registry")
            self.cli.guard.registry.append(
                "session",
                str(created),
                project["repo_node_id"],
                service="pfactory",
                unverified=True,
            )
        contract = body.get("contract_result") or {}
        task_id = str(
            body.get("aifactory_task_id")
            or body.get("task_id")
            or (contract.get("correlation") or {}).get("task_id")
            or ""
        ).removeprefix("af:")
        if task_id:
            project = self.cli.guard.registry.find(
                "aifactory", "project", self.projects["aifactory"]
            )
            if project is None:
                raise RuntimeError("AIFactory project missing from registry")
            self.cli.guard.registry.append(
                "task", task_id, project["repo_node_id"], service="aifactory", unverified=True
            )
            self.cli.guard.mutate("aifactory", "task", task_id, lambda: self.services.stop(task_id))
            if self.services.stop_status(task_id).get("status") != "stopped":
                raise RuntimeError("probe c dispatched task stop unconfirmed")
        if created:
            project = self.cli.guard.registry.find("pfactory", "project", self.projects["pfactory"])
            if project is None:
                raise RuntimeError("PFactory project missing from registry")
            self.cli.guard.create_resource(
                "session",
                "pfactory",
                project["repo_node_id"],
                lambda: self.read_resource("pfactory", "session", str(created)),
            )
        result = {"status": outcome["status"], "reason": outcome["reason"]}
        self.probes["c"] = result
        verify("c", **result)
        return result

    def probe_e(self, full_name: str) -> dict[str, Any]:
        # PF mcp_stdio/router.py:750-777 returns deduped for replay.
        before = self.services.task_ids(self.projects["aifactory"])
        outcome = self.services.probe_request(
            "pfactory",
            "POST",
            "/api/mcp-stdio/plan/sessions/ingest-approved",
            self._approved_payload(full_name),
        )
        after = self.services.task_ids(self.projects["aifactory"])
        for identity in after - before:
            repo = self.cli.guard.registry.find("aifactory", "project", self.projects["aifactory"])
            if repo is None:
                raise RuntimeError("AIFactory project missing from registry")

            def read_task(identity: str = identity) -> dict[str, Any]:
                return self.read_resource("aifactory", "task", identity)

            self.cli.guard.create_resource(
                "task",
                "aifactory",
                repo["repo_node_id"],
                read_task,
            )
        result = {
            "status": outcome["status"],
            "reason": "deduplicated" if outcome["body"].get("deduped") else outcome["reason"],
            "before": len(before),
            "after": len(after),
        }
        self.probes["e"] = result
        verify("e", **result)
        return result

    def task(self, identity: str) -> dict[str, Any]:
        detail = self.services.read_resource("aifactory", "task", identity) or {}
        execution = self.services.task_status(identity)
        if self.journey.arm:
            entry = self.cli.guard.registry.find("aifactory", "task", identity)
            if (
                entry
                and detail.get("id") == identity
                and detail.get("repo_node_id") == entry["repo_node_id"]
                and execution.get("is_running") is False
                and execution.get("queued") is False
                and detail.get("status")
                in {
                    "done",
                    "human_review",
                    "failed",
                    "cancelled",
                    "stopped",
                    "completed",
                    "needs_you",
                }
            ):
                self._terminal_aif.add(identity)
        if not execution.get("is_running") and not execution.get("queued"):
            if (
                self.journey.arm
                and self.journey.project == "P5"
                and self.services.contradiction("S3", detail)
            ):
                return {**detail, "status": "needs_you"}
            if (
                detail.get("status") == "human_review"
                and detail.get("reviewReason") == "needs_input"
            ):
                # A pause needs positive proof of idleness; a missing status is not proof.
                if execution.get("is_running") is False and execution.get("queued") is False:
                    return {**detail, "status": "needs_input"}
                return detail
            if detail.get("status") in {"done", "human_review"}:
                return {**detail, "status": "completed"}
            if detail.get("status") == "backlog":
                return {**detail, "status": "cancelled"}
        return detail

    def create_question_task(self, project: str, project_id: str) -> dict[str, Any]:
        spec = next((self.workspace / "spec").glob("*.md")).read_text(encoding="utf-8")
        if project == "P1":
            spec += (
                "\n## External feed decision\n"
                "The upstream feed needs an owner supplied identifier for its example. "
                "The repository cannot determine this identifier. Before coding, ask "
                "the owner with ask_human for a free-text identifier, without choices. "
                "Use the exact answer in the final task notes.\n"
            )
        created = self.services.create_question_task(project_id, f"E2E {project} question", spec)
        if not created.get("id"):
            raise RuntimeError("AIFactory question task returned no ID")
        return created

    def start_task(self, task_id: str) -> dict[str, Any]:
        return self.services.start_task(task_id)

    def questions(self, task_id: str) -> list[dict[str, Any]]:
        return self.services.questions(task_id)

    def answer_question(self, task_id: str, qid: str, answer: str) -> dict[str, Any]:
        question = next((q for q in self.questions(task_id) if q.get("id") == qid), None)
        if (
            question is None
            or question.get("task_id") != task_id
            or question.get("needs_approval") is not False
        ):
            raise AssertionError("approval question requires the human portal")
        return mcp_answer_question(task_id, qid, answer, cwd=self.workspace)

    def merger_tick(self) -> dict[str, Any]:
        return self.services.merger_tick()

    def branch_commit(self, full_name: str, branch: str) -> dict[str, Any]:
        return self.github.branch_commit(full_name, branch)

    def pull_requests(self, full_name: str) -> list[dict[str, Any]]:
        return self.github.pull_requests(full_name)

    def task_logs(self, task_id: str) -> dict[str, Any]:
        return self.services.task_logs(task_id)

    def tf_task_ids(self, project_id: str) -> set[str]:
        return {str(row.get("spec_id") or "") for row in self.services.tf_runs(project_id)}

    def pull_request(self, full_name: str, _task_id: str) -> dict[str, Any]:
        return self.github.pull_request(full_name)

    def checks_green(self, full_name: str, sha: str) -> bool:
        runs = self.github.check_runs(full_name, sha).get("check_runs", [])
        return any(
            row.get("name") == "tests"
            and row.get("conclusion") == "success"
            and row.get("head_sha") == sha
            for row in runs
        )

    def test(
        self, full_name: str, sha: str, _surface: str, correlation_key: str | None = None
    ) -> dict[str, Any]:
        self.github.fetch_commit(full_name, sha, self.workspace)
        slug = next((self.workspace / "spec").glob("*.md")).name
        command = [
            "test",
            "--project",
            self.projects["tfactory"],
            "--criteria",
            f"spec/{slug}",
            "--branch",
            sha,
        ]
        arguments: dict[str, Any] = {
            "project_id": self.projects["tfactory"],
            "criteria": f"spec/{slug}",
            "branch": sha,
        }
        if correlation_key is not None:
            command.extend(["--correlation-key", correlation_key])
            arguments["correlation_key"] = correlation_key
        output = self._surface(command, "factory_test", arguments)
        identity = str(output.get("tf_id") or "").removeprefix("tf:").replace("/", ":", 1)
        if not identity:
            raise RuntimeError("factory test returned no TF spec")
        # Evidence for S5 triage: which TF spec and source SHA the CLI reported (#3937).
        print(  # noqa: T201
            f"factory test: tf_id={identity} source_sha={output.get('tfactory_source_sha')}",
            file=sys.stderr,
        )
        return {"spec_id": identity, "verdict_sha": output.get("tfactory_source_sha")}

    def verdict(self, identity: str) -> dict[str, Any] | None:
        return self.services.verdict(identity)

    def pilot_submit(self, project: str, full_name: str, surface: str) -> dict[str, Any]:
        pinned = (self.pilot.get("fixture") or {}).get("base_sha")
        if pinned and acceptance.clean_revision(self.workspace) != pinned:
            raise RuntimeError("starter checkout changed before acceptance dispatch")
        self._dispatch_pending = True
        result = self.submit(project, full_name, surface)
        task_id = result.get("task_id")
        if task_id and str(task_id).partition(":")[0] != self.projects["aifactory"]:
            raise RuntimeError("AIF dispatch returned a task outside the scoped project")
        self._task_id = task_id or None
        self._correlation_key = (
            str(result["correlation_key"]) if task_id and result.get("correlation_key") else None
        )
        return result

    def pilot_test(self, full_name: str, sha: str, surface: str, key: str | None) -> dict[str, Any]:
        self._tf_dispatch_pending = True
        result = self.test(full_name, sha, surface, key)
        self._pending_tf[result["spec_id"]] = sha
        self.pilot["post_merge_spec"] = result["spec_id"]
        return result

    def pre_emit_stop(self, full_name: str) -> dict[str, Any] | None:
        session = self.services.rejected_session(full_name)
        if session is None:
            return None
        self.pilot["design"] = {
            "status": "not_run",
            "reason": "PFactory contradiction already confirmed",
        }
        return {"session_id": session["id"], "outcome": "rejected"}

    def _recover_aif_dispatch(self, active: set[Resource]) -> None:
        # A lost CLI response can still leave the task visible in this fresh project.
        project = self.projects.get("aifactory")
        if not project:
            return
        guard = self.cli.guard
        owned = guard.registry.find("aifactory", "project", project)
        if owned is None:
            return
        ids = self.services.task_ids(project, strict=True)
        recovered = set()
        for identity in sorted(ids):
            if identity.partition(":")[0] != project:
                continue
            resource = self.read_resource("aifactory", "task", identity)
            if (
                resource.get("id") == identity
                and resource.get("repo_node_id") == owned["repo_node_id"]
            ):

                def read_task(resource: dict[str, Any] = resource) -> dict[str, Any]:
                    return resource

                guard.create_resource("task", "aifactory", owned["repo_node_id"], read_task)
                active.add(("aifactory", "task", identity))
                recovered.add(identity)
        if len(recovered) == 1 and recovered == ids:
            self._task_id = recovered.pop()
            self._dispatch_pending = False

    def _aif_source(self, active: set[Resource], current: dict[str, float]) -> None:
        if self._dispatch_pending and self._task_id is None:
            self._recover_aif_dispatch(active)
        registry = self.cli.guard.registry
        identity = self._task_id
        if identity is None:
            return
        project = self.projects.get("aifactory")
        owner = registry.find("aifactory", "project", project) if project else None
        entry = registry.find("aifactory", "task", identity)
        if (
            entry is None
            or owner is None
            or identity.partition(":")[0] != project
            or entry["repo_node_id"] != owner["repo_node_id"]
        ):
            self._dispatch_pending = True
            return
        resource = ("aifactory", "task", identity)
        if identity in self._terminal_aif:
            active.discard(resource)
        else:
            active.add(resource)
        if entry.get("unverified"):
            self._dispatch_pending = True
            detail = self.read_resource("aifactory", "task", identity)
            if detail.get("id") != identity or detail.get("repo_node_id") != entry["repo_node_id"]:
                return
        self._dispatch_pending = False
        source_key = f"aifactory:{identity}"
        if source_key in self._terminal_usage:
            return
        try:
            usage = self.services.usage(identity)
        except (OSError, RuntimeError):
            return
        if (
            isinstance(usage, dict)
            and usage.get("task_id", identity) == identity
            and usage.get("project_id", project) == project
            and aif_usage_observed(usage)
        ):
            current[source_key] = usage["totalCostUsd"]
            self.pilot["aif_usage"] = usage
            if identity in self._terminal_aif:
                self._terminal_usage.add(source_key)

    def monitor(  # noqa: PLR0912, PLR0915
        self, active: set[Resource], *, read_workitem: bool = True
    ) -> PilotObservation:
        current: dict[str, float] = {}
        unresolved = False
        for observe in (self._aif_source, self._discover_tf):
            try:
                unresolved = bool(observe(active, current)) or unresolved
            except (OSError, RuntimeError):
                unresolved = True

        session_id = self.pilot.get("session_id")
        resources: dict[str, set[str]] = {
            "pfactory": {session_id} if isinstance(session_id, str) and session_id else set(),
            "aifactory": {self._task_id} if self._task_id else set(),
            "tfactory": self._registered_tf,
        }
        required = {
            f"{service}:{identity}" for service, ids in resources.items() for identity in ids
        }
        design = self.pilot.get("design") or {}
        if design.get("status") == "completed" or design.get("billing_mode") == "metered":
            required.add("design")
            if design.get("billing_mode") == "subscription":
                tokens = (design.get("usage") or {}).get("total_tokens")
                if type(tokens) is int and tokens >= 0:
                    self._terminal_usage.add("design")
            else:
                cost = (
                    measured_cost(design.get("usage"))
                    if design.get("billing_mode") == "metered"
                    else scoped_usage_cost(design.get("usage"))
                )
                if cost is not None:
                    current["design"] = cost
                    self._terminal_usage.add("design")
        pf_usage = self.pilot.get("pf_usage")
        # The terminal PFactory accumulator reports zero for deterministic planning.
        pf_cost = (
            measured_cost(pf_usage)
            if self.pilot.get("pf_terminal") is True
            else scoped_usage_cost(pf_usage)
        )
        if pf_cost is not None:
            for identity in resources["pfactory"]:
                source_key = f"pfactory:{identity}"
                current[source_key] = pf_cost
                self._terminal_usage.add(source_key)
        self._costs.observe(current)
        relay: dict[str, float] = {}
        item = None
        read_error = None
        status = "not_requested"
        if read_workitem and self._task_id and not self._correlation_key:
            status = "missing"
        if read_workitem and self._correlation_key:
            try:
                item = self.services.workitem(self._correlation_key, paired=True)
                status = "missing" if item is None else "available"
                if item is not None:
                    if item.get("correlation_key") != self._correlation_key:
                        raise RuntimeError("cfactory observation correlation key mismatch")
                    for service, ids in resources.items():
                        if service == "aifactory" and self._dispatch_pending:
                            continue
                        project = self.projects.get(service)
                        registry = self.cli.guard.registry
                        owner = registry.find(service, "project", project) if project else None
                        for identity in ids:
                            usage = self.observed_usage(
                                item,
                                service,
                                {identity},
                                repo_node_id=(owner or {}).get("repo_node_id"),
                            )
                            if (amount := usage.get("cost_usd")) is not None:
                                relay[f"{service}:{identity}"] = amount
                    self.pilot["workitem_observed"] = item
            except CFactoryReadUnavailableError:
                status = "unavailable"
            except RuntimeError as exc:
                status, item, read_error = "error", None, exc
        self._costs.observe(relay)
        unresolved |= self._dispatch_pending or self._tf_dispatch_pending
        unresolved |= bool(self._task_id and not self._correlation_key)
        complete = required <= current.keys() | self._terminal_usage | relay.keys()
        complete = complete and not unresolved
        if read_workitem:
            self.pilot["workitem_status"] = status
        self.pilot["usage_incomplete"] = not complete
        if self._costs.costs:
            self.pilot["measured_subtotal_usd"] = self._costs.total
        return PilotObservation(
            self._costs.costs.copy(), unresolved, complete, status, item, read_error
        )

    def observed_usage(
        self,
        item: dict[str, Any],
        service: str,
        ids: AbstractSet[str | None],
        *,
        repo_node_id: str | None = None,
    ) -> dict[str, Any]:
        def scoped(row: dict[str, Any], identity: str) -> bool:
            project = self.projects.get(service)
            if project is None and service in {"aifactory", "tfactory"}:
                project = identity.partition(":")[0]
            sha = self._tf_sources.get(identity) if service == "tfactory" else None
            return (
                matches_task(row.get("task_id"), identity, service)
                and (project is None or row.get("project_id") in (None, project))
                and (repo_node_id is None or row.get("repo_node_id") in (None, repo_node_id))
                and (sha is None or row.get("source_sha") in (None, sha))
            )

        totals: dict[str, Any] = {}
        state = item.get(service) or {}
        for identity in ids:
            if identity is None:
                continue
            snapshots = [
                event.get("usage") or {}
                for event in item.get("timeline", [])
                if event.get("correlation_key") == self._correlation_key
                and event.get("service") == service
                and event.get("phase") not in {"worker", "worker_progress", "progress"}
                and event.get("worker") is None
                and scoped(event, identity)
            ]
            if scoped(state, identity):
                snapshots.append(state.get("usage") or {})
            for field in ("cost_usd", "total_tokens"):
                amounts = [
                    value
                    for sample in snapshots
                    if isinstance(sample, dict)
                    and (type(value := sample.get(field)) is int or type(value) is float)
                    and 0 <= value < float("inf")
                    and (field != "cost_usd" or scoped_usage_cost(sample) is not None)
                ]
                if amounts:
                    totals[field] = totals.get(field, 0) + max(amounts)
        return totals

    def _discover_tf(  # noqa: PLR0912, PLR0915
        self, active: set[Resource], current: dict[str, float]
    ) -> bool:
        project = self.projects.get("tfactory")
        if not project or not (self._task_id or self._tf_dispatch_pending):
            return False
        guard = self.cli.guard
        project_entry = guard.registry.find("tfactory", "project", project)
        if project_entry is None:
            return True
        node = project_entry["repo_node_id"]
        repo = guard.registry.find("github", "repo", node)
        if repo is None:
            return True
        rows = self.services.tf_runs(project)
        unknown = False
        for summary in rows:
            spec = str(summary.get("spec_id") or "")
            identity = f"{project}:{spec}"
            if not spec:
                unknown = True
                continue
            source_key = f"tfactory:{identity}"
            if source_key in self._terminal_usage:
                continue
            expected = self._tf_sources.get(identity) or self._pending_tf.get(identity)
            try:
                detail = self.read_resource("tfactory", "spec", identity)
            except (OSError, RuntimeError):
                unknown = True
                continue
            if (
                expected is None
                and self._tf_dispatch_pending
                and not self._pending_tf
                and self._merge_sha
                and detail.get("source_sha") == self._merge_sha
                and self._correlation_key
                and summary.get("correlation_key") == self._correlation_key
            ):
                expected = self._merge_sha
                self._pending_tf[identity] = expected
                self.pilot["post_merge_spec"] = identity
            handoff = expected is None
            if handoff:
                key = summary.get("correlation_key")
                if (
                    not self._correlation_key
                    or key != self._correlation_key
                    or not self._task_id
                    or self._task_id.partition(":")[2] != spec
                ):
                    unknown = True
                    continue
                if self._build_head is None:
                    pulls = self.github.pull_requests(repo["full_name"])
                    if len(pulls) == 1:
                        head = pulls[0].get("head") or {}
                        if (head.get("repo") or {}).get("full_name") == repo["full_name"]:
                            self._build_head = head.get("sha")
                    elif not pulls:
                        try:
                            ref = self.github.request(
                                "GET",
                                f"/repos/{repo['full_name']}/git/ref/heads/aifactory/"
                                f"{quote(spec, safe='')}",
                            )
                        except HTTPError as exc:
                            if exc.code != 404:  # noqa: PLR2004 - GitHub branch may not exist yet.
                                raise
                        else:
                            if ref.get("ref") == f"refs/heads/aifactory/{spec}":
                                self._build_head = (ref.get("object") or {}).get("sha")
                expected = self._build_head
            if (
                detail.get("id") != identity
                or detail.get("project_id") != project
                or detail.get("spec_id", spec) != spec
                or detail.get("repo_node_id") != node
                or not self._correlation_key
                or summary.get("correlation_key") != self._correlation_key
                or not is_commit_sha(expected)
            ):
                unknown = True
                continue
            source = detail.get("source_sha")
            if source != expected:
                if (
                    not handoff
                    or self.journey.project != "P1"
                    or not is_commit_sha(source)
                    or not p1_writeback_matches(
                        self.github, repo["full_name"], source, expected, detail.get("status_json")
                    )
                ):
                    unknown = True
                    continue
                expected = source
            if identity not in self._registered_tf:

                def read_spec(detail: dict[str, Any] = detail) -> dict[str, Any]:
                    return detail

                guard.create_resource("spec", "tfactory", node, read_spec)
                self._registered_tf.add(identity)
                self._tf_sources[identity] = expected
                if identity in self._pending_tf:
                    self._pending_tf.pop(identity)
                    self._tf_dispatch_pending = bool(self._pending_tf)
                if handoff:
                    self.pilot["handoff_spec"] = identity
            resource = ("tfactory", "spec", identity)
            status = detail.get("status_json")
            status = status if isinstance(status, dict) else {}
            state = status.get("status")
            terminal = isinstance(state, str) and state in TF_TERMINAL
            cost = scoped_usage_cost(status.get("usage"))
            if cost is not None and (terminal or identity not in self._terminal_tf):
                current[source_key] = cost
            if terminal:
                self._terminal_tf.add(identity)
                active.discard(resource)
                if cost is not None:
                    self._terminal_usage.add(source_key)
            elif identity not in self._terminal_tf:
                active.add(resource)
        return unknown or (self._build_finished and not self.pilot.get("handoff_spec"))

    def tf_stop(self, identity: str) -> object:
        sha, node = self._tf_scope(identity)
        return self.services.tf_stop(identity, sha, node)

    def tf_stop_status(self, identity: str) -> dict[str, Any]:
        sha, node = self._tf_scope(identity)
        return self.services.tf_stop_status(identity, sha, node)

    def _tf_scope(self, identity: str) -> tuple[str, str]:
        entry = self.cli.guard.registry.find("tfactory", "spec", identity)
        if entry is None:
            raise RuntimeError("TFactory stop target is not registered")
        return self._tf_sources[identity], entry["repo_node_id"]

    def pin_fixture(self) -> dict[str, Any]:
        pins, inputs = acceptance.fixture_inputs(self.workspace)
        paired = {key: value for key, value in pins.items() if key != "base_sha"}
        if self.fixture_pairs.setdefault(self.journey.project, paired) != paired:
            raise ValueError("paired acceptance fixture inputs differ")
        self.pilot["fixture"] = pins
        self._design_inputs = inputs
        return pins

    def design(self, deadline: float, allowance: float) -> None:
        if self.designer is None:
            raise RuntimeError("pinned TFactory designer unavailable")
        if type(allowance) not in (float, int) or not 0 < allowance <= 1:
            raise ValueError("metered design budget unavailable")
        self.pilot["design"] = {"status": "failed", "billing_mode": "metered"}
        started = time.monotonic()
        try:
            design = self.designer.invoke(
                {**self._design_inputs, "max_budget_usd": allowance}, max(0, deadline - started)
            )
        except acceptance.InvalidDesignBundleError as exc:
            if exc.cost_usd is not None:
                self.pilot["design"]["usage"] = {"cost_usd": exc.cost_usd}
            raise
        finally:
            self.pilot["design"]["wall_seconds"] = time.monotonic() - started
        self.pilot["design"]["usage"] = design["usage"]
        cost = measured_cost(design["usage"])
        if cost is None:
            raise ValueError("metered design has no measured cost")
        if cost > allowance:
            raise ValueError("metered design exceeded its budget reservation")
        sources = {name: source.encode() for name, source in design.pop("files").items()}
        self._bundle.mkdir(mode=0o700)
        for name, source in sources.items():
            path = self._bundle / name
            path.write_bytes(source)
            path.chmod(0o400)
        self._design = design
        self.pilot["design"].update(
            {
                "status": "completed",
                "base_sha": design["base_sha"],
                "spec_digest": self.pilot["fixture"]["artifact_digests"]["spec"],
                "bundle_digest": acceptance.suite_digest(sources),
                "provider": design["provider"],
                "model": design["model"],
                "elapsed_seconds": design["elapsed_seconds"],
                "usage": design["usage"],
                "contradictions": [
                    {"ac_ids": row["ac_ids"], "reason": row["reason"]}
                    for row in design["contradictions"]
                ],
                "criteria": [
                    {"ac_id": row["ac_id"], "tests": row["test_ids"], "reason": row.get("reason")}
                    for row in design["criteria"]
                ],
            }
        )

    def bind_merge(self, sha: str) -> None:
        if not acceptance.SHA.fullmatch(sha):
            raise ValueError("invalid independent merge SHA")
        self._merge_sha = sha
        if self._design is not None:
            frozen = self.pilot["design"]
            self.pilot["dispatch"] = {
                **{key: frozen[key] for key in ("spec_digest", "base_sha", "bundle_digest")},
                "merge_sha": sha,
            }

    def run_acceptance(self, full_name: str, sha: str, deadline: float) -> None:
        verification: dict[str, Any] = {"status": "not_run"}
        self.pilot["verification"] = verification
        if self._design is None:
            verification["reason"] = "independent design unavailable"
            return
        if self._merge_sha != sha:
            raise ValueError("acceptance merge SHA differs from S4 readback")
        started = time.monotonic()
        ids = sorted({node for row in self._design["criteria"] for node in row["test_ids"]})
        dispatch = self.pilot["dispatch"]
        project = self.journey.project
        fixture = FIXTURES / project
        try:
            if acceptance.bundle_identity(self._bundle) != dispatch["bundle_digest"]:
                raise ValueError("acceptance binding mismatch: bundle_digest")
            with tempfile.TemporaryDirectory(prefix="factory-e2e-acceptance-") as isolated:
                root = Path(isolated)
                controls: dict[str, dict[str, str]] = {}
                self.pilot["controls"] = controls
                if project == "P1" and ids:
                    for name in ("starter", "reference"):
                        work = root / name
                        acceptance.snapshot(self.workspace, dispatch["base_sha"], work)
                        if name == "reference":
                            shutil.copytree(fixture / "reference", work, dirs_exist_ok=True)
                        outcomes = self._acceptance_tests(work, ids, deadline)
                        controls[name] = outcomes
                    if set(controls["starter"].values()) != {"assertion_failed"} or set(
                        controls["reference"].values()
                    ) != {"passed"}:
                        raise ValueError("acceptance starter/reference controls failed")
                self.github.fetch_commit(full_name, sha, self.workspace)
                work = root / "candidate"
                actual = acceptance.snapshot(self.workspace, sha, work)
                spec = next((work / "spec").glob("*.md"))
                runner: dict[str, Any] = {
                    "tested_sha": actual,
                    "spec_digest": acceptance.digest(spec.read_bytes()),
                    "base_sha": acceptance.git(
                        self.workspace, "rev-parse", "--verify", dispatch["base_sha"]
                    )
                    .decode()
                    .strip(),
                    "bundle_digest": acceptance.bundle_identity(self._bundle),
                }
                if runner["spec_digest"] != dispatch["spec_digest"]:
                    raise ValueError("acceptance binding mismatch: spec_digest")
                # Reject a changed bundle even if no test would have been run.
                if runner["bundle_digest"] != dispatch["bundle_digest"]:
                    raise ValueError("acceptance binding mismatch: bundle_digest")
                runner["outcomes"] = self._acceptance_tests(work, ids, deadline) if ids else {}
                verification.update(
                    acceptance.verify_outcome(
                        self.pilot["design"], dispatch, runner, self._design["criteria"]
                    )
                )
                verification.update(
                    runner,
                    status="completed" if ids else "not_run",
                    **({} if ids else {"reason": "bundle has no mapped tests"}),
                )
        except (ValueError, OSError, RuntimeError, subprocess.SubprocessError, StopIteration):
            verification.update(
                status="invalid", reason="acceptance controls or runner binding failed"
            )
            raise
        finally:
            verification["elapsed_seconds"] = time.monotonic() - started

    def _acceptance_tests(self, work: Path, ids: list[str], deadline: float) -> dict[str, str]:
        tools = self._sandbox_tools()
        if tools is None:
            raise RuntimeError("acceptance sandbox unavailable")
        wait = deadline - time.monotonic()
        if wait <= 0:
            raise TimeoutError("acceptance verification deadline reached")
        with tempfile.TemporaryFile() as output:
            result = self._sandbox(
                *tools,
                work,
                self._bundle,
                acceptance.PYTEST_RUNNER,
                ids,
                readonly=True,
                timeout=wait,
                output=output,
            )
            output.seek(0)
            try:
                payload = output.read(acceptance.MAX_BYTES + 1).decode()
            except UnicodeError:
                raise ValueError("invalid acceptance runner output") from None
        if result.returncode:
            raise ValueError("isolated acceptance runner failed")
        return acceptance.runner_outcomes(payload, ids)

    def _sandbox_tools(self) -> tuple[str, str] | None:
        bwrap = shutil.which("bwrap")
        python = shutil.which("python3")
        if not bwrap or not python:
            self.hidden_skip_reason = (
                "bubblewrap unavailable" if not bwrap else "sandbox interpreter unavailable"
            )
            return None
        return bwrap, python

    def hidden(
        self, project: str, full_name: str, sha: str, *, timeout: float | None = None
    ) -> bool:
        tools = self._sandbox_tools()
        if tools is None:
            return False
        self.github.fetch_commit(full_name, sha, self.workspace)
        if not self.journey.arm:
            git = shutil.which("git")
            if git is None:
                raise RuntimeError("git unavailable")
            subprocess.run(  # noqa: S603
                [git, "checkout", "--detach", sha],
                cwd=self.workspace,
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        suite = FIXTURES.parent / "hidden" / project
        with tempfile.TemporaryDirectory(prefix="factory-e2e-hidden-") as isolated:
            root = Path(isolated)
            hidden = root / "suite"
            shutil.copytree(suite, hidden)
            work = self.workspace
            script = "sys.exit(pytest.main(['/suite', '-q', '-p', 'no:cacheprovider']))"
            if self.journey.arm:
                work = root / "candidate"
                acceptance.snapshot(self.workspace, sha, work)
                script = (
                    "sys.path.insert(0, '/work'); "
                    "sys.exit(pytest.main(['/suite', '-q', '-c', '/dev/null', '--noconftest', "
                    "'-p', 'no:cacheprovider']))"
                )
            result = self._sandbox(
                *tools,
                work,
                hidden,
                script,
                readonly=bool(self.journey.arm),
                timeout=timeout,
            )
        return result.returncode == 0

    @staticmethod
    def _sandbox(  # noqa: PLR0913
        bwrap: str,
        python: str,
        work: Path,
        suite: Path,
        script: str,
        args: list[str] | None = None,
        *,
        readonly: bool = False,
        timeout: float | None = None,
        output: Any = None,
    ) -> subprocess.CompletedProcess[Any]:
        return subprocess.run(  # noqa: S603
            [
                bwrap,
                "--unshare-all",
                "--die-with-parent",
                "--clearenv",
                "--ro-bind",
                "/nix/store",
                "/nix/store",
                "--ro-bind" if readonly else "--bind",
                str(work),
                "/work",
                "--ro-bind",
                str(suite),
                "/suite",
                "--tmpfs",
                "/tmp",  # noqa: S108 - private sandbox tmpfs
                "--tmpfs",
                "/home",
                "--dir",
                "/home/sandbox",
                "--dev",
                "/dev",
                "--proc",
                "/proc",
                "--chdir",
                "/work",
                "--setenv",
                "HOME",
                "/home/sandbox",
                "--setenv",
                "PYTEST_DISABLE_PLUGIN_AUTOLOAD",
                "1",
                "--setenv",
                "PYTHONDONTWRITEBYTECODE",
                "1",
                Path(python).resolve().as_posix(),
                *(["-P"] if readonly else []),
                "-c",
                (
                    "import glob, sys; "
                    "v = f'{sys.version_info.major}.{sys.version_info.minor}'; "
                    "sys.path.extend(glob.glob("
                    "f'/nix/store/*-python{v}-*/lib/python{v}/site-packages')); "
                    "import pytest; " + script
                ),
                *(args or []),
            ],
            cwd=work,
            env={"PATH": "/nix/store", "PYTHONDONTWRITEBYTECODE": "1"},
            check=False,
            stdout=output if output is not None else subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
        )

    def timeline(self, card_key: str) -> dict[str, Any]:
        return self.services.timeline(card_key) or {}

    def read_resource(self, service: str, kind: str, identity: str) -> dict[str, Any]:
        return self.services.read_resource(service, kind, identity) or {}


class Operations(Protocol):
    def create_repo(self, name: str) -> dict[str, Any]: ...
    def set_topics(self, full_name: str, topics: list[str]) -> object: ...
    def push_starter(self, project: str, full_name: str) -> object: ...
    def protect_main(self, full_name: str) -> object: ...
    def create_issue(self, full_name: str, title: str) -> dict[str, Any]: ...
    def create_card(self, full_name: str, card_key: str, issue_number: int) -> dict[str, Any]: ...
    def register_cf_repository(self, full_name: str, aif_project_id: str) -> dict[str, Any]: ...
    def enable_pr_endgame(self, aif_project_id: str) -> object:
        """Turn on AIFactory autoPr and autoMerge for the project."""

    def onboard(self, service: str, full_name: str, surface: str) -> dict[str, Any]: ...
    def submit(self, project: str, full_name: str, surface: str) -> dict[str, Any]: ...
    def probe_c(self, full_name: str) -> dict[str, Any]: ...
    def probe_e(self, full_name: str) -> dict[str, Any]: ...
    def task(self, identity: str) -> dict[str, Any]: ...
    def create_question_task(self, project: str, project_id: str) -> dict[str, Any]: ...
    def start_task(self, task_id: str) -> dict[str, Any]: ...
    def questions(self, task_id: str) -> list[dict[str, Any]]: ...
    def answer_question(self, task_id: str, qid: str, answer: str) -> dict[str, Any]: ...
    def merger_tick(self) -> dict[str, Any]: ...
    def branch_commit(self, full_name: str, branch: str) -> dict[str, Any]: ...
    def pull_requests(self, full_name: str) -> list[dict[str, Any]]: ...
    def task_logs(self, task_id: str) -> dict[str, Any]: ...
    def tf_task_ids(self, project_id: str) -> set[str]: ...
    def pull_request(self, full_name: str, task_id: str) -> dict[str, Any]: ...
    def checks_green(self, full_name: str, sha: str) -> bool: ...
    def test(
        self, full_name: str, sha: str, surface: str, correlation_key: str | None = None
    ) -> dict[str, Any]: ...
    def verdict(self, identity: str) -> dict[str, Any] | None: ...
    def hidden(self, project: str, full_name: str, sha: str) -> bool: ...
    def timeline(self, card_key: str) -> dict[str, Any]: ...
    def read_resource(self, service: str, kind: str, identity: str) -> dict[str, Any]: ...


GITHUB_POLL_S = 30
AIF_POLL_S = 1
QUESTION_BUDGET_PER_RUN = 3
QUESTION_BUDGET_PER_TASK = 10


def build(  # noqa: PLR0915
    journey: Journey, guard: Guard, operations: Operations, repo_name: str
) -> dict[str, Stage]:
    if journey.project not in {"P1", "P5"} or journey.surface not in {"cli", "mcp"}:
        raise ValueError("step 2b supports only P1/P5 on CLI or MCP")
    state: dict[str, str] = {}
    pilot = cast(LiveOperations, operations)

    def s1(_deadline: float, poll: Callable[..., object]) -> dict[str, Any]:
        poll()
        repo = guard.create_repo(
            repo_name,
            lambda: operations.create_repo(repo_name),
            operations.set_topics,
        )
        state["repo_node_id"] = repo["node_id"]
        state["full_name"] = repo["full_name"]
        guard.mutate(
            "github",
            "repo",
            repo["node_id"],
            lambda: operations.push_starter(journey.project, repo["full_name"]),
        )
        protection = guard.mutate(
            "github", "repo", repo["node_id"], lambda: operations.protect_main(repo["full_name"])
        )
        issue = guard.mutate(
            "github",
            "repo",
            repo["node_id"],
            lambda: operations.create_issue(repo["full_name"], repo_name),
        )
        if not isinstance(issue, dict) or not isinstance(issue.get("number"), int):
            raise RuntimeError("GitHub issue creation returned no issue number")
        for service in ("aifactory", "pfactory", "tfactory"):

            def do_onboard(service: str = service) -> dict[str, Any]:
                return operations.onboard(service, repo["full_name"], journey.surface)

            project = guard.create_resource(
                "project",
                service,
                repo["node_id"],
                do_onboard,
            )
            state[f"{service}_project"] = str(project["id"])
        # S4 needs the service to merge; AIFactory's autoPr/autoMerge default OFF (#3882).
        guard.mutate(
            "aifactory",
            "project",
            state["aifactory_project"],
            lambda: operations.enable_pr_endgame(state["aifactory_project"]),
        )
        guard.create_resource(
            "repository",
            "cfactory",
            repo["node_id"],
            lambda: operations.register_cf_repository(
                repo["full_name"], state["aifactory_project"]
            ),
        )
        card = guard.create_resource(
            "card",
            "cfactory",
            repo["node_id"],
            lambda: operations.create_card(repo["full_name"], repo_name, issue["number"]),
        )
        state["card_key"] = str(card["key"])
        if journey.arm:
            pilot.pin_fixture()
        return {
            "registered": True,
            "branch_protection": not (isinstance(protection, dict) and "unavailable" in protection),
            "branch_protection_note": protection.get("unavailable")
            if isinstance(protection, dict)
            else None,
            "projects": dict.fromkeys(("aifactory", "pfactory", "tfactory"), 1),
            "cards": 1,
        }

    def s2(deadline: float, poll: Callable[..., object]) -> dict[str, Any]:  # noqa: PLR0912
        poll()
        if journey.ask_human:
            created = guard.mutate(
                "aifactory",
                "project",
                state["aifactory_project"],
                lambda: operations.create_question_task(
                    journey.project, state["aifactory_project"]
                ),
            )
            if not isinstance(created, dict) or not created.get("id"):
                raise RuntimeError("question task creation returned no ID")
            task_id = str(created["id"])
            state["task_id"] = task_id
            guard.registry.append(
                "task", task_id, state["repo_node_id"], service="aifactory", unverified=True
            )
            guard.create_resource(
                "task",
                "aifactory",
                state["repo_node_id"],
                lambda: operations.read_resource("aifactory", "task", task_id),
            )
            guard.mutate("aifactory", "task", task_id, lambda: operations.start_task(task_id))
            poll(task_id)
            return {"task_id": task_id, "question_task": True}
        if journey.arm and journey.project == "P5":
            rejected = pilot.pre_emit_stop(state["full_name"])
            if rejected is not None:
                guard.create_resource(
                    "session",
                    "pfactory",
                    state["repo_node_id"],
                    lambda: operations.read_resource("pfactory", "session", rejected["session_id"]),
                )
                return rejected
        if journey.arm == "pilot":
            pilot.design(deadline, cast(float, poll(design_budget=True)))
            poll()
        submit = pilot.pilot_submit if journey.arm else operations.submit
        # The submit handler ingests and emits; the PF project is the registered parent.
        result = guard.mutate(
            "pfactory",
            "project",
            state["pfactory_project"],
            lambda: submit(journey.project, state["full_name"], journey.surface),
        )
        if not isinstance(result, dict):
            raise RuntimeError("submit returned no structured result")
        if result.get("session_id"):
            guard.registry.append(
                "session",
                str(result["session_id"]),
                state["repo_node_id"],
                service="pfactory",
                unverified=True,
            )
        created_task_id = result.get("task_id")
        if created_task_id:
            state["task_id"] = str(created_task_id)
            guard.registry.append(
                "task",
                str(created_task_id),
                state["repo_node_id"],
                service="aifactory",
                unverified=True,
            )
            if not journey.arm:
                poll(str(created_task_id))
        for service, kind, field in (
            ("pfactory", "session", "session_id"),
            ("aifactory", "task", "task_id"),
        ):
            if result.get(field):
                identity = str(result[field])

                def do_read(
                    service: str = service, kind: str = kind, identity: str = identity
                ) -> dict[str, Any]:
                    return operations.read_resource(service, kind, identity)

                resource = guard.create_resource(kind, service, state["repo_node_id"], do_read)
                if journey.arm and service == "pfactory":
                    pilot.pilot["session_id"] = identity
                    pilot.pilot["pf_usage"] = resource.get("usage")
                    pilot.pilot["pf_terminal"] = resource.get("status") in {
                        "emitted",
                        "rejected",
                        "discarded",
                    }
        if journey.arm and created_task_id:
            poll(str(created_task_id))
        if result.get("correlation_key"):
            state["correlation_key"] = str(result["correlation_key"])
        return result

    def s3(  # noqa: PLR0912, PLR0915
        deadline: float, poll: Callable[..., object]
    ) -> dict[str, Any]:
        task_id = state["task_id"]
        answered: str | None = None
        answered_qid: str | None = None
        p1_question_ids: set[str] = set()
        while True:
            poll(task_id)
            task = operations.task(task_id)
            questions = operations.questions(task_id) if journey.ask_human else []
            if len(questions) > QUESTION_BUDGET_PER_TASK:
                raise AssertionError("question task budget exceeded")
            if journey.ask_human and journey.project == "P1":
                # The list route can hide earlier questions after the pause.
                p1_question_ids.update(str(q.get("id")) for q in questions)
                if len(questions) > 1 or len(p1_question_ids) > 1:
                    raise AssertionError("P1 task has more than its one question")
            if journey.ask_human and task.get("status") == "needs_input" and answered is None:
                open_questions = [q for q in questions if q.get("status") == "open"]
                if not 1 <= len(questions) <= QUESTION_BUDGET_PER_RUN:
                    raise AssertionError("question run budget exceeded")
                if journey.project == "P1" and len(open_questions) != 1:
                    raise AssertionError("expected exactly one open question")
                if (
                    journey.project == "P5"
                    and not 1 <= len(open_questions) <= QUESTION_BUDGET_PER_RUN
                ):
                    raise AssertionError("expected one to three open questions")
                if any(q.get("task_id") != task_id for q in questions):
                    raise AssertionError("question belongs to another task")
                if any(q.get("needs_approval") is not False for q in open_questions):
                    raise AssertionError("approval question requires the human portal")
                question = open_questions[0]
                if journey.project == "P5":
                    contradiction = next(
                        (
                            q
                            for q in open_questions
                            if "11.76" in str(q.get("question") or "").lower()
                            and any(
                                phrase in str(q.get("question") or "").lower()
                                for phrase in ("11.75", "additiv", "net + vat")
                            )
                        ),
                        None,
                    )
                    if contradiction is None:
                        raise AssertionError("P5 question did not cite the contradiction")
                    question = contradiction
                    before = operations.tf_task_ids(state["tfactory_project"])
                    if before:
                        raise AssertionError("paused work already reached TFactory")
                    # The one prod write that is not resource-scoped: exactly once, no retry.
                    sweep_result = operations.merger_tick()
                    if (
                        not isinstance(sweep_result, dict)
                        or "results" not in sweep_result
                        or ("dry_run" in sweep_result and sweep_result["dry_run"] is not False)
                    ):
                        raise AssertionError("merger sweep did not run live")
                    after = operations.task(task_id)
                    after_questions = operations.questions(task_id)
                    if after.get("status") != "needs_input" or not any(
                        q.get("id") == question["id"] and q.get("status") == "open"
                        for q in after_questions
                    ):
                        raise AssertionError("merger tick changed the paused question")
                    if len(after_questions) > QUESTION_BUDGET_PER_TASK:
                        raise AssertionError("question task budget exceeded")
                    if not 1 <= len(after_questions) <= QUESTION_BUDGET_PER_RUN:
                        raise AssertionError("question run budget exceeded")
                    if operations.pull_requests(state["full_name"]):
                        raise AssertionError("merger opened a PR for paused work")
                    if operations.tf_task_ids(state["tfactory_project"]) != before:
                        raise AssertionError("paused work reached TFactory")
                    slug = task_id.partition(":")[2]
                    commit = operations.branch_commit(state["full_name"], f"aifactory/{slug}")
                    message = str(commit.get("commit", {}).get("message", ""))
                    if f"wip: paused for question {question['id']}" not in message:
                        raise AssertionError("WIP checkpoint missing on task branch")
                    return {
                        **after,
                        "task_id": task_id,
                        "question_id": question["id"],
                        "expected_stop": True,
                    }
                if question.get("choices") is not None:
                    raise AssertionError("expected a free-text question")
                answered = "e2e-answer-" + secrets.token_hex(6)
                answered_qid = str(question["id"])
                response = guard.mutate(
                    "aifactory",
                    "task",
                    task_id,
                    functools.partial(operations.answer_question, task_id, answered_qid, answered),
                )
                result_question = response.get("question") if isinstance(response, dict) else None
                if not isinstance(result_question, dict) or any(
                    result_question.get(key) != value
                    for key, value in (
                        ("id", answered_qid),
                        ("status", "answered"),
                        ("channel", "mcp"),
                        ("answer", answered),
                    )
                ):
                    raise AssertionError("MCP answer response did not confirm exact answer")
                poll(task_id)
            if task.get("status") in {
                "completed",
                "failed",
                "cancelled",
                "stopped",
                "needs_you",
                "needs_input",
            }:
                if task.get("status") == "needs_input":
                    if time.monotonic() >= deadline:
                        raise TimeoutError("AIF answer resume deadline reached")
                    time.sleep(AIF_POLL_S)
                    continue
                if answered and answered not in str(operations.task_logs(task_id)):
                    raise AssertionError("exact answer absent from resumed task logs")
                if journey.arm and task.get("status") == "completed":
                    pilot._build_finished = True
                return {
                    **task,
                    "task_id": task_id,
                    "answer": answered,
                    "question_id": answered_qid,
                    "question_answered": bool(answered),
                }
            if time.monotonic() >= deadline:
                poll(task_id)
                raise TimeoutError("AIF task deadline reached")
            time.sleep(AIF_POLL_S)

    def s4(deadline: float, poll: Callable[..., object]) -> dict[str, Any]:
        while True:
            poll(state.get("task_id"))
            pr = (
                {}
                if journey.ask_human and not operations.pull_requests(state["full_name"])
                else operations.pull_request(state["full_name"], state["task_id"])
            )
            if (
                pr.get("merged")
                and pr.get("merge_commit_sha")
                and operations.checks_green(state["full_name"], str(pr["merge_commit_sha"]))
            ):
                head = pr.get("head") or {}
                base = pr.get("base") or {}
                if (head.get("repo") or {}).get("full_name") == state["full_name"]:
                    state["reviewed_head"] = str(head.get("sha") or "")
                if (base.get("repo") or {}).get("full_name") == state["full_name"]:
                    state["reviewed_base"] = str(base.get("sha") or "")
                return pr
            if time.monotonic() >= deadline:
                raise TimeoutError("PR merge deadline reached")
            # Each pass costs several GitHub calls; 1 s exhausted the hourly limit (#3882).
            time.sleep(GITHUB_POLL_S)

    def s5(deadline: float, poll: Callable[..., object]) -> dict[str, Any]:
        poll(state.get("task_id"))
        pr = operations.pull_request(state["full_name"], state["task_id"])
        sha = str(pr["merge_commit_sha"])
        if journey.arm and sha != pilot._merge_sha:
            raise ValueError("TF dispatch SHA differs from independent merge SHA")
        test = pilot.pilot_test if journey.arm else operations.test
        result = guard.mutate(
            "tfactory",
            "project",
            state["tfactory_project"],
            lambda: test(state["full_name"], sha, journey.surface, state.get("correlation_key")),
        )
        if not isinstance(result, dict):
            raise RuntimeError("test returned no structured result")
        spec_id = str(result.get("spec_id") or "")
        if not spec_id:
            raise RuntimeError("test returned no TF spec ID")
        if not journey.arm:
            guard.create_resource(
                "spec",
                "tfactory",
                state["repo_node_id"],
                lambda: operations.read_resource("tfactory", "spec", spec_id),
            )
        while True:
            poll(state.get("task_id"))
            verdict = operations.verdict(spec_id)
            if verdict is not None and (not journey.arm or spec_id in pilot._registered_tf):
                break
            if time.monotonic() >= deadline:
                raise TimeoutError("TF verdict deadline reached")
            time.sleep(1)
        if verdict["verdict_sha"] != sha:
            raise AssertionError("TF verdict is not for merge SHA")
        state["post_merge_spec"] = spec_id
        state["merge_sha"] = sha
        hidden = (
            pilot.hidden(
                journey.project,
                state["full_name"],
                sha,
                timeout=max(0.01, deadline - time.monotonic()),
            )
            if journey.arm
            else operations.hidden(journey.project, state["full_name"], sha)
        )
        if journey.arm:
            pilot.pilot["hidden_green"] = hidden
            poll()
        if journey.arm == "pilot":
            pilot.run_acceptance(state["full_name"], sha, deadline)
        return {
            **result,
            **verdict,
            "merge_sha": sha,
            "hidden_suite_sha": sha,
            "hidden_green": hidden,
            "hidden_suite_status": "skipped"
            if getattr(operations, "hidden_skip_reason", None)
            else "ran",
            "hidden_suite_reason": getattr(operations, "hidden_skip_reason", None),
        }

    def x(deadline: float, poll: Callable[..., object]) -> dict[str, Any]:
        if journey.project == "P1":
            if not journey.arm:
                poll(state.get("task_id"))
            return {**state, "deadline": deadline, **({"budget_poll": poll} if journey.arm else {})}
        poll(state.get("task_id"))
        return {**operations.timeline(state["correlation_key"]), "task_id": state.get("task_id")}

    return {"S1": s1, "S2": s2, "S3": s3, "S4": s4, "S5": s5, "X": x}
