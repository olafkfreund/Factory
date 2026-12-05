"""Command-line entry point for `factory`."""

from __future__ import annotations

import argparse
import contextvars
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

from factory_cli._vendor.factory_common.client_errors import InputRejectedError
from factory_cli.actions import PROJECT_PORTALS, run_action, run_card, run_project
from factory_cli.config import (
    PORTAL_NAMES,
    PortalName,
    RuntimeContext,
    collect_known_secrets,
    resolve_portal_key,
)
from factory_cli.doctor import run_doctor
from factory_cli.finish import operate_finish
from factory_cli.mcp_config import AGENTS, AgentName, run_mcp_config
from factory_cli.model_report import add_limit_options, selected_limits
from factory_cli.status import run_status
from factory_cli.submit import EXIT_PRECONDITION, run_submit
from factory_cli.testrun import run_test, validate_correlation_key
from factory_cli.transport import redact_text
from factory_cli.verification import operate as verify_operate
from factory_cli.verification_models import operate_model
from factory_cli.verification_mutation import operate_mutation

_PARSE_CTX: contextvars.ContextVar[tuple[dict[str, str] | None, Path | None, bool]] = (
    contextvars.ContextVar("_PARSE_CTX", default=(None, None, False))
)


def _emit(line: str, *, err: bool = False, secrets: Sequence[str] = ()) -> None:
    stream = sys.stderr if err else sys.stdout
    stream.write(redact_text(line, secrets) + "\n")


class _RedactingArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that redacts secrets and URL userinfo before printing any message."""

    def _print_message(self, message: str, file: Any = None) -> None:
        if not message:
            return
        env, home, skip_key_load = _PARSE_CTX.get()
        secrets: tuple[str, ...] = (
            () if skip_key_load else collect_known_secrets(env=env, home=home)
        )
        super()._print_message(redact_text(message, secrets), file)


def _add_verify_parser(sub: argparse._SubParsersAction[_RedactingArgumentParser]) -> None:
    verify_p = sub.add_parser("verify", help="Check the repository verification ledger")
    verify_sub = verify_p.add_subparsers(dest="operation", required=True)
    verify_sub.add_parser("status")
    verify_sub.add_parser("cover").add_argument("target")
    verify_run = verify_sub.add_parser("run")
    verify_run.add_argument("target", metavar="ID")
    verify_run.add_argument("--note", required=True)
    mutate = verify_sub.add_parser("mutate")
    mutate.add_argument("target", metavar="ID")
    mutate.add_argument("--budget", type=int, default=16)
    mutate.add_argument("--seed", type=int, default=0)
    model = verify_sub.add_parser("model-check")
    model.add_argument("model_file")
    add_limit_options(model)
    _add_finish_parser(sub)


def _add_finish_parser(sub: argparse._SubParsersAction[_RedactingArgumentParser]) -> None:
    # Registered from _add_verify_parser: build_parser is at ruff's statement limit.
    finish_p = sub.add_parser("finish", help="Check a plan's committed evidence (read-only)")
    check = finish_p.add_subparsers(dest="operation", required=True).add_parser("check")
    check.add_argument("slug", help="Artifact slug (<slug> or plan/<slug>.md)")
    check.add_argument("--base", default="origin/main", help="Base reference for the ledger")
    check.add_argument("--summary", action="store_true", help="Print only the markdown")


def build_parser() -> argparse.ArgumentParser:
    parser = _RedactingArgumentParser(
        prog="factory",
        description=(
            "Unified CLI and MCP front door for the Factory fleet "
            "(PFactory, AIFactory, TFactory, CFactory)."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    submit_p = sub.add_parser(
        "submit",
        help="Submit an approved intent/spec/plan triple to PFactory and emit a task contract",
    )
    submit_p.add_argument("slug", help="Artifact slug (<slug> or plan/<slug>.md)")
    submit_p.add_argument("--base", dest="base_ref", default=None, help="Base branch reference")
    submit_p.add_argument("--project", dest="project_id", default=None, help="Project ID")
    submit_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Assemble and validate the contract without POSTing to AIFactory",
    )

    test_p = sub.add_parser(
        "test",
        help=(
            "Schedule a TFactory verification run from spec Verification bullets or a criteria file"
        ),
    )
    test_p.add_argument("--project", dest="project_id", required=True, help="Registered project ID")
    spec_group = test_p.add_mutually_exclusive_group(required=True)
    spec_group.add_argument("--spec", dest="spec_slug", help="Spec slug (reads spec/<slug>.md)")
    spec_group.add_argument(
        "--criteria", dest="criteria_file", help="Path to criteria markdown file"
    )
    test_p.add_argument("--branch", required=True, help="Branch to verify")
    test_p.add_argument("--pr", dest="pr_number", type=int, default=None, help="Optional PR number")
    test_p.add_argument(
        "--correlation-key",
        dest="correlation_key",
        default=None,
        help="Correlation key from the PFactory submit result",
    )

    status_p = sub.add_parser(
        "status",
        help=(
            "Check status of pf:<session>, af:<task>, tf:<project>/<spec>, "
            "or a bare correlation key (CFactory key sees the whole tenant)"
        ),
    )
    status_p.add_argument(
        "target",
        help="Identifier: pf:<session> | af:<task> | tf:<project>/<spec> | <correlation-key>",
    )

    _add_verify_parser(sub)

    project_p = sub.add_parser("project", help="List or register projects")
    project_sub = project_p.add_subparsers(dest="operation", required=True)
    project_sub.add_parser("list").add_argument("--portal", choices=PROJECT_PORTALS)
    add_p = project_sub.add_parser("add")
    add_p.add_argument("portal", choices=PROJECT_PORTALS)
    add_p.add_argument("git_url")
    add_p.add_argument("--name")
    add_p.add_argument("--branch")

    for action in ("approve", "reject", "retry", "archive"):
        action_p = sub.add_parser(action)
        action_p.add_argument("target", help="pf:<session>, af:<task>, or tf:<project>/<spec>")
        if action == "reject":
            action_p.add_argument("--feedback", required=True)

    card_p = sub.add_parser("card", help="Manage CFactory cards")
    card_sub = card_p.add_subparsers(dest="operation", required=True)
    create_p = card_sub.add_parser("create")
    create_p.add_argument("title")
    create_p.add_argument("--card-key")
    create_p.add_argument("--tier")
    create_p.add_argument("--status")
    move_p = card_sub.add_parser("move")
    move_p.add_argument("card_key")
    move_p.add_argument("status")
    list_p = card_sub.add_parser("list")
    list_p.add_argument("--status")
    list_p.add_argument("--tier")
    card_sub.add_parser("run").add_argument("card_key")

    sub.add_parser(
        "doctor",
        help="Check portal URLs, key sources, key kinds, health versions, and protected reads",
    )

    sub.add_parser(
        "mcp",
        help=(
            "Run the stdio MCP server "
            "(tools: factory_submit, factory_test, factory_status, factory_doctor, "
            "and action twins)"
        ),
    )

    cfg_p = sub.add_parser(
        "mcp-config",
        help="Print or write the secret-free factory MCP server entry for claude, codex, or agy",
    )
    cfg_p.add_argument("agent", choices=AGENTS, help="Target coding agent")
    cfg_p.add_argument(
        "--write",
        action="store_true",
        help="Merge the factory MCP entry into the agent's configuration file",
    )
    cfg_p.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing factory entry when used with --write",
    )

    return parser


def _portals_for_command(args: argparse.Namespace) -> tuple[PortalName, ...]:
    cmd = str(args.command)
    static_map: dict[str, tuple[PortalName, ...]] = {
        "mcp-config": (),
        "mcp": (),
        "submit": ("pfactory",),
        "test": ("tfactory",),
        "doctor": PORTAL_NAMES,
        "project": (cast(PortalName, args.portal),)
        if getattr(args, "portal", None)
        else PROJECT_PORTALS,
        "card": ("cfactory",),
    }
    if cmd in static_map:
        return static_map[cmd]
    target = str(getattr(args, "target", "")).strip()
    if target.startswith("pf:"):
        return ("pfactory",)
    if target.startswith("af:"):
        return ("aifactory",)
    return ("tfactory",) if target.startswith("tf:") else ()


def _finish_command(args: argparse.Namespace, rt: RuntimeContext) -> int:
    result, code = operate_finish(rt.cwd or Path.cwd(), args.slug, args.base)
    failed = "error" in result  # exit 2; blockers stay on stdout
    text = result["summary"] if args.summary and not failed else json.dumps(result)
    for line in text.splitlines():  # _emit's redaction removes line breaks
        _emit(line, err=failed)
    return code


def _dispatch_command(  # noqa: PLR0912
    args: argparse.Namespace,
    rt: RuntimeContext,
) -> int:
    cmd = str(args.command)
    if cmd == "verify":
        cwd = rt.cwd or Path.cwd()
        if args.operation == "mutate":
            result, code = operate_mutation(cwd, args.target, args.budget, args.seed)
        elif args.operation == "model-check":
            try:
                result, code = operate_model(cwd, args.model_file, selected_limits(args))
            except ValueError as exc:
                result, code = {"error": str(exc)}, 2
        else:
            result, code = verify_operate(
                cwd, args.operation, getattr(args, "target", ""), getattr(args, "note", "")
            )
        _emit(json.dumps(result), err=code != 0)
        return code

    if cmd == "mcp":
        from factory_cli.mcp_server import run_mcp_stdio  # noqa: PLC0415

        return run_mcp_stdio()

    if cmd == "mcp-config":
        agent = cast(AgentName, args.agent)
        cfg_out = run_mcp_config(
            agent,
            write=bool(args.write),
            force=bool(args.force),
            ctx=rt,
        )
        _emit(cfg_out.text.rstrip("\n"), err=cfg_out.exit_code != 0, secrets=())
        return cfg_out.exit_code

    if cmd == "test":
        try:
            validate_correlation_key(args.correlation_key)
        except InputRejectedError as exc:
            _emit(f"error: {exc}", err=True, secrets=())
            return EXIT_PRECONDITION

    portals = _portals_for_command(args)
    secrets = collect_known_secrets(env=rt.env, home=rt.home, portals=portals)
    try:
        for portal in portals:
            resolve_portal_key(portal, env=rt.env, home=rt.home)
    except ValueError:
        _emit("error: invalid portal MCP_KEY or API_KEY", err=True, secrets=secrets)
        return EXIT_PRECONDITION

    if cmd == "submit":
        outcome: Any = run_submit(
            args.slug,
            base_ref=args.base_ref,
            project_id=args.project_id,
            dry_run=bool(args.dry_run),
            ctx=rt,
        )
    elif cmd == "test":
        outcome = run_test(
            args.project_id,
            args.branch,
            spec_slug=args.spec_slug,
            criteria_file=args.criteria_file,
            pr_number=args.pr_number,
            correlation_key=args.correlation_key,
            ctx=rt,
        )
    elif cmd == "status":
        outcome = run_status(args.target, ctx=rt)
    elif cmd == "project":
        outcome = run_project(
            args.operation,
            portal=getattr(args, "portal", None),
            git_url=getattr(args, "git_url", None),
            name=getattr(args, "name", None),
            branch=getattr(args, "branch", None),
            ctx=rt,
        )
    elif cmd in ("approve", "reject", "retry", "archive"):
        outcome = run_action(cmd, args.target, feedback=getattr(args, "feedback", None), ctx=rt)
    elif cmd == "card":
        outcome = run_card(
            args.operation,
            card_key=getattr(args, "card_key", None),
            title=getattr(args, "title", None),
            status=getattr(args, "status", None),
            tier=getattr(args, "tier", None),
            ctx=rt,
        )
    else:
        outcome = run_doctor(ctx=rt)

    for line in outcome.lines:
        _emit(line, err=outcome.exit_code != 0, secrets=secrets)
    return int(outcome.exit_code)


def main(
    argv: Sequence[str] | None = None,
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    home: Path | None = None,
    config_path: Path | None = None,
) -> int:
    raw_args = list(argv) if argv is not None else sys.argv[1:]
    is_mcp_config = bool(raw_args and raw_args[0] == "mcp-config")
    token = _PARSE_CTX.set((env, home, is_mcp_config))
    try:
        parser = build_parser()
        try:
            args = parser.parse_args(raw_args)
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
            return EXIT_PRECONDITION if code != 0 else 0
    finally:
        _PARSE_CTX.reset(token)

    rt = RuntimeContext(cwd=cwd, env=env, home=home, config_path=config_path)
    return _finish_command(args, rt) if args.command == "finish" else _dispatch_command(args, rt)


if __name__ == "__main__":
    sys.exit(main())
