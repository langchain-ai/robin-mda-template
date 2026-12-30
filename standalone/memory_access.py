"""What each run may do with memory, from the conversation kind MDA verified."""

from typing import TYPE_CHECKING, Any

from langchain.agents.middleware import AgentMiddleware, AgentState
from langgraph.runtime import Runtime
from managed_deepagents import ManagedThread
from runtime_api.catalog import MemoryAccess

if TYPE_CHECKING:
    from standalone.backend import StandaloneBackend

_NONE = MemoryAccess()


def memory_access(thread: ManagedThread | None, person: str | None) -> MemoryAccess:
    """Memory only where Slack confirmed the conversation isn't shared outside the company; the
    agent's own is saved only from a public channel."""
    origin = thread.origin if thread is not None else None
    kind = origin.conversation_kind if origin is not None else None
    if kind is None or kind["provider"] != "slack" or kind.get("is_ext_shared") is not False:
        return _NONE
    if kind["kind"] == "public_channel":
        return MemoryAccess(user="read_write", org="read_write")
    if kind["kind"] == "direct_message":
        sender = origin.sender.id if origin is not None and origin.sender is not None else None
        if person is None or sender != person:
            return _NONE
    return MemoryAccess(user="read_write", org="read")


def mounts_memory(thread: ManagedThread | None) -> bool:
    """Whether the run's conversation lets it mount memory at all, whoever the run is for."""
    origin = thread.origin if thread is not None else None
    sender = origin.sender.id if origin is not None and origin.sender is not None else None
    return memory_access(thread, sender) != _NONE


def _person(runtime: object) -> str | None:
    info = getattr(runtime, "server_info", None)
    principal = getattr(info, "principal", None)
    person = getattr(principal, "id", None)
    return person if isinstance(person, str) and person else None


class MemoryAccessMiddleware(AgentMiddleware):
    """Sets the run's memory access on the backend; goes first in the middleware."""

    def __init__(self, backend: StandaloneBackend) -> None:
        super().__init__()
        self._backend = backend

    def _set(self, runtime: object) -> None:
        thread = getattr(runtime, "thread", None)
        self._backend.set_memory_access(
            memory_access(thread if isinstance(thread, ManagedThread) else None, _person(runtime))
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
