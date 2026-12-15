"""Command line: `multi-channel-youtube-mcp` runs the server; `mcyt` manages channels and checks the setup."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .config import ALL_TOOLSETS, client_secret_path, config_dir, data_dir, load_settings


def _serve(args: argparse.Namespace) -> None:
    from .server import build_server

    settings = load_settings(toolsets=args.toolsets, read_only=True if args.read_only else None)
    if args.transport == "stdio":
        build_server(settings).run("stdio")
    else:
        from .web.serve import oauth_provider, serve

        provider = oauth_provider()
        kw = {"auth_server_provider": provider, "auth": provider.settings} if provider else {}
        serve(build_server(settings, **kw), args.host, args.port, provider)


def _serve_parser(p: argparse.ArgumentParser) -> None:
    p.add_argument("--toolsets", help=f"Comma list: {', '.join(ALL_TOOLSETS)}, all (default: core)")
    p.add_argument("--read-only", action="store_true", help="Hide every tool that changes anything on YouTube")
    p.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)


def serve_main() -> None:
    p = argparse.ArgumentParser(prog="multi-channel-youtube-mcp", description="Run the MCP server.")
    p.add_argument("--version", action="version", version=__version__)
    _serve_parser(p)
    _serve(p.parse_args())


def main() -> None:
    p = argparse.ArgumentParser(prog="mcyt", description="Multi-channel YouTube MCP: channels and setup.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    auth = sub.add_parser("auth", help="Add, list or remove channels").add_subparsers(dest="action", required=True)
    a = auth.add_parser("add", help="Sign in a channel in the browser and save it under an alias")
    a.add_argument("alias")
    a.add_argument("--revenue", action="store_true", help="Also allow revenue (monetary) analytics")
    a.add_argument("--members", action="store_true", help="Also allow reading channel members (memberships)")
    a.add_argument("--no-browser", action="store_true", help="Print the sign-in link instead of opening it")
    auth.add_parser("list", help="List added channels")
    auth.add_parser("export", help="Print one secret line with all logins, to move them to a server")
    auth.add_parser("import", help="Read a line from `mcyt auth export` (stdin) and save those logins here")
    r = auth.add_parser(
        "remove",
        help="Forget a channel here: delete its saved login and its local data",
    )
    r.add_argument("alias")
    r.add_argument(
        "--revoke",
        action="store_true",
        help="Also cancel the login at Google. Signs out every machine that imported it (e.g. your server).",
    )

    sub.add_parser("doctor", help="Check the setup")
    sub.add_parser("quota", help="Show today's quota use")
    t = sub.add_parser("tools", help="List the tools a given setup exposes")
    t.add_argument("--toolsets")
    t.add_argument("--read-only", action="store_true")
    t.add_argument("--markdown", action="store_true", help="Print the full tool reference (docs/TOOLS.md)")
    ab = sub.add_parser("ab", help="A/B tests").add_subparsers(dest="action", required=True)
    ab.add_parser("tick", help="Rotate tests whose window is over (run hourly from cron)")
    _serve_parser(sub.add_parser("serve", help="Run the MCP server (same as multi-channel-youtube-mcp)"))

    args = p.parse_args()
    try:
        {"auth": _auth, "ab": _ab, "doctor": _doctor, "quota": _quota, "tools": _tools, "serve": _serve}[args.cmd](args)
    except Exception as e:  # noqa: BLE001 - CLI shows one clear line, not a traceback
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)


def _auth(args: argparse.Namespace) -> None:
    from .auth.store import load_accounts, remove_account, validate_alias

    if args.action == "add":
        from .auth.oauth import sign_in

        acc = sign_in(args.alias, monetary=args.revenue, members=args.members, open_browser=not args.no_browser)
        print(f"Added '{acc.alias}': {acc.title} ({acc.channel_id})")
    elif args.action == "export":
        from .auth.store import export_bundle

        print(export_bundle())
        print(
            "This text is a secret (it can act as your channels). Paste it only into `mcyt auth import`.",
            file=sys.stderr,
        )
    elif args.action == "import":
        from .auth.store import import_bundle

        print("Paste the text from `mcyt auth export`, then press Enter on an empty line:", file=sys.stderr)
        lines = []
        for ln in sys.stdin:
            if not ln.strip():
                if lines:
                    break
                continue
            lines.append(ln)
        print("Imported: " + ", ".join(import_bundle("".join(lines))))
    elif args.action == "list":
        accs = load_accounts()
        if not accs:
            print("No channels yet. Run: mcyt auth add <alias>")
        for acc in accs.values():
            print(f"{acc.alias:16} {acc.channel_id}  {acc.title}")
    else:
        alias = validate_alias(args.alias)
        print(
            f"Removed '{alias}' and its local data" + (" (login cancelled at Google)." if args.revoke else ".")
            if remove_account(alias, revoke=args.revoke)
            else f"No channel named '{alias}'."
        )


def _ab(_: argparse.Namespace) -> None:
    import asyncio

    from .server import build_server
    from .tools.abtest import tick

    build_server(load_settings())  # sets the runtime limits
    for line in asyncio.run(tick()) or ["Nothing to do."]:
        print(line)


def _doctor(_: argparse.Namespace) -> None:
    from .auth.store import load_accounts, load_token

    ok = True
    print(f"version        {__version__}")
    print(f"config dir     {config_dir()}")
    print(f"data dir       {data_dir()}")
    cs = client_secret_path()
    if cs.exists():
        kind = next(iter(json.loads(cs.read_text())), "?")
        print(f"oauth client   found ({kind})" + ("" if kind == "installed" else "  <- should be a 'Desktop app'"))
    else:
        ok = False
        print(f"oauth client   MISSING: save the Desktop-app client JSON as {cs}")
    accs = load_accounts()
    print(f"channels       {len(accs)}")
    for acc in accs.values():
        has = bool(load_token(acc.alias))
        ok &= has
        print(f"  {acc.alias:14} {'login saved' if has else 'NO LOGIN: run mcyt auth add ' + acc.alias}")
    print("status         " + ("OK" if ok else "needs attention"))


def _quota(_: argparse.Namespace) -> None:
    from .auth.oauth import project_id
    from .safety.quota import status

    print(json.dumps(status(project_id(), load_settings().limits), indent=2))


async def tools_markdown() -> str:
    """docs/TOOLS.md, generated from the live tool list so it never drifts from the code."""
    from mcp.client import Client

    from .config import ALL_TOOLSETS, Settings
    from .server import build_server
    from .tools._registry import SPECS

    spec = {s.name: s for s in SPECS}
    async with Client(build_server(Settings(toolsets=ALL_TOOLSETS))) as c:
        tools = (await c.list_tools()).tools
    out = ["# Tool reference\n\n", "Generated by `mcyt tools --markdown > docs/TOOLS.md`; do not edit by hand.\n"]
    for ts in ALL_TOOLSETS:
        out.append(f"\n## Toolset `{ts}`{' (default)' if ts == 'core' else ''}\n")
        for t in (t for t in tools if spec[t.name].toolset == ts):
            kind = "writes" if spec[t.name].write else "read-only"
            out.append(f"\n### `{t.name}` - {t.title} ({kind})\n\n{' '.join((t.description or '').split())}\n")
            props, req = t.input_schema.get("properties", {}), set(t.input_schema.get("required", []))
            if props:
                out.append("\n| Parameter | Type | Default | Description |\n|---|---|---|---|\n")
                for k, v in props.items():
                    typ = "/".join(map(str, v["enum"])) if "enum" in v else v.get("type", "")
                    if typ == "array":
                        typ = f"list of {v.get('items', {}).get('type', '')}"
                    dflt = "required" if k in req else f"`{json.dumps(v.get('default'))}`"
                    desc = v.get("description", "").replace("|", "\\|")
                    out.append(f"| `{k}` | {typ} | {dflt} | {desc} |\n")
    return "".join(out)


def _tools(args: argparse.Namespace) -> None:
    from .server import selected

    settings = load_settings(toolsets=args.toolsets, read_only=True if args.read_only else None)
    if args.markdown:
        import asyncio

        print(asyncio.run(tools_markdown()), end="")
        return
    for s in sorted(selected(settings), key=lambda s: s.name):
        print(f"{s.name:28} [{s.toolset}] {'write' if s.write else 'read'}  {s.title}")
