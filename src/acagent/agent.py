"""The agent loop: ask the model for its next step, run the requested tools, feed results back."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

from .approval import Approver, DenyApprover
from .config import AgentConfig
from .llm import LLMClient
from .prompts import SYSTEM_PROMPT
from .safety import check_command
from .tools import ToolRegistry
from .trace import TraceSink, make_tracer

FINISH_TOOL = "finish"
APPROVAL_REQUIRED = frozenset({"write_file", "edit_file", "run_command"})


@dataclass
class AgentResult:
    status: str  # "finished", "max_steps" or "stopped"
    summary: str
    steps: int

    @property
    def success(self) -> bool:
        return self.status == "finished"


class Agent:
    def __init__(
        self,
        llm: LLMClient,
        tools: ToolRegistry,
        config: AgentConfig,
        *,
        approver: Optional[Approver] = None,
        tracer: Optional[TraceSink] = None,
        progress: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.llm = llm
        self.tools = tools
        self.config = config
        self.approver: Approver = approver if approver is not None else DenyApprover()
        self.tracer: TraceSink = tracer if tracer is not None else make_tracer(config.trace, config.trace_path)
        self._progress: Callable[[str], None] = progress or (lambda line: None)

    def run(self, task: str) -> AgentResult:
        task = task.strip()
        if not task:
            raise ValueError("task must not be empty")
        system = SYSTEM_PROMPT.format(
            workspace=self.config.workspace,
            test_command=self.config.test_command or "not configured",
        )
        messages: List[Dict[str, Any]] = [{"role": "user", "content": task}]
        self.tracer.event(
            "task_started",
            task=task,
            model=self.config.model,
            workspace=str(self.config.workspace),
            max_steps=self.config.max_steps,
        )

        for step in range(1, self.config.max_steps + 1):
            response = self.llm.complete(system=system, messages=messages, tools=self.tools.schemas())
            messages.append({"role": "assistant", "content": response.content})
            calls = response.tool_uses()
            self.tracer.event(
                "model_response",
                step=step,
                stop_reason=response.stop_reason,
                text=response.text(),
                tool_calls=len(calls),
            )
            if response.text():
                self._progress(f"[{step}] {_clip(response.text(), 200)}")

            if not calls:
                summary = response.text() or "The model stopped without calling finish."
                return self._finished(AgentResult("stopped", summary, step))

            results, summary = self._run_calls(step, calls)
            messages.append({"role": "user", "content": results})
            if summary is not None:
                return self._finished(AgentResult("finished", summary, step))

        message = f"Stopped after {self.config.max_steps} steps without calling finish."
        return self._finished(AgentResult("max_steps", message, self.config.max_steps))

    def _run_calls(self, step: int, calls: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        results: List[Dict[str, Any]] = []
        summary: Optional[str] = None
        for call in calls:
            name = str(call.get("name", ""))
            raw_args = call.get("input")
            args: Dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}
            if name == FINISH_TOOL:
                summary = str(args.get("summary", "")).strip() or "(no summary provided)"
                content, is_error = "Task marked complete.", False
            else:
                content, is_error = self._run_tool(name, args)
            content = content or "(no output)"
            status = "failed" if is_error else "ok"
            self._progress(f"[{step}] {name} {status}: {_brief(name, args)}")
            self.tracer.event(
                "tool_call",
                step=step,
                tool=name,
                input=args,
                is_error=is_error,
                output=_clip(content, 2000),
            )
            results.append({
                "type": "tool_result",
                "tool_use_id": str(call.get("id", "")),
                "content": content,
                "is_error": is_error,
            })
        return results, summary

    def _run_tool(self, name: str, args: Dict[str, Any]) -> Tuple[str, bool]:
        if name == "run_command":
            reason = check_command(str(args.get("command", "")))
            if reason is not None:
                return f"command refused: {reason}. Choose a safer way to do this.", True
        if name in APPROVAL_REQUIRED and not self.config.auto_approve:
            if not self.approver.approve(name, args):
                return (
                    "The user denied this action. Choose a different approach, "
                    "or call finish and explain what is blocked.",
                    True,
                )
        outcome = self.tools.run(name, args)
        return outcome.content, outcome.is_error

    def _finished(self, result: AgentResult) -> AgentResult:
        self.tracer.event(
            "task_finished",
            status=result.status,
            steps=result.steps,
            summary=_clip(result.summary, 2000),
        )
        return result


def _brief(name: str, args: Dict[str, Any]) -> str:
    if name in ("read_file", "write_file", "edit_file", "list_files"):
        return str(args.get("path", "."))
    if name == "run_command":
        return _clip(str(args.get("command", "")), 80)
    if name == "search_text":
        return _clip(str(args.get("pattern", "")), 80)
    return ""


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "..."
