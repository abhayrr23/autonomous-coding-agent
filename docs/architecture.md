# Architecture

## Components

| Module | Responsibility |
|---|---|
| `cli.py` | Argument parsing, wiring, exit codes |
| `agent.py` | The agent loop |
| `llm.py` | Model backend: the `LLMClient` protocol and `AnthropicClient` |
| `tools.py` | Workspace confinement, the tool registry, built-in tools |
| `safety.py` | Blocked command patterns |
| `approval.py` | Approval protocol, console approver, approval prompt text |
| `trace.py` | JSON Lines event log |
| `prompts.py` | System prompt |
| `config.py` | `AgentConfig` and defaults |
| `errors.py` | `AgentError`, `LLMError`, `ToolError` |

## The loop

1. The agent sends the system prompt, the tool schemas and the message history to the model.
2. The model's reply is appended to the history as-is.
3. If the reply contains no tool calls, the run ends with status `stopped`.
4. Otherwise each tool call is handled in order:
   - `finish` records the summary and ends the run once all results are recorded.
   - A blocked shell command is refused before anyone is asked.
   - Writes and commands go through the approver unless `--auto-approve` is set.
   - The tool runs. Failures come back as tool results with `is_error` set. They are never raised, so the model can recover.
5. All tool results go back as one user message, and the loop repeats until the model finishes, stops, or reaches `--max-steps`.

## Message format

The agent uses Anthropic's tool-use format. The model sends `tool_use` blocks, and the agent answers with `tool_result` blocks that carry the matching `tool_use_id`. Content blocks from the model are kept exactly as returned.

## Extending

- **New tool:** write a handler that takes the argument dict and returns a string, raising `ToolError` for expected failures. Add a `Tool` entry in `build_tools`. If the tool changes state, add its name to `APPROVAL_REQUIRED` in `agent.py`.
- **New model backend:** implement `complete(system, messages, tools) -> LLMResponse`. `tests/fakes.py` shows a minimal implementation.
- **New approval interface:** implement `approve(tool_name, tool_input) -> bool`.

## Known limits

- The full message history is sent on every step. There is no context trimming or summarization yet, so very long runs can exceed the model's context window. Use `--max-steps` to bound a run.
- Each run handles a single task. There is no resume.
