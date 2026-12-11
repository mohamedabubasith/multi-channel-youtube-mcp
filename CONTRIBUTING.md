# Contributing

Thanks for helping. Issues and pull requests are welcome.

1. `uv sync --group dev`
2. Make the change; add or update a test (`tests/unit`, `tests/tools` with the fake API, `tests/contract`).
3. `uv run ruff check . && uv run pytest`
4. Open a pull request describing what changes for users.

Read [AGENTS.md](AGENTS.md) for the tool rules (naming, schemas, quota, errors). Never include real tokens, client
secrets or personal channel data in code, tests or issues.
