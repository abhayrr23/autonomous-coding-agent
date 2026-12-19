"""Exception types shared across the agent."""


class AgentError(Exception):
    """The agent cannot continue: bad configuration or a failed backend."""


class LLMError(AgentError):
    """The model backend is unreachable, returned an error, or sent an unusable reply."""


class ToolError(Exception):
    """A tool refused or could not complete. The message is returned to the model."""
