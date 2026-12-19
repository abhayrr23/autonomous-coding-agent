from acagent.cli import main
from fakes import FakeLLM, reply, text, tool_use


def test_tools_command_lists_every_tool(capsys):
    assert main(["tools"]) == 0
    out = capsys.readouterr().out
    for name in ["list_files", "read_file", "write_file", "edit_file", "search_text", "run_command", "run_tests", "finish"]:
        assert name in out


def test_run_completes_with_auto_approve(tmp_path, capsys):
    llm = FakeLLM([
        reply(tool_use("write_file", {"path": "out.txt", "content": "hi"})),
        reply(tool_use("finish", {"summary": "wrote out.txt"})),
    ])
    code = main(["run", "make out.txt", "--workspace", str(tmp_path), "--auto-approve", "--no-trace"], llm=llm)
    captured = capsys.readouterr()
    assert code == 0
    assert (tmp_path / "out.txt").read_text() == "hi"
    assert "status: finished (steps: 2)" in captured.out
    assert "wrote out.txt" in captured.out


def test_unfinished_run_exits_with_one(tmp_path, capsys):
    llm = FakeLLM([reply(text("I am not sure."), stop_reason="end_turn")])
    code = main(["run", "do something", "--workspace", str(tmp_path), "--no-trace"], llm=llm)
    assert code == 1
    assert "status: stopped" in capsys.readouterr().out


def test_missing_api_key_is_a_usage_error(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert main(["run", "task", "--workspace", str(tmp_path)]) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err


def test_missing_workspace_is_a_usage_error(tmp_path):
    code = main(["run", "task", "--workspace", str(tmp_path / "missing"), "--no-trace"], llm=FakeLLM([]))
    assert code == 2


def test_invalid_limits_are_usage_errors(tmp_path):
    code = main(["run", "task", "-w", str(tmp_path), "--max-steps", "0", "--no-trace"], llm=FakeLLM([]))
    assert code == 2
