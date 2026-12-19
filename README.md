# autonomous-coding-agent
A command-line autonomous coding agent that plans, edits files, runs commands and tests inside a project workspace, with approvals and safety guardrails. Built on the Anthropic API.
# autonomous coding agent /human

A command-line coding agent. Give it a task in plain language and point it at a project folder. It explores the code, edits files, runs commands and tests, and keeps going until the task is finished or it hits a limit you set.

It uses the Anthropic Messages API with tool use. The only runtime dependency is the Python standard library.

## Quick start

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
export ANTHROPIC_API_KEY=your-key

aca run "Validate the port number in parse_config() and add tests" \
  --workspace ~/code/my-project --test-command "pytest -q"
```

Before each file write or shell command, the agent asks for approval. Pass `--auto-approve` to skip the prompts, and only do that inside a sandbox.

## Features

- **Workspace confinement.** Every path is resolved, symlinks included, and must stay inside the project folder.
- **Approval gate.** Reads run freely. Writes and commands need a yes from you.
- **Command guardrails.** Destructive patterns such as `rm -rf /`, `sudo` and disk writes are refused before anyone is asked.
- **Limits.** Step cap, per-command timeout, output truncation and file size limits.
- **Trace log.** Every step is recorded as JSON Lines in `.aca/trace.jsonl`.
- **Pluggable model backend.** The agent depends only on a small `complete()` interface.

## Project layout

```
autonomous-coding-agent-human/
├── src/acagent/    package: agent loop, tools, safety, approval, LLM client, CLI
├── tests/          pytest suite; runs offline using a scripted model and a local HTTP server
├── docs/           usage, architecture, and safety model
├── .github/        CI workflow (Python 3.9 to 3.12)
├── CHANGELOG.md
└── pyproject.toml
```

## Development

```bash
pip install -e ".[dev]"
pytest
```

## Documentation

- [docs/usage.md](docs/usage.md): install, options, tools, exit codes, trace format
- [docs/architecture.md](docs/architecture.md): components, the agent loop, how to extend
- [docs/safety.md](docs/safety.md): what the guardrails do and what they do not do

## Status

Version 0.1.0. Known limits:

- POSIX systems only, because commands run in their own process group.
- The guardrails are not a sandbox. Run unfamiliar code in a container.
- No context trimming, so very long runs can exceed the model's context window.
- Single task per run, with no resume and no git integration yet.
