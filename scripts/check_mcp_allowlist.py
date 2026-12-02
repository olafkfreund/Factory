#!/usr/bin/env python3
"""Report drift between the reviewed MCP allowlist and service backends.

Read Python source with the standard-library AST without loading product modules.
Compare granted server and tool names in both directions after normalizing aliases.
Checking all three services also detects unused global server records.

Usage:
    python3 scripts/check_mcp_allowlist.py --service aifactory --root /path/to/AIFactory
    python3 scripts/check_mcp_allowlist.py --self-test

Repeat --service NAME --root PATH to check multiple services. Use --allowlist to
override shared/mcp-allowlist.json. To generate a seed, supply all three service
roots, --dump, --seed-date YYYY-MM-DD and one --seed-commit NAME=SHA per service.

Exit codes:
    0 - allowlist matches, seed generated, or self-test passed
    1 - drift or self-test failure
    2 - bad invocation, unreadable input, or unsupported source expression
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
import tokenize
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from html import escape
from pathlib import Path
from typing import TypedDict

SERVICES = ("aifactory", "pfactory", "tfactory")
ALIASES = {"browser": "playwright", "graphiti": "graphiti-memory"}
TRANSPORTS = {"in-process", "stdio", "http"}
TOOL = re.compile(r"mcp__([A-Za-z0-9_-]+)__([A-Za-z0-9_*-]+)")
DISCLOSURE = (
    "Runtime CUSTOM_MCP_SERVERS, operator catalog entries and per-agent "
    "grants are not visible to this report."
)


@dataclass
class Inventory:
    servers: set[str] = field(default_factory=set)
    mcp_tools: set[str] = field(default_factory=set)
    transports: dict[str, str] = field(default_factory=dict)

    def canonical(self, aliases: dict[str, str]) -> Inventory:
        return Inventory(
            {aliases.get(server, server) for server in self.servers},
            {canonical_tool(tool, aliases) for tool in self.mcp_tools},
            {
                aliases.get(server, server): transport
                for server, transport in self.transports.items()
            },
        )


def canonical_tool(tool: str, aliases: dict[str, str]) -> str:
    match = TOOL.fullmatch(tool)
    if match is None:
        raise ValueError(f"invalid MCP tool name: {tool!r}")
    server, name = match.groups()
    return f"mcp__{aliases.get(server, server)}__{name}"


def literal(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def dict_fields(node: ast.Dict) -> dict[str, ast.expr]:
    return {
        key: value
        for key_node, value in zip(node.keys, node.values, strict=True)
        if (key := literal(key_node)) is not None
    }


def module_nodes(node: ast.AST) -> Iterator[ast.AST]:
    yield node
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
        for child in ast.iter_child_nodes(node):
            yield from module_nodes(child)


def dynamic_tool(node: ast.AST) -> bool:
    if isinstance(node, ast.JoinedStr):
        parts = [
            part.value if isinstance(part, ast.FormattedValue) else part for part in node.values
        ]
    elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        parts = [node.left, node.right]
        if isinstance(node.op, ast.Mod) and isinstance(node.right, ast.Tuple):
            parts.extend(node.right.elts)
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr != "format":
            return False
        parts = [node.func.value, *node.args, *(kw.value for kw in node.keywords)]
    else:
        return False
    return any("mcp__" in (literal(part) or "") for part in parts)


def wiring(node: ast.Assign | ast.AnnAssign, result: Inventory) -> None:
    if not isinstance(node.value, ast.Dict):
        return
    fields = dict_fields(node.value)
    transport = literal(fields.get("type"))
    if transport != "http":
        if "command" not in fields:
            return
        transport = "stdio"
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    for target in targets:
        if isinstance(target, ast.Subscript) and (server := literal(target.slice)) is not None:
            result.servers.add(server)
            result.transports[server] = transport


def scan(source: str, path: Path, result: Inventory) -> None:
    tree = ast.parse(source, filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.expr) and dynamic_tool(node):
            raise ValueError(f"{path}:{node.lineno}: dynamically constructed MCP tool name")
        if (value := literal(node)) is not None and (tool := TOOL.fullmatch(value)):
            result.servers.add(tool[1])
            result.mcp_tools.add(value)
        if isinstance(node, ast.Dict):
            entries = dict_fields(node).get("mcp_servers")
            if isinstance(entries, ast.List):
                result.servers.update(
                    entry for item in entries.elts if (entry := literal(item)) is not None
                )
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            wiring(node, result)

    for node in module_nodes(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
        if name != "MCPCatalogEntry":
            continue
        kwargs = {kw.arg: kw.value for kw in node.keywords}
        server = literal(kwargs.get("id"))
        if server is None:
            raise ValueError(f"{path}:{node.lineno}: non-constant MCPCatalogEntry id")
        transport = literal(kwargs["transport"]) if "transport" in kwargs else "stdio"
        if transport is None or transport not in TRANSPORTS:
            raise ValueError(f"{path}:{node.lineno}: invalid MCPCatalogEntry transport")
        result.servers.add(server)
        result.transports[server] = transport


def raise_walk_error(error: OSError) -> None:
    raise error


def read_inventory(root: Path) -> Inventory:
    backend = root / "apps" / "backend"
    result = Inventory()
    found_source = False
    for directory, subdirs, filenames in os.walk(backend, onerror=raise_walk_error):
        subdirs[:] = sorted(
            name for name in subdirs if name != "tests" and not name.startswith("test_")
        )
        for name in sorted(filenames):
            if not name.endswith(".py") or name.startswith("test_"):
                continue
            found_source = True
            path = Path(directory) / name
            with tokenize.open(path) as source:
                scan(source.read(), path, result)
    if not found_source:
        raise ValueError(f"{backend}: no backend Python source found")
    return result


def object_fields(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object in the allowlist")
    return dict(value)


def names(value: object) -> set[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError("expected a JSON list of names in the allowlist")
    return set(value)


def read_allowlist(path: Path) -> tuple[dict[str, str], set[str], dict[str, Inventory]]:
    document = object_fields(json.loads(path.read_text(encoding="utf-8")))
    if type(document.get("version")) is not int or document["version"] != 1:
        raise ValueError("expected MCP allowlist version 1")
    aliases: dict[str, str] = {}
    for alias, canonical in object_fields(document["aliases"]).items():
        if not isinstance(canonical, str):
            raise ValueError(f"invalid canonical server for alias {alias!r}")
        aliases[alias] = canonical
    servers = set(object_fields(document["servers"]))
    services = object_fields(document["services"])
    listed = {}
    for service in SERVICES:
        fields = object_fields(services[service])
        listed[service] = Inventory(names(fields["servers"]), names(fields["mcp_tools"]))
    return aliases, servers, listed


Finding = tuple[str, str, str, str]


def compare(
    actual: dict[str, Inventory], listed: dict[str, Inventory], servers: set[str]
) -> list[Finding]:
    findings: list[Finding] = []
    used: set[str] = set()
    for service, inventory in sorted(actual.items()):
        used.update(inventory.servers)
        expected = listed[service]
        for kind, seen, allowed in (
            ("server", inventory.servers, expected.servers),
            ("tool", inventory.mcp_tools, expected.mcp_tools),
        ):
            findings.extend((service, "drift", kind, name) for name in sorted(seen - allowed))
            findings.extend((service, "stale", kind, name) for name in sorted(allowed - seen))
    findings.extend(("all", "drift", "server record", name) for name in sorted(used - servers))
    if set(actual) == set(SERVICES):
        findings.extend(("all", "stale", "server record", name) for name in sorted(servers - used))
    return findings


def compare_raw(
    actual: dict[str, Inventory],
    listed: dict[str, Inventory],
    servers: set[str],
    aliases: dict[str, str],
) -> list[Finding]:
    """Canonicalise both sides through the same aliases, then compare."""
    return compare(
        {svc: inventory.canonical(aliases) for svc, inventory in actual.items()},
        {svc: inventory.canonical(aliases) for svc, inventory in listed.items()},
        {aliases.get(server, server) for server in servers},
    )


class ServiceEntry(TypedDict):
    servers: list[str]
    mcp_tools: list[str]


class ServerEntry(TypedDict):
    transport: str
    owner: str
    reviewed: str
    reason: str


def dump(actual: dict[str, Inventory], seed_date: str, commits: dict[str, str]) -> str:
    services: dict[str, ServiceEntry] = {}
    transports: dict[str, str] = {}
    for service, inventory in actual.items():
        services[service] = {
            "servers": sorted(inventory.servers),
            "mcp_tools": sorted(inventory.mcp_tools),
        }
        for server in inventory.servers:
            if server in (service, "investigate"):
                transports[server] = "in-process"
            elif server in inventory.transports:
                transports[server] = inventory.transports[server]
            else:
                transports.setdefault(server, "stdio")
    servers: dict[str, ServerEntry] = {
        server: {
            "transport": transport,
            "owner": "olafkfreund",
            "reviewed": seed_date,
            "reason": "seeded from dev; not yet reviewed",
        }
        for server, transport in transports.items()
    }
    return json.dumps(
        {
            "version": 1,
            "aliases": ALIASES,
            "servers": servers,
            "services": services,
            "seed": {"date": seed_date, "commits": commits},
        },
        sort_keys=True,
        indent=2,
    )


def emit(message: str) -> None:
    print(message)  # noqa: T201


def report(findings: list[Finding]) -> int:
    emit("| Service | Result | Kind | Name |\n| --- | --- | --- | --- |")
    for service, result, kind, name in findings:
        cell = escape(name).replace("|", "&#124;").replace("`", "&#96;").replace("\n", "&#10;")
        emit(f"| {service} | {result} | {kind} | <code>{cell}</code> |")
    if not findings:
        emit("| | Match | | |")
    emit(f"\n{DISCLOSURE}")
    return int(bool(findings))


def self_test() -> int:
    path = Path("self-test.py")
    inventory = Inventory()
    scan(
        """
grants = ["mcp__browser__open"]
settings = {"mcp_servers": ["context7"]}
catalog = [MCPCatalogEntry(id="github"), MCPCatalogEntry(id="gcp", transport="http")]
def agent():
    grants = ["mcp__aifactory__web_fetch"]
    grants.append("mcp__investigate__*")
    servers["graphiti-memory"] = {"type": "http", "url": url}
    servers["stdio-wire"] = {"command": "launcher"}
    return MCPCatalogEntry(id=operator_id)
""",
        path,
        inventory,
    )
    actual = dict.fromkeys(SERVICES, Inventory())
    actual["aifactory"] = inventory.canonical(ALIASES)
    sample = json.loads(dump(actual, "2026-12-02", {}))
    listed = dict.fromkeys(SERVICES, Inventory())
    listed["aifactory"] = Inventory(
        {
            "playwright",
            "context7",
            "github",
            "gcp",
            "graphiti-memory",
            "stdio-wire",
            "aifactory",
            "investigate",
        },
        {"mcp__playwright__open", "mcp__aifactory__web_fetch", "mcp__investigate__*"},
    )
    expected = listed["aifactory"]
    servers = expected.servers
    cases = {
        "literal inventory and alias did not match": not compare(actual, listed, servers),
        "dump has incorrect transport": {
            key: record["transport"] for key, record in sample["servers"].items()
        }
        == {
            "aifactory": "in-process",
            "context7": "stdio",
            "gcp": "http",
            "github": "stdio",
            "graphiti-memory": "http",
            "investigate": "in-process",
            "playwright": "stdio",
            "stdio-wire": "stdio",
        },
        "inventory tool drift not detected": compare(
            actual,
            {
                **listed,
                "aifactory": Inventory(servers, expected.mcp_tools - {"mcp__playwright__open"}),
            },
            servers,
        )
        == [("aifactory", "drift", "tool", "mcp__playwright__open")],
        "stale service tool not detected": compare(
            actual,
            {
                **listed,
                "aifactory": Inventory(servers, expected.mcp_tools | {"mcp__playwright__stale"}),
            },
            servers,
        )
        == [("aifactory", "stale", "tool", "mcp__playwright__stale")],
        "service server drift not detected": compare(
            actual,
            {**listed, "aifactory": Inventory(servers - {"github"}, expected.mcp_tools)},
            servers,
        )
        == [("aifactory", "drift", "server", "github")],
        "stale service server not detected": compare(
            actual,
            {**listed, "aifactory": Inventory(servers | {"unused"}, expected.mcp_tools)},
            servers | {"unused"},
        )
        == [
            ("aifactory", "stale", "server", "unused"),
            ("all", "stale", "server record", "unused"),
        ],
        "allowlist-side alias not applied": not compare_raw(
            {**dict.fromkeys(SERVICES, Inventory()), "aifactory": inventory},
            {
                **listed,
                "aifactory": Inventory(
                    (servers - {"playwright"}) | {"browser"},
                    (expected.mcp_tools - {"mcp__playwright__open"}) | {"mcp__browser__open"},
                ),
            },
            (servers - {"playwright"}) | {"browser"},
            ALIASES,
        ),
        "missing server record not detected": compare(actual, listed, servers - {"context7"})
        == [("all", "drift", "server record", "context7")],
        "orphan server record not detected": compare(actual, listed, servers | {"orphan"})
        == [("all", "stale", "server record", "orphan")],
    }
    for source in (
        'f"mcp__browser__{tool}"',
        "f\"{'mcp__browser__'}{tool}\"",
        '"mcp__browser__" + tool',
        '"mcp__browser__%s" % tool',
        '"%s%s" % ("mcp__browser__", tool)',
        '"mcp__browser__{}".format(tool)',
        "MCPCatalogEntry(id=operator_id)",
    ):
        try:
            scan(source, path, Inventory())
        except ValueError as error:
            cases[f"source error missing file and line for {source}"] = str(error).startswith(
                f"{path}:1:"
            )
        else:
            cases[f"unreadable source accepted: {source}"] = False
    failures = [message for message, passed in cases.items() if not passed]
    for message in failures:
        emit(f"self-test FAILED: {message}")
    if not failures:
        emit("self-test OK")
    return int(bool(failures))


def seed_commits(entries: list[str]) -> dict[str, str]:
    commits: dict[str, str] = {}
    for entry in entries:
        service, _, sha = entry.partition("=")
        if service not in SERVICES or service in commits or not re.fullmatch("[a-f0-9]{40}", sha):
            raise ValueError(f"invalid or duplicate --seed-commit: {entry!r}")
        commits[service] = sha
    if set(commits) != set(SERVICES):
        raise ValueError("--dump requires one --seed-commit NAME=SHA for every service")
    return commits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--service", choices=SERVICES, action="append", default=[])
    parser.add_argument("--root", type=Path, action="append", default=[])
    parser.add_argument(
        "--allowlist",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "shared" / "mcp-allowlist.json",
    )
    parser.add_argument("--dump", action="store_true")
    parser.add_argument("--seed-date")
    parser.add_argument("--seed-commit", action="append", default=[])
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.service or len(args.service) != len(args.root):
        parser.error("supply one --root for each --service")
    if len(set(args.service)) != len(args.service):
        parser.error("services must be unique")

    try:
        roots = dict(zip(args.service, args.root, strict=True))
        if args.dump:
            if set(roots) != set(SERVICES) or not args.seed_date:
                raise ValueError("--dump requires all service roots and --seed-date YYYY-MM-DD")
            seed_date = date.fromisoformat(args.seed_date).isoformat()
            if seed_date != args.seed_date:
                raise ValueError("--seed-date must use YYYY-MM-DD")
            commits = seed_commits(args.seed_commit)
            emit(
                dump(
                    {svc: read_inventory(roots[svc]).canonical(ALIASES) for svc in SERVICES},
                    seed_date,
                    commits,
                )
            )
            return 0
        aliases, servers, listed = read_allowlist(args.allowlist)
        actual = {svc: read_inventory(root) for svc, root in roots.items()}
        return report(compare_raw(actual, listed, servers, aliases))
    except (KeyError, OSError, SyntaxError, ValueError) as error:
        sys.stderr.write(f"ERROR: {error}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
