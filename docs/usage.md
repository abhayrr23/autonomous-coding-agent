# Usage

## Requirements

- Python 3.9 or newer
- An Anthropic API key
- A POSIX shell (Linux or macOS) for `run_command` and `run_tests`

## Install

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```

## Configure

```bash
export ANTHROPIC_API_KEY=your-key
export ACA_MODEL=claude-sonnet-5-5   # optional; this is the default
```

## Run a task

```bash
aca run "Add a --verbose flag to the CLI and cover it with a test" \
  --workspace ~/code/my-project \
  --test-command "pytest -q"
```

The agent prints each step to stderr. Before it writes a file or runs a command, it shows the action and asks `Allow? [y/N]`. Pass `--auto-approve` to skip the prompts, and only do that inside a sandbox.

When the task text is read from stdin (`aca run -`), the approval prompts cannot be answered, so every write and command is denied unless `--auto-approve` is set.

## Options

| Option | Default | Meaning |
|---|---|---|
| `-w, --workspace` | current directory | Folder the agent may read and change |
| `--model` | `claude-sonnet-5-5` or `$ACA_MODEL` | Model name |
| `--max-steps` | 25 | Maximum model turns before the run stops |
| `--max-tokens` | 4096 | Maximum tokens in each model reply |
| `--test-command` | none | Command for `run_tests`, such as `pytest -q` |
| `--command-timeout` | 120 | Seconds before a command is killed |
| `--auto-approve` | off | Do not ask before writing files or running commands |
| `--no-trace` | off | Do not write `.aca/trace.jsonl` |

## Tools the agent can call

| Tool | Needs approval | Purpose |
|---|---|---|
| `list_files` | no | List files, skipping VCS and dependency folders |
| `read_file` | no | Read a text file with line numbers, optionally a range |
| `search_text` | no | Regular-expression search across the workspace |
| `write_file` | yes | Create or overwrite a file |
| `edit_file` | yes | Replace one exact, unique occurrence of text |
| `run_command` | yes | Run a shell command in the workspace |
| `run_tests` | no | Run the configured test command |
| `finish` | no | End the run with a summary |

`aca tools` prints the same list with descriptions.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | The agent finished |
| 1 | The run ended without finishing (model stopped, or step limit reached) |
| 2 | Usage or configuration error |
| 3 | The model backend failed (unreachable, or an HTTP error) |
| 130 | Interrupted with Ctrl-C |

## Trace file

Each run appends JSON Lines to `<workspace>/.aca/trace.jsonl`. Every line has a `ts` timestamp and an `event` field:

- `task_started`: task text, model, workspace, step limit
- `model_response`: step number, stop reason, the model's text, tool-call count
- `tool_call`: tool name, input, whether it failed, and the start of its output
- `task_finished`: final status, step count, summary

Trace contents can include anything the agent read, so keep the file private.
