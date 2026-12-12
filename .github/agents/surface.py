"""What users depend on: the MCP tools, the REST API and the CLI.

  python surface.py > head.json                 dump this checkout's surface
  python surface.py --compare base.json head.json   list breaking changes; exit 1 if any

Run from the checkout to measure (it imports that checkout's mcyt). The flow-check
workflow dumps main and the PR branch and compares them, so a change that removes a
tool, a parameter, an endpoint or a command is caught without trusting a model.
"""

import asyncio
import json
import os
import subprocess
import sys

CLI = (["--help"], ["auth", "--help"], ["tools", "--help"], ["serve", "--help"], ["ab", "--help"])


def dump() -> dict:
    from mcp.client import Client

    from mcyt.config import Settings, parse_toolsets
    from mcyt.server import build_server
    from mcyt.web.api.app import create_api

    settings = Settings(toolsets=parse_toolsets("all"))

    async def tools():
        async with Client(build_server(settings)) as c:
            return (await c.list_tools()).tools

    out = {"tools": {}, "rest": {}, "cli": {}}
    for t in asyncio.run(tools()):
        out["tools"][t.name] = {
            "description": t.description,
            "input": t.input_schema,
            "output": t.output_schema,
            "read_only": t.annotations.read_only_hint if t.annotations else None,
        }
    api = create_api(build_server(settings), token="surface").openapi()
    out["rest"] = {"paths": api.get("paths", {}), "schemas": api.get("components", {}).get("schemas", {})}
    env = {**os.environ, "COLUMNS": "120"}
    for args in CLI:
        run = [sys.executable, "-c", "from mcyt.cli import main; main()", *args]
        out["cli"][" ".join(args)] = subprocess.run(run, capture_output=True, text=True, env=env).stdout
    return out


def breaking(base: dict, head: dict) -> list[str]:
    found = []
    for name, old in base["tools"].items():
        new = head["tools"].get(name)
        if new is None:
            found.append(f"MCP tool removed: {name}")
            continue
        old_in, new_in = old["input"], new["input"]
        for p in old_in.get("properties", {}):
            if p not in new_in.get("properties", {}):
                found.append(f"{name}: parameter removed: {p}")
            elif old_in["properties"][p].get("type") != new_in["properties"][p].get("type"):
                found.append(f"{name}: parameter {p} changed type")
        for p in set(new_in.get("required", [])) - set(old_in.get("required", [])):
            found.append(f"{name}: new required parameter: {p}")
        if old["read_only"] and not new["read_only"]:
            found.append(f"{name}: was read-only, now writes")
        for f in old.get("output", {}).get("properties", {}) if old.get("output") else {}:
            if f not in (new.get("output") or {}).get("properties", {}):
                found.append(f"{name}: result field removed: {f}")
    for path, methods in base["rest"]["paths"].items():
        for m in methods:
            if m not in head["rest"]["paths"].get(path, {}):
                found.append(f"REST endpoint removed: {m.upper()} {path}")
    for cmd, text in base["cli"].items():
        if text and not head["cli"].get(cmd):
            found.append(f"CLI command gone: mcyt {cmd}")
    return found


if __name__ == "__main__":
    if sys.argv[1:2] == ["--compare"]:
        base, head = (json.load(open(p)) for p in sys.argv[2:4])
        problems = breaking(base, head)
        print("\n".join(problems) or "No breaking change in tools, REST or CLI.")
        sys.exit(1 if problems else 0)
    print(json.dumps(dump(), indent=1, sort_keys=True))
