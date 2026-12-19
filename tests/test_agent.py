import json

import pytest

from acagent.agent import Agent
from acagent.config import AgentConfig
from acagent.errors import LLMError
from acagent.tools import Workspace, build_tools
from fakes import FakeLLM, reply, text, tool_use


class RecordingApprover:
    def __init__(self, answer: bool = True) -> None:
        self.answer = answer
        self.asked = []

    def approve(self, tool_name, tool_input):
        self.asked.append(tool_name)
        return self.answer


def make_agent(tmp_path, responses, *, approver=None, **overrides):
    config = AgentConfig(workspace=tmp_path, trace=False, **overrides)
    llm = FakeLLM(responses)
    tools = build_tools(Workspace(tmp_path), command_timeout=config.command_timeout, test_command=config.test_command)
    return Agent(llm, tools, config, approver=approver), llm


def test_writes_a_file_then_finishes(tmp_path):
    agent, llm = make_agent(tmp_path, [
        reply(tool_use("write_file", {"path": "hello.py", "content": "print('hi')\n"}, call_id="t1")),
        reply(tool_use("finish", {"summary": "Created hello.py"}, call_id="t2")),
    ], auto_approve=True)
    result = agent.run("Create hello.py")
    assert result.success
    assert result.summary == "Created hello.py"
    assert result.steps == 2
    assert (tmp_path / "hello.py").read_text() == "print('hi')\n"
    tool_result = llm.calls[1]["messages"][-1]["content"][0]
    assert tool_result["tool_use_id"] == "t1"
    assert tool_result["is_error"] is False
    assert "Created hello.py" in tool_result["content"]


def test_reads_run_without_asking_but_writes_do_ask(tmp_path):
    (tmp_path / "a.txt").write_text("hello")
    approver = RecordingApprover(answer=True)
    agent, _ = make_agent(tmp_path, [
        reply(tool_use("read_file", {"path": "a.txt"})),
        reply(tool_use("write_file", {"path": "b.txt", "content": "copy"})),
        reply(tool_use("finish", {"summary": "copied"})),
    ], approver=approver)
    agent.run("copy a.txt to b.txt")
    assert approver.asked == ["write_file"]
    assert (tmp_path / "b.txt").read_text() == "copy"


def test_denied_write_is_not_executed(tmp_path):
    agent, llm = make_agent(tmp_path, [
        reply(tool_use("write_file", {"path": "x.txt", "content": "nope"}, call_id="t1")),
        reply(tool_use("finish", {"summary": "could not write"})),
    ], approver=RecordingApprover(answer=False))
    result = agent.run("write x.txt")
    assert result.success
    assert not (tmp_path / "x.txt").exists()
    denied = llm.calls[1]["messages"][-1]["content"][0]
    assert denied["is_error"] is True
    assert "denied" in denied["content"]


def test_blocked_command_is_refused_without_asking(tmp_path):
    approver = RecordingApprover()
    agent, llm = make_agent(tmp_path, [
        reply(tool_use("run_command", {"command": "sudo rm -rf /tmp/x"}, call_id="t1")),
        reply(tool_use("finish", {"summary": "ok"})),
    ], approver=approver)
    agent.run("clean up")
    assert approver.asked == []
    result = llm.calls[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True and "refused" in result["content"]


def test_unknown_tool_is_reported_to_the_model(tmp_path):
    agent, llm = make_agent(tmp_path, [
        reply(tool_use("format_disk", {}, call_id="t1")),
        reply(tool_use("finish", {"summary": "ok"})),
    ])
    agent.run("do something")
    result = llm.calls[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True and "Unknown tool" in result["content"]


def test_stops_at_the_step_limit(tmp_path):
    responses = [reply(tool_use("list_files", {}, call_id=f"t{i}")) for i in range(3)]
    agent, _ = make_agent(tmp_path, responses, max_steps=2)
    result = agent.run("look around")
    assert result.status == "max_steps"
    assert result.steps == 2
    assert not result.success


def test_text_only_reply_ends_the_run_as_stopped(tmp_path):
    agent, _ = make_agent(tmp_path, [reply(text("I am not sure what to do."), stop_reason="end_turn")])
    result = agent.run("do it")
    assert result.status == "stopped"
    assert "not sure" in result.summary


def test_empty_task_is_rejected(tmp_path):
    agent, _ = make_agent(tmp_path, [])
    with pytest.raises(ValueError):
        agent.run("   ")


class BrokenLLM:
    def complete(self, system, messages, tools):
        raise LLMError("offline")


def test_backend_errors_propagate(tmp_path):
    config = AgentConfig(workspace=tmp_path, trace=False)
    agent = Agent(BrokenLLM(), build_tools(Workspace(tmp_path)), config)
    with pytest.raises(LLMError):
        agent.run("anything")


def test_trace_records_each_stage_of_a_run(tmp_path):
    config = AgentConfig(workspace=tmp_path, trace=True)
    agent = Agent(FakeLLM([reply(tool_use("finish", {"summary": "done"}))]), build_tools(Workspace(tmp_path)), config)
    agent.run("nothing to do")
    events = [json.loads(line)["event"] for line in config.trace_path.read_text().splitlines()]
    assert events == ["task_started", "model_response", "tool_call", "task_finished"]
