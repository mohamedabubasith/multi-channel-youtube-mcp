"""Put what one audit area needs into a single file, so its agent reads one file, not seventy.

Each tool call of the agent is a round trip to the model; reading the code file by file
made an audit take ten minutes. The bundle holds a map of every YouTube API call the code
makes (file:line, method, the request), and the area's own files with line numbers.

  python bundle.py <area> <out-file>
  python bundle.py fix <out-file>     the files the findings in .agent-out/audit.json name
"""

import json
import pathlib
import re
import sys

AREAS = {
    "data-api": [
        "mcyt/safety/quota.py",
        "mcyt/auth/clients.py",
        "mcyt/tools/publish.py",
        "mcyt/tools/videos.py",
    ],
    "analytics": ["mcyt/tools/analytics.py"],
    "policy": [
        "PRIVACY.md",
        "TERMS.md",
        "README.md",
        "mcyt/safety/state.py",
        "mcyt/safety/audit.py",
        "mcyt/safety/guards.py",
        "mcyt/auth/store.py",
        "mcyt/auth/oauth.py",
        "mcyt/cli.py",
        "mcyt/tools/publish.py",
    ],
}
METHOD = re.compile(r'"([a-zA-Z]+\.[a-zA-Z]+)"')


def api_map(root: pathlib.Path) -> list[str]:
    """One line per `call(...)`: where, which YouTube method, and the request built."""
    rows = []
    for path in sorted(root.glob("mcyt/**/*.py")):
        lines = path.read_text().splitlines()
        for i, line in enumerate(lines):
            if "call(" not in line or "def call" in line:
                continue
            chunk = " ".join(s.strip() for s in lines[i : i + 6])
            m = METHOD.search(chunk)
            if m:
                req = chunk[chunk.find("lambda") :][:160] if "lambda" in chunk else ""
                rows.append(f"{path.relative_to(root)}:{i + 1}  {m.group(1)}  {req}")
    return rows


def fix_files(root: pathlib.Path) -> list[str]:
    """The repo files the audit's non-ok findings point to (their `where` field)."""
    findings = json.loads((root / ".agent-out/audit.json").read_text()).get("findings", [])
    names = []
    for f in findings:
        if f.get("status") == "ok":
            continue
        for ref in re.split(r"[;,]", f.get("where", "")):
            name = ref.strip().split(":")[0].split(" ")[0]
            if name and (root / name).is_file() and name not in names:
                names.append(name)
    return names


def bundle(area: str, root: pathlib.Path) -> str:
    parts = [f"# Bundle: {area}", "", "## Every YouTube API call in the code", ""]
    parts += api_map(root)
    for name in fix_files(root) if area == "fix" else AREAS[area]:
        text = (root / name).read_text().splitlines()
        parts += ["", f"## {name}", ""]
        parts += [f"{n:4}  {line}" for n, line in enumerate(text, 1)]
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    area, out = sys.argv[1], pathlib.Path(sys.argv[2])
    out.write_text(bundle(area, pathlib.Path(".")))
    print(f"{out}: {out.stat().st_size} bytes")
