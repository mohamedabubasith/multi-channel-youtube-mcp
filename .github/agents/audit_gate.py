"""Check the docs-audit agent's findings before anything is changed.

A finding counts only if its quote really is in the official page it names: a model
cannot invent a YouTube change and have it acted on.

  python audit_gate.py <.agent-out> <.agent-sources>

Rewrites audit.json with the findings that hold up, appends to the step summary, and
prints needs_change=<true|false> and important=<true|false> for $GITHUB_OUTPUT.
"""

import json
import pathlib
import sys


def squash(text: str) -> str:
    return " ".join(text.lower().split())


def gate(audit: dict, sources: dict[str, str]) -> tuple[list, list]:
    """Return (kept findings, dropped findings). ok findings are kept as they are."""
    kept, dropped = [], []
    for f in audit.get("findings", []):
        if f.get("status") == "ok":
            kept.append(f)
            continue
        page = next((t for t in sources.values() if t.startswith(f"SOURCE: {f.get('source_url', '')}\n")), "")
        quote = squash(f.get("quote", ""))
        (kept if len(quote) >= 20 and quote in squash(page) else dropped).append(f)
    return kept, dropped


if __name__ == "__main__":
    out, src = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    sources = {p.name: p.read_text() for p in src.glob("*.txt")}
    try:
        audit = json.loads((out / "audit.json").read_text())
    except (OSError, ValueError):
        audit = {"findings": []}
        print("::warning::The audit wrote no readable audit.json; nothing will be changed.", file=sys.stderr)
    kept, dropped = gate(audit, sources)
    (out / "audit.json").write_text(json.dumps({"findings": kept}, indent=1))
    act = [f for f in kept if f.get("status") != "ok"]
    lines = ["## Audit against YouTube's official docs", ""]
    lines += [f"- **{f['status']}** ({f.get('importance')}) {f.get('topic')}: `{f.get('where')}`" for f in act]
    lines += [f"- ok: {f.get('topic')}" for f in kept if f.get("status") == "ok"]
    lines += [f"- dropped (quote not found in {f.get('source_url')}): {f.get('topic')}" for f in dropped]
    (out / "gate.md").write_text("\n".join(lines) + "\n")
    print(f"needs_change={'true' if act else 'false'}")
    print(f"important={'true' if any(f.get('importance') == 'high' for f in act) else 'false'}")
