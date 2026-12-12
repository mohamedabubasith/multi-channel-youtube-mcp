# Contributing

Thanks for helping. Issues and pull requests are welcome.

1. `uv sync --group dev`
2. Make the change; add or update a test (`tests/unit`, `tests/tools` with the fake API, `tests/contract`).
3. `uv run ruff check . && uv run pytest`
4. Open a pull request describing what changes for users.

Read [AGENTS.md](AGENTS.md) for the tool rules (naming, schemas, quota, errors). Never include real tokens, client
secrets or personal channel data in code, tests or issues.

## Docs-watch and flow-check agents

Two opencode agents keep the project current. Both run on GitHub Actions with a free
opencode Zen model (`opencode/big-pickle`); an `OPENCODE_API_KEY` secret is used if set.

- **Docs watch** (`.github/workflows/docs-watch.yml`, daily and by hand), in order:
  1. `sources.py` fetches YouTube's official API revision histories, developer policies and
     terms (Google hosts only). Three read-only agents audit the repo at once, one per area
     (Data API, Analytics, policies), each writing findings (`ok`, `outdated` or
     `policy-risk`, with importance) with an exact quote from its pages.
  2. The audits are merged and `audit_gate.py` drops every finding whose quote is not really in the official page.
  3. Only if a finding is left, a second agent fixes just those findings.
  4. The workflow formats the change, runs the tests and checks only allowed paths changed.
  5. It opens a pull request labelled `docs-watch` (and `important` when a finding is high),
     with the audit and a report of each change and its source. It skips the day while one of
     its pull requests is still open.
- **Flow check** (`.github/workflows/flow-check.yml`, after each docs-watch pull request, or by
  hand with a pull request number): runs the tests, compares main and the branch for breaking
  changes to MCP tools, REST endpoints and CLI commands (`.github/agents/surface.py`), and asks a
  read-only agent which user flows the diff touches. It comments the verdict and labels the pull
  request `flow-safe` or `flow-breaks`. A docs-watch pull request labelled `important` is
  merged once it is safe and CI passes; every other pull request is left for a person.

The agents have no internet, no shell beyond read-only git, and no write token. Only a patch
limited to `mcyt/`, `tests/`, `docs/`, `examples/` and the top-level docs reaches the job that
pushes. Their rules and prompts are in `.github/agents/`.
