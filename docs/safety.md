# Safety model

The agent can write files and run shell commands. The layers below limit the damage, but none of them is a sandbox. For code or tasks you do not fully trust, run the agent inside a container or virtual machine.

## 1. Workspace confinement

Every path is resolved, symlinks included, and must stay inside the workspace root. Relative escapes such as `../x`, absolute paths outside the root, and symlinks that point outside are all refused. Writes inside `.git` are refused. Listing and searching skip `.git`, `.aca`, `node_modules`, `.venv` and cache folders.

## 2. Human approval

Read tools (`list_files`, `read_file`, `search_text`) run without asking. `write_file`, `edit_file` and `run_command` ask for a yes or no and show the exact change or command first. A denial goes back to the model as an error, and the model is expected to choose a different approach. `--auto-approve` turns this gate off.

When the task is read from stdin with `-`, the approval prompt has no terminal input and every action is denied. Use `--auto-approve` in that case, and only inside a sandbox.

## 3. Command guardrails

Before a command runs, `safety.py` refuses these patterns: recursive deletes of `/`, `~` or `$HOME`; `mkfs`; raw writes to disk devices; fork bombs; shutdown and reboot commands; `sudo`; and recursive permission changes on `/`. Blocked commands are refused before the approval prompt, so you are never asked to approve one.

This list is intentionally short and easy to get around, for example by putting the command in a script. Treat it as a seatbelt, not a barrier.

## 4. Limits

- `--max-steps` caps the number of model turns.
- `--command-timeout` kills a command and its child processes when it runs too long.
- Command and tool output is truncated to 10,000 characters.
- Files larger than 1 MB are not read.
- `--max-tokens` caps the length of each model reply.

## 5. Secrets

The API key is read only from `ANTHROPIC_API_KEY` and is never written to the trace. The trace does record tool inputs and outputs. Anything the agent reads, including `.env` files, can appear there, so `.aca/` is in `.gitignore` and should stay out of version control.

## Recommendations

- Run the agent in a container or VM for unfamiliar or untrusted code.
- Work on a git branch and review `git diff` before merging.
- Avoid `--auto-approve` on any machine that holds credentials you care about.
