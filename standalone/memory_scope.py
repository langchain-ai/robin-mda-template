"""Each run's memory scope, from who MDA verified can read its conversation.

Robin's backend gives every run a scope; this deployment has none, so the first
middleware works it out from the run's thread and hands it to the stand-in backend,
which puts it in the run's catalog for ``rt.memory_policy`` to check.
"""

from typing import TYPE_CHECKING, Any

from langchain.agents.middleware import AgentMiddleware, AgentState
from langgraph.runtime import Runtime
from managed_deepagents import ManagedThread
from runtime_api.catalog import MemoryScope

if TYPE_CHECKING:
    from standalone.backend import StandaloneBackend

_EXTERNAL = MemoryScope(thread="external")


def memory_scope(thread: ManagedThread | None, person: str | None) -> MemoryScope:
    """``public`` for a public channel, ``other`` for any other conversation Slack confirmed
    only the company can read, and ``external`` for everything else, including a DM that
    isn't with ``person``."""
    origin = thread.origin if thread is not None else None
    kind = origin.conversation_kind if origin is not None else None
    if kind is None or kind["provider"] != "slack" or kind.get("is_ext_shared") is not False:
        return _EXTERNAL
    if kind["kind"] == "public_channel":
        return MemoryScope(thread="public")
    if kind["kind"] == "direct_message":
        sender = origin.sender.id if origin is not None and origin.sender is not None else None
        if person is None or sender != person:
            return _EXTERNAL
    return MemoryScope(thread="other")


def _person(runtime: object) -> str | None:
    info = getattr(runtime, "server_info", None)
    principal = getattr(info, "principal", None)
    person = getattr(principal, "id", None)
    return person if isinstance(person, str) and person else None


class MemoryScopeMiddleware(AgentMiddleware):
    """Sets the run's scope before anything plans its catalog. It goes first, and sets it on
    each hook a run can start or resume at."""

    def __init__(self, backend: StandaloneBackend) -> None:
        super().__init__()
        self._backend = backend

    def _set(self, runtime: object) -> None:
        thread = getattr(runtime, "thread", None)
        self._backend.set_memory_scope(
            memory_scope(thread if isinstance(thread, ManagedThread) else None, _person(runtime))
        )

    def before_agent(self, state: AgentState, runtime: Runtime) -> None:
        self._set(runtime)
        return None

    async def abefore_agent(self, state: AgentState, runtime: Runtime) -> None:
        self._set(runtime)
        return None

    def wrap_model_call(self, request: Any, handler: Any) -> Any:
        self._set(request.runtime)
        return handler(request)

    async def awrap_model_call(self, request: Any, handler: Any) -> Any:
        self._set(request.runtime)
        return await handler(request)

    def wrap_tool_call(self, request: Any, handler: Any) -> Any:
        self._set(request.runtime)
        return handler(request)

    async def awrap_tool_call(self, request: Any, handler: Any) -> Any:
        self._set(request.runtime)
        return await handler(request)
