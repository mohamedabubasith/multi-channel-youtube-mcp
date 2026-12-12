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

- **Docs watch** (`.github/workflows/docs-watch.yml`, daily and by hand): fetches YouTube's
  official API revision histories, developer policies and terms (`.github/agents/sources.py`,
  Google hosts only), lets the agent fix what in the repo is out of date, runs the tests, and
  opens a pull request labelled `docs-watch` with a report of each change and its source.
  It skips the day while one of its pull requests is still open.
- **Flow check** (`.github/workflows/flow-check.yml`, after each docs-watch pull request, or by
  hand with a pull request number): runs the tests, compares main and the branch for breaking
  changes to MCP tools, REST endpoints and CLI commands (`.github/agents/surface.py`), and asks a
  read-only agent which user flows the diff touches. It comments the verdict and labels the pull
  request `flow-safe` or `flow-breaks`. A person always merges.

The agents have no internet, no shell beyond read-only git, and no write token. Only a patch
limited to `mcyt/`, `tests/`, `docs/`, `examples/` and the top-level docs reaches the job that
pushes. Their rules and prompts are in `.github/agents/`.
