import pytest

from acagent.safety import check_command
from acagent.tools import Workspace, build_tools


def registry_for(root, **kwargs):
    return build_tools(Workspace(root), **kwargs)


def test_write_then_read_round_trip(tmp_path):
    tools = registry_for(tmp_path)
    written = tools.run("write_file", {"path": "src/app.py", "content": "print('hi')\n"})
    assert not written.is_error
    assert "Created src/app.py" in written.content
    read = tools.run("read_file", {"path": "src/app.py"})
    assert not read.is_error
    assert "     1\tprint('hi')" in read.content


def test_paths_cannot_escape_the_workspace(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    tools = registry_for(project)
    for path in ["../secret.txt", "/etc/passwd"]:
        outcome = tools.run("read_file", {"path": path})
        assert outcome.is_error and "outside the workspace" in outcome.content
    outcome = tools.run("write_file", {"path": "../escape.txt", "content": "x"})
    assert outcome.is_error
    assert not (tmp_path / "escape.txt").exists()


def test_symlink_pointing_outside_is_not_followed(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (tmp_path / "secret.txt").write_text("nope")
    (project / "link.txt").symlink_to(tmp_path / "secret.txt")
    tools = registry_for(project)
    assert tools.run("read_file", {"path": "link.txt"}).is_error
    search = tools.run("search_text", {"pattern": "nope"})
    assert "nope" not in search.content


def test_git_directory_is_not_writable(tmp_path):
    (tmp_path / ".git").mkdir()
    outcome = registry_for(tmp_path).run("write_file", {"path": ".git/config", "content": "x"})
    assert outcome.is_error and ".git" in outcome.content


def test_edit_replaces_a_unique_match(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\ny = 2\n")
    outcome = registry_for(tmp_path).run("edit_file", {"path": "a.py", "old_str": "y = 2", "new_str": "y = 3"})
    assert not outcome.is_error
    assert (tmp_path / "a.py").read_text() == "x = 1\ny = 3\n"


def test_edit_refuses_an_ambiguous_match(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\nx = 1\n")
    outcome = registry_for(tmp_path).run("edit_file", {"path": "a.py", "old_str": "x = 1", "new_str": "x = 2"})
    assert outcome.is_error and "matches 2 places" in outcome.content
    assert (tmp_path / "a.py").read_text() == "x = 1\nx = 1\n"


def test_edit_refuses_text_that_is_not_present(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n")
    outcome = registry_for(tmp_path).run("edit_file", {"path": "a.py", "old_str": "zzz", "new_str": "q"})
    assert outcome.is_error and "was not found" in outcome.content


def test_read_file_returns_only_the_requested_range(tmp_path):
    (tmp_path / "f.txt").write_text("alpha\nbeta\ngamma\n")
    outcome = registry_for(tmp_path).run("read_file", {"path": "f.txt", "start_line": 2, "end_line": 3})
    assert "     2\tbeta" in outcome.content
    assert "alpha" not in outcome.content


def test_list_files_skips_vcs_and_caches(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("ref")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "main.pyc").write_bytes(b"")
    outcome = registry_for(tmp_path).run("list_files", {})
    assert outcome.content == "src/main.py"


def test_search_text_reports_file_and_line(tmp_path):
    (tmp_path / "lib.py").write_text("import os\n\ndef add(a, b):\n    return a + b\n")
    outcome = registry_for(tmp_path).run("search_text", {"pattern": r"def \w+"})
    assert outcome.content == "lib.py:3: def add(a, b):"


def test_run_command_reports_output_and_exit_code(tmp_path):
    outcome = registry_for(tmp_path).run("run_command", {"command": "echo hello"})
    assert not outcome.is_error
    assert "hello" in outcome.content and "exit code: 0" in outcome.content


def test_run_command_nonzero_exit_is_an_error(tmp_path):
    outcome = registry_for(tmp_path).run("run_command", {"command": "echo boom >&2; exit 3"})
    assert outcome.is_error
    assert "exit code: 3" in outcome.content and "boom" in outcome.content


def test_run_command_runs_in_the_workspace(tmp_path):
    (tmp_path / "marker.txt").write_text("")
    outcome = registry_for(tmp_path).run("run_command", {"command": "ls"})
    assert "marker.txt" in outcome.content


def test_run_command_is_killed_on_timeout(tmp_path):
    outcome = registry_for(tmp_path, command_timeout=1).run("run_command", {"command": "sleep 30"})
    assert outcome.is_error and "timed out" in outcome.content


@pytest.mark.parametrize("command", [
    "rm -rf /",
    "rm -rf ~",
    "rm -rf ~/",
    "sudo ls",
    "shutdown -h now",
    "mkfs.ext4 /dev/sda1",
    "dd if=/dev/zero of=/dev/sda",
    ":(){ :|:& };:",
])
def test_dangerous_commands_are_blocked(command):
    assert check_command(command) is not None


@pytest.mark.parametrize("command", ["pytest -q", "rm -rf build", "git status", "python -m json.tool x.json"])
def test_ordinary_commands_are_allowed(command):
    assert check_command(command) is None


def test_registry_refuses_blocked_commands(tmp_path):
    outcome = registry_for(tmp_path).run("run_command", {"command": "sudo ls"})
    assert outcome.is_error and "refused" in outcome.content


def test_run_tests_needs_a_configured_command(tmp_path):
    outcome = registry_for(tmp_path).run("run_tests", {})
    assert outcome.is_error and "--test-command" in outcome.content


def test_run_tests_runs_the_configured_command(tmp_path):
    outcome = registry_for(tmp_path, test_command="echo 3 passed").run("run_tests", {})
    assert not outcome.is_error and "3 passed" in outcome.content


def test_unknown_tool_is_reported(tmp_path):
    outcome = registry_for(tmp_path).run("format_disk", {})
    assert outcome.is_error and "Unknown tool" in outcome.content


def test_missing_argument_is_reported_not_raised(tmp_path):
    outcome = registry_for(tmp_path).run("read_file", {})
    assert outcome.is_error and "'path' is required" in outcome.content
