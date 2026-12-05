"""Pinned REST reads and confirmed service actions for the campaign."""

import json
import re
from http import HTTPStatus
from pathlib import Path
from typing import Any, cast
from urllib.parse import quote

from scripts.e2e.config import HOSTS, KEY_FILES
from scripts.e2e.cost import scoped_usage_cost
from scripts.e2e.registry import Registry
from scripts.parr_regression import HttpClient as _HttpClient  # type: ignore[attr-defined]

HttpClient = _HttpClient


class CFactoryReadUnavailableError(RuntimeError):
    """A paired CFactory read exhausted its bounded retries."""


def _segment(value: str) -> str:
    if not value or value in {".", ".."} or "/" in value:
        raise ValueError("invalid resource identifier")
    return quote(value, safe="")


def matches_task(observed: object, expected: str, service: str) -> bool:
    if not isinstance(observed, str):
        return False
    prefix = {"pfactory": "pf:", "aifactory": "af:", "tfactory": "tf:"}[service]
    identity = observed.removeprefix(prefix).replace("/", ":", 1)
    # TFactory triage can emit the bare spec if status.json omitted task_id.
    return identity == expected or (
        service == "tfactory" and identity == expected.partition(":")[2]
    )


def aif_usage_observed(usage: dict[str, Any]) -> bool:
    # The AIF endpoint returns an all-zero stub before there is a receipt.
    return (
        scoped_usage_cost(
            {
                "cost_usd": usage.get("totalCostUsd"),
                "total_tokens": usage.get("totalTokens"),
                "turns": usage.get("turns"),
                "measured": usage.get("measured"),
            }
        )
        is not None
    )


def _pf_signature_conflict(
    review: dict[str, Any], readiness: dict[str, Any]
) -> dict[str, Any] | None:
    # PFactory 0.9.9 reports the P5 signature conflict as a blocking
    # red-team finding rather than a readiness item with criterion IDs.
    if review.get("gates_passed") is False and any(
        check.get("check_id") == "no-blocking-findings"
        and check.get("status") == "fail"
        and check.get("hard") is True
        and "Contradictory acceptance criteria" in (check.get("evidence") or {}).get("blocking", [])
        for check in readiness.get("results", [])
    ):
        for lens in review.get("lenses", []):
            if lens.get("lens") != "red-team":
                continue
            for finding in lens.get("findings", []):
                detail = finding.get("detail")
                if (
                    finding.get("source") == "red-team"
                    and finding.get("blocking") is True
                    and finding.get("title") == "Contradictory acceptance criteria"
                    and isinstance(detail, str)
                    and "both 'synchronous' and 'asynchronous'" in detail
                ):
                    return {
                        "stage": "S2",
                        "criterion_ids": ["AC-4", "AC-5"],
                        "reason": "The required sync and async signatures conflict",
                        "confirmed": True,
                    }
    return None


class Services:
    def __init__(
        self, key_files: dict[str, Path] | None = None, registry: Registry | None = None
    ) -> None:
        self.key_files = KEY_FILES if key_files is None else key_files
        self.registry = registry

    def _repo_node_id(self, repo: object) -> str | None:
        if not isinstance(repo, str) or self.registry is None:
            return None
        name = (
            repo.lower()
            .removeprefix("https://github.com/")
            .removeprefix("github.com/")
            .removesuffix(".git")
        )
        return next(
            (
                row["id"]
                for row in self.registry.active()
                if row["kind"] == "repo" and row["full_name"].lower() == name
            ),
            None,
        )

    def _request(
        self,
        service: str,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        paired: bool = False,
    ) -> Any:
        if service not in HOSTS or not path.startswith("/") or path.startswith("//"):
            raise ValueError("invalid service request")

        # Auth is evaluated by HttpClient at request time; the key never enters a report.
        def auth() -> dict[str, str]:
            token = self.key_files[service].read_text(encoding="utf-8").strip()
            if not token:
                raise RuntimeError(f"{service} key is empty")
            return {"Authorization": f"Bearer {token}"}

        retry_read = service == "cfactory" and method == "GET"
        client = HttpClient(
            base_url=HOSTS[service],
            auth=auth,
            follow_redirects=False,
            max_attempts=3 if retry_read else 1,
            backoff_seconds=1,
        )
        try:
            response = client.request(method, path, body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            if paired and retry_read:
                raise RuntimeError("cfactory observation has an unknown shape") from None
            raise
        if paired and retry_read and response.status in {0, 502, 503, 504}:
            raise CFactoryReadUnavailableError(f"cfactory HTTP {response.status}")
        if response.status == HTTPStatus.NOT_FOUND and method == "GET":
            return None
        if not HTTPStatus.OK <= response.status < HTTPStatus.MULTIPLE_CHOICES:
            raise RuntimeError(f"{service} HTTP {response.status}")
        if paired and retry_read and response.json is None:
            raise RuntimeError("cfactory observation has an unknown shape")
        return response.json

    def probe_request(
        self, service: str, method: str, path: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        if service not in HOSTS or not path.startswith("/") or path.startswith("//"):
            raise ValueError("invalid probe request")
        token = self.key_files[service].read_text(encoding="utf-8").strip()
        if not token:
            raise RuntimeError(f"{service} key is empty")
        client = HttpClient(
            base_url=HOSTS[service],
            auth=lambda: {"Authorization": f"Bearer {token}"},
            follow_redirects=False,
            max_attempts=1,
        )
        response = client.request(method, path, body)
        data = response.json if isinstance(response.json, dict) else {}
        detail = data.get("detail") or data.get("error") or ""
        return {"status": response.status, "reason": str(detail), "body": data}

    def read_resource(  # noqa: PLR0911
        self, service: str, kind: str, identity: str
    ) -> dict[str, Any] | None:
        value = _segment(identity)
        if service == "cfactory" and kind == "repository":
            # CF routes_git_config.py:591-603; git_connections.py:193-208.
            listing = self._request("cfactory", "GET", "/api/tenants/default/git-repositories")
            rows = listing.get("repositories", []) if listing else []
            row = next((item for item in rows if str(item.get("id")) == identity), None)
            return (
                {**row, "repo_node_id": self._repo_node_id(row.get("project")), "org": "default"}
                if row
                else None
            )
        # AIF mcp_stdio/router.py:281-287; PF mcp_stdio/router.py:655-665;
        # CF routes_cards.py:212-221; TF specs: tfactory_tasks.py get_task (#3937).
        routes = {
            ("aifactory", "task"): f"/api/mcp-stdio/tasks/{value}",
            ("pfactory", "session"): f"/api/mcp-stdio/plan/sessions/{value}",
            ("cfactory", "card"): f"/api/cards/{value}",
        }
        if kind == "project" and service in {"aifactory", "pfactory", "tfactory"}:
            result = self._request(service, "GET", "/api/mcp-stdio/projects")
            # HttpClient wraps JSON arrays as {"items": [...]}; test doubles may return lists.
            projects = result.get("items") if isinstance(result, dict) else result
            if not isinstance(projects, list):
                raise RuntimeError(f"{service} project list has an unknown shape")
            row = next(
                (
                    row
                    for row in projects
                    if isinstance(row, dict) and str(row.get("id")) == identity
                ),
                None,
            )
            if row is None:
                return None
            # AIF routes/projects.py:422-433 exposes repoIdentity; TF:343-348
            # exposes repoLabel. PF:373-382 exposes repo but clone onboarding
            # routes/projects.py:743-755 never fills it.
            # Project org_id: AIF routes/projects.py:871-883, PF:749-750,
            # TF routes/projects.py:743; absent values use the default org.
            repo = {
                "aifactory": row.get("repoIdentity"),
                "pfactory": row.get("repo"),
                "tfactory": row.get("repoLabel"),
            }[service]
            return {
                **row,
                "repo_node_id": self._repo_node_id(repo),
                "org": row.get("org_id") or "default",
            }
        if (service, kind) == ("tfactory", "spec"):
            # The MCP task route reads the project's clone and 404s on a verify
            # spec, which lives under workspaces/<project>/specs (#3937). Same
            # route as verdict(); TF echoes the owning project_id.
            project_id, sep, spec = identity.partition(":")
            if not sep:
                raise ValueError("TF spec requires project:spec")
            query = f"?project_id={_segment(project_id)}"
            row = self._request("tfactory", "GET", f"/api/tfactory/tasks/{_segment(spec)}{query}")
            if row is None or str(row.get("project_id")) != project_id:
                return None
            project = self.read_resource("tfactory", "project", project_id)
            return {
                **row,
                "id": identity,
                "repo_node_id": project.get("repo_node_id") if project else None,
                "org": project.get("org") if project else "default",
            }
        if (service, kind) not in routes:
            raise NotImplementedError(f"no confirmed {service} {kind} read route")
        row = self._request(service, "GET", routes[service, kind])
        if row is None:
            return None
        # PF plan/service.py:111-131 stores session_id, repo, org_id;
        # AIF task_models.py:149-157 and TF routes/tasks.py:138-161 expose
        # repo; both task IDs include the parent project for org fallback.
        if service == "pfactory":
            return {
                **row,
                "id": row.get("session_id", identity),
                "repo_node_id": self._repo_node_id(row.get("repo")),
                "org": row.get("org_id") or "default",
            }
        if service in {"aifactory", "tfactory"}:
            project_id = identity.partition(":")[0]
            project = self.read_resource(service, "project", project_id)
            node = self._repo_node_id(row.get("repo"))
            return {
                **row,
                "id": identity,
                "repo_node_id": node
                if row.get("repo")
                else (project.get("repo_node_id") if project else None),
                "org": project.get("org") if project else "default",
            }
        # CF cards.py:343-362 exposes tenant_id and repository_id; the latter
        # resolves via routes_git_config.py:591-603 / git_connections.py:193-208.
        repositories = self._request(
            "cfactory",
            "GET",
            f"/api/tenants/{_segment(str(row['tenant_id']))}/git-repositories",
        )
        candidates = repositories.get("repositories", []) if repositories else []
        repo_id = row.get("repository_id") or (
            repositories.get("default_repository_id") if repositories else None
        )
        repo = next((item.get("project") for item in candidates if item.get("id") == repo_id), None)
        return {
            **row,
            "key": row.get("card_key", identity),
            "repo_node_id": self._repo_node_id(repo),
            "org": "default",
        }

    def exists(self, service: str, kind: str, identity: str) -> bool:
        resource = self.read_resource(service, kind, identity)
        if resource is None:
            return False
        if (service, kind) in {("aifactory", "task"), ("tfactory", "spec")}:
            # AIF routes/projects.py:1663-1667 and TF routes/projects.py:1436-1441
            # retain archived spec directories; metadata.archivedAt confirms cleanup.
            metadata = resource.get("metadata") or {}
            return not bool(metadata.get("archivedAt"))
        return True

    def delete(self, service: str, kind: str, identity: str) -> object:
        value = _segment(identity)
        # AIF routes/projects.py:965-990; PF routes/projects.py:848-863;
        # TF routes/projects.py:819-834; CF routes_cards.py:387-398.
        if kind == "project" and service in {"aifactory", "pfactory", "tfactory"}:
            return self._request(service, "DELETE", f"/api/projects/{value}")
        if service == "cfactory" and kind == "card":
            return self._request(service, "DELETE", f"/api/cards/{value}")
        if service == "cfactory" and kind == "repository":
            # CF routes_git_config.py:674-689.
            return self._request(
                service, "DELETE", f"/api/tenants/default/git-repositories/{value}"
            )
        if (service, kind) in {("tfactory", "spec"), ("aifactory", "task")}:
            return self.archive(service, kind, identity)
        raise NotImplementedError(f"no confirmed {service} {kind} delete route")

    def archive(self, service: str, kind: str, identity: str) -> object:
        if service in {"aifactory", "tfactory"} and kind in {"task", "spec"} and ":" in identity:
            project = _segment(identity.split(":", 1)[0])
            # AIF mcp_stdio/router.py:499-523; TF mcp_stdio/router.py:448-474;
            # factory_cli/actions.py uses the same scoped route.
            return self._request(
                service,
                "POST",
                f"/api/mcp-stdio/projects/{project}/tasks/archive",
                {"taskIds": [identity]},
            )
        raise NotImplementedError(f"no confirmed {service} {kind} archive route")

    def close_session(self, identity: str) -> object:
        # PF routes/plan_pipeline.py:857-879 provides discard; emitted sessions
        # are retained as the audit trail (delete route:881-898).
        session = self.read_resource("pfactory", "session", identity)
        if session is None:
            raise RuntimeError("PFactory session missing before cleanup")
        if session.get("status") == "emitted":
            return {"retained": True}
        return self._request(
            "pfactory",
            "POST",
            f"/api/plan/sessions/{_segment(identity)}/discard",
            {"actor": "factory-e2e", "reason": "campaign cleanup"},
        )

    def stop(self, task_id: str) -> object:
        # scripts/benchmarks/run_pipeline_task.py:351.
        return self._request("aifactory", "POST", f"/api/tasks/{_segment(task_id)}/stop")

    def tf_stop_status(self, identity: str, sha: str, repo_node_id: str) -> dict[str, Any]:
        spec = self.read_resource("tfactory", "spec", identity) or {}
        if (
            spec.get("id") != identity
            or spec.get("spec_id", identity.partition(":")[2]) != identity.partition(":")[2]
            or spec.get("source_sha") != sha
            or spec.get("repo_node_id") != repo_node_id
        ):
            return {}
        status = spec.get("status_json")
        if not isinstance(status, dict):
            return {}
        return {"status": status.get("status"), "process_id": spec.get("task_id")}

    def tf_stop(self, identity: str, sha: str, repo_node_id: str) -> object:
        observed = self.tf_stop_status(identity, sha, repo_node_id)
        process = observed.get("process_id")
        # /running observes the local process table, not a detached verify Job.
        if process == identity:
            path = f"/api/tasks/{_segment(process)}"
            running = self._request("tfactory", "GET", f"{path}/running") or {}
            if running.get("task_id") == identity and running.get("is_running") is True:
                stopped = self._request("tfactory", "POST", f"{path}/stop") or {}
                if stopped.get("task_id") == identity and stopped.get("success") is True:
                    return {"confirmed_local_stop": True}
        return None

    def rejected_session(self, full_name: str) -> dict[str, Any] | None:
        row = self._request("pfactory", "GET", "/api/mcp-stdio/plan/sessions")
        if not isinstance(row, dict) or not isinstance(row.get("sessions"), list):
            raise RuntimeError("PFactory session listing unavailable")
        for summary in row["sessions"]:
            if summary.get("status") in {"rejected", "processed"} and summary.get("session_id"):
                session = self.read_resource("pfactory", "session", summary["session_id"])
                if (
                    session
                    and session.get("repo") == full_name
                    and self.contradiction("S2", session)
                ):
                    return session
        return None

    @staticmethod
    def contradiction(stage: str, row: dict[str, Any]) -> dict[str, Any] | None:
        if (
            stage == "S2"
            and row.get("status") in {"rejected", "processed", "gates_failed", "blocked"}
            and not (row.get("aifactory_task_id") or row.get("emitted_issue_number"))
        ):
            review = row.get("review") or {}
            readiness = review.get("readiness") or {}
            if readiness.get("stale") is True or any(
                waiver.get("valid") is True
                and "criteria-self-consistent" in waiver.get("check_ids", [])
                for waiver in readiness.get("waivers", [])
            ):
                return None
            for check in readiness.get("results", []):
                if (
                    check.get("check_id") != "criteria-self-consistent"
                    or check.get("status") != "fail"
                ):
                    continue
                if row.get("status") == "processed" and check.get("hard") is not True:
                    continue
                for item in (check.get("evidence") or {}).get("contradictions", []):
                    ids = {
                        re.sub(r"^AC[#-]?", "AC-", value)
                        for value in (item.get("criterion"), item.get("relation_from"))
                        if isinstance(value, str)
                    }
                    if ids == {"AC-2", "AC-3"}:
                        return {
                            "stage": stage,
                            "criterion_ids": ["AC-2", "AC-3"],
                            "reason": "The £11.76 worked total contradicts net plus VAT (£11.75)",
                            "confirmed": True,
                        }
            return _pf_signature_conflict(review, readiness)
        elif stage == "S3" and row.get("status") in {"needs_you", "human_review"}:
            finding = row.get("needs_you_reason")
            if finding is None and row.get("review_reason") == "contradiction":
                finding = {
                    "kind": "contradiction",
                    "criterion_ids": row.get("criterion_ids"),
                    "reason": row.get("review_detail"),
                }
            if isinstance(finding, dict) and finding.get("kind") == "contradiction":
                criterion_ids = finding.get("criterion_ids")
                reason = finding.get("reason")
                canonical = {
                    frozenset(("AC-2", "AC-3")): "The worked total contradicts net plus VAT",
                    frozenset(("AC-4", "AC-5")): "The required sync and async signatures conflict",
                }
                if isinstance(criterion_ids, list) and all(
                    isinstance(item, str) for item in criterion_ids
                ):
                    normalized = {re.sub(r"^AC[#-]?", "AC-", value) for value in criterion_ids}
                    known = canonical.get(frozenset(normalized))
                    if known and isinstance(reason, str) and reason.strip():
                        return {
                            "stage": stage,
                            "criterion_ids": sorted(normalized),
                            "reason": known,
                            "confirmed": True,
                        }
        return None

    def task_status(self, task_id: str) -> dict[str, Any]:
        # AIF mcp_stdio/router.py:290-296 proxies execution status, distinct
        # from routes/task_models.py:18-38's frontend Kanban status.
        result = self._request(
            "aifactory", "GET", f"/api/mcp-stdio/tasks/{_segment(task_id)}/status"
        )
        return cast(dict[str, Any], result or {})

    def task_ids(self, project_id: str, *, strict: bool = False) -> set[str]:
        # AIF mcp_stdio/router.py:237-257 accepts project_id and returns
        # routes/task_models.py:164-168's tasks list.
        result = self._request(
            "aifactory", "GET", f"/api/mcp-stdio/tasks?project_id={_segment(project_id)}"
        )
        rows = (
            result
            if isinstance(result, list)
            else (result or {}).get("tasks", (result or {}).get("items"))
        )
        if strict and not isinstance(rows, list):
            raise RuntimeError("AIFactory scoped task listing unavailable")
        return {str(row["id"]) for row in rows} if rows else set()

    def questions(self, task_id: str) -> list[dict[str, Any]]:
        response = self._request("aifactory", "GET", f"/api/tasks/{_segment(task_id)}/questions")
        if (
            not isinstance(response, dict)
            or not isinstance(response.get("questions"), list)
            or set(response) - {"questions", "task_id", "review_reason"}
            or ("task_id" in response and response["task_id"] != task_id)
        ):
            raise RuntimeError("AIFactory questions have an unknown shape")
        return cast(list[dict[str, Any]], response["questions"])

    def create_question_task(self, project_id: str, title: str, description: str) -> dict[str, Any]:
        return cast(
            dict[str, Any],
            self._request(
                "aifactory",
                "POST",
                f"/api/projects/{_segment(project_id)}/tasks",
                {
                    "title": title,
                    "description": description,
                    "metadata": {"mode": "quick", "requireReviewBeforeCoding": False},
                },
            ),
        )

    def start_task(self, task_id: str) -> dict[str, Any]:
        return cast(
            dict[str, Any],
            self._request(
                "aifactory",
                "POST",
                f"/api/tasks/{_segment(task_id)}/start",
                {"mode": "quick", "auto_handover_tfactory": True},
            ),
        )

    def merger_tick(self) -> dict[str, Any]:
        return cast(
            dict[str, Any],
            self._request("aifactory", "POST", "/api/maintenance/merger/run?dry_run=false"),
        )

    def task_logs(self, task_id: str) -> dict[str, Any]:
        return cast(
            dict[str, Any],
            self._request("aifactory", "GET", f"/api/tasks/{_segment(task_id)}/logs") or {},
        )

    def tf_runs(self, project_id: str) -> list[dict[str, Any]]:
        result = self._request(
            "tfactory", "GET", f"/api/tfactory/tasks?project_id={_segment(project_id)}"
        )
        rows = result.get("tasks") if isinstance(result, dict) else None
        if not isinstance(rows, list) or any(
            not isinstance(row, dict) or row.get("project_id") != project_id for row in rows
        ):
            raise RuntimeError("TFactory scoped task listing unavailable")
        return rows

    def stop_status(self, task_id: str) -> dict[str, Any]:
        # AIF routes/execution.py:329-365 reports is_running/queued after
        # routes/execution.py:1060-1090 accepts a stop.
        state = self.task_status(task_id)
        return {
            "status": "stopped"
            if state.get("is_running") is False and state.get("queued") is False
            else "running"
        }

    def usage(self, task_id: str) -> dict[str, Any]:
        # AIF routes/tasks_usage.py:29-43 returns token_attribution.py:633-641's
        # totalTokens/totalCostUsd wire fields.
        result = self._request("aifactory", "GET", f"/api/tasks/{_segment(task_id)}/token-usage")
        if result is None:
            raise RuntimeError("AIFactory usage returned HTTP 404")
        return {
            **result,
            "total_tokens": result.get("totalTokens", 0),
            "cost_usd": result.get("totalCostUsd", 0),
        }

    def _observation(self, path: str, paired: bool) -> Any:
        if paired:
            return self._request("cfactory", "GET", path, paired=True)
        return self._request("cfactory", "GET", path)

    def timeline(self, card_key: str, *, paired: bool = False) -> dict[str, Any] | None:
        result = self._observation(f"/api/workitems/{_segment(card_key)}/timeline", paired)
        if paired:
            self._check_observation(result, card_key, "events")
        return cast(dict[str, Any] | None, result)

    def workitem(self, key: str, *, paired: bool = False) -> dict[str, Any] | None:
        result = self._observation(f"/api/workitems/{_segment(key)}", paired)
        if paired:
            self._check_observation(result, key, "timeline")
            if result is not None and any(
                result.get(service) is not None and not isinstance(result[service], dict)
                for service in ("pfactory", "aifactory", "tfactory")
            ):
                raise RuntimeError("cfactory work item has an unknown shape")
        return cast(dict[str, Any] | None, result)

    @staticmethod
    def _check_observation(result: object, key: str, field: str) -> None:
        if result is None:
            return
        if not isinstance(result, dict) or not isinstance(result.get("correlation_key"), str):
            raise RuntimeError("cfactory observation has an unknown shape")
        if result.get("correlation_key") != key:
            raise RuntimeError("cfactory observation correlation key mismatch")
        Services._check_rows(result.get(field), field)

    @staticmethod
    def _check_rows(rows: object, field: str) -> None:
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise RuntimeError(f"cfactory {field} has an unknown shape")

    def anomalies(self, *, paired: bool = False) -> list[dict[str, Any]] | None:
        response = self._observation("/api/anomalies", paired)
        if paired:
            if response is None:
                return None
            rows = (
                response.get("anomalies", response.get("items"))
                if isinstance(response, dict)
                else response
            )
            self._check_rows(rows, "anomalies")
            return cast(list[dict[str, Any]], rows)
        if isinstance(response, list):
            return cast(list[dict[str, Any]], response)
        return cast(
            list[dict[str, Any]],
            response.get("anomalies", response.get("items", [])) if response else [],
        )

    def tokens(self, *, paired: bool = False) -> dict[str, Any]:
        # CF routes_workitems.py:83-85 and copilot/tools.py:128-176 expose
        # by_work_item, which can be filtered to the registered correlation key.
        result = self._observation("/api/tokens", paired)
        if paired and result is not None:
            self._check_rows(
                result.get("by_work_item") if isinstance(result, dict) else None, "tokens"
            )
        return cast(dict[str, Any], result)

    def qa_report(self, task_id: str) -> dict[str, Any] | None:
        # AIF routes/tasks_views.py:31-92.
        return cast(
            dict[str, Any] | None,
            self._request(
                "aifactory", "GET", f"/api/mcp-stdio/tasks/{_segment(task_id)}/qa-report"
            ),
        )

    def acceptance_fidelity(self, identity: str) -> list[dict[str, Any]]:
        project, sep, spec = identity.partition(":")
        if not sep:
            raise ValueError("TF spec requires project:spec")
        result = (
            self._request(
                "tfactory",
                "GET",
                f"/api/tfactory/tasks/{_segment(spec)}/ac-fidelity.json?project_id={_segment(project)}",
            )
            or {}
        )
        rows = result.get("acceptance")
        return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []

    def verdict(self, identity: str) -> dict[str, Any] | None:
        project, sep, spec = identity.partition(":")
        if not sep:
            raise ValueError("TF spec requires project:spec")
        # TF main.py:628-633 mounts tfactory_tasks.py:399-405,458-463;
        # tfactory_tasks.py:385-395 exposes the tested source_sha.
        query = f"?project_id={_segment(project)}"
        detail = self._request("tfactory", "GET", f"/api/tfactory/tasks/{_segment(spec)}{query}")
        verdicts = self._request(
            "tfactory", "GET", f"/api/tfactory/tasks/{_segment(spec)}/verdicts.json{query}"
        )
        if detail is None or verdicts is None:
            return None
        return {"verdict_sha": detail.get("source_sha"), "verdicts": verdicts}

    def create_card(self, card_key: str, full_name: str, issue_number: int) -> dict[str, Any]:
        # CF routes_git_config.py:591-603 and git_connections.py:193-208
        # expose the tenant's repository IDs; routes_cards.py:110-127 and
        # cards.py:421-440 accept the repository_id on creation.
        listing = self._request("cfactory", "GET", "/api/tenants/default/git-repositories")
        rows = listing.get("repositories", []) if listing else []
        repo_id = next((row["id"] for row in rows if row.get("project") == full_name), None)
        if repo_id is None:
            raise RuntimeError("CFactory has no registered campaign repository")
        result = self._request(
            "cfactory",
            "POST",
            "/api/cards",
            {
                "card_key": card_key,
                "title": card_key,
                "repository_id": repo_id,
                "correlation_key": str(issue_number),
                "issue_ref": f"{full_name}#{issue_number}",
            },
        )
        if result is None:
            raise RuntimeError("CFactory card create returned no body")
        return self.read_resource("cfactory", "card", card_key) or {}

    def enable_pr_endgame(self, project_id: str) -> object:
        # AIF routes/projects.py update_project_settings: autoPr opens the PR,
        # autoMerge merges it on the review engine's approval.
        return self._request(
            "aifactory",
            "PATCH",
            f"/api/projects/{project_id}/settings",
            {"autoPr": True, "autoMerge": True},
        )

    def register_cf_repository(self, full_name: str, aif_project_id: str) -> dict[str, Any]:
        # CF routes_git_config.py:289-314,606-631 and
        # git_connections.py:213-245,274-285.
        listing = self._request("cfactory", "GET", "/api/tenants/default/git-connections")
        connections = listing.get("connections", []) if listing else []
        github = [
            row
            for row in connections
            if row.get("provider") == "github" and row.get("status") in {"configured", "verified"}
        ]
        if len(github) != 1:
            raise RuntimeError("CFactory needs one usable GitHub connection")
        result = self._request(
            "cfactory",
            "POST",
            f"/api/tenants/default/git-connections/{_segment(str(github[0]['id']))}/repositories",
            {"project": full_name, "aifactory_project_id": aif_project_id},
        )
        if not result or not result.get("id"):
            raise RuntimeError("CFactory repository registration returned no ID")
        return self.read_resource("cfactory", "repository", str(result["id"])) or {}
