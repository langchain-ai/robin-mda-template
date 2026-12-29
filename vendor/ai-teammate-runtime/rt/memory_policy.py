"""The rules for Robin's memory: which layers load when a run starts, and which memory files
its file tools may read or write.

The run's access record says what it may do with each layer. A run without one goes by the
scope its backend gave it.

A person's own layer is theirs alone: MDA only mounts it for them, and a shared thread, whose
history others can read, does without it, as does an automation an event started, whose prompt
quotes others. Robin's layer is saved only from a public channel, so nothing said in a DM,
private channel or group DM reaches everyone. Where outsiders may see the conversation, memory
isn't read or saved at all. Nothing is deleted.
"""

import posixpath
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal

from managed_deepagents import ManagedServerRuntime, MemoryDefinition, MemoryLayer, define_memory
from pydantic import BaseModel, ConfigDict
from runtime_api.catalog import AccessRecord, MemoryAccess, MemoryScope

from rt.auto_review import PATH_ARGUMENTS
from rt.prompts import prompt

_MEMORY: Final = "/memories"
_AGENT: Final = "/memories/agent"
_USER: Final = "/memories/user"
_WRITES: Final = frozenset({"write_file", "edit_file"})
_SEARCHES: Final = frozenset({"grep", "glob"})
# A run started by a Slack message can load user memory. One started by a GitHub or Linear message
# can't, even in a private repository. Runs that aren't started by channel messages like web chats
# are not limited by this.
_CHANNEL_WITH_MEMORY: Final = "slack"
# What MDA's ingress stamps on the caller of a run a channel started.
_CHANNEL_CALLER: Final = ("mda_source_provider", "mda_source_thread_id")

# ``outsiders``: the conversation may be seen outside the company. ``nobody``: a person's own
# memory, in a shared thread or a run that isn't for one person. ``delete``: a delete.
# ``elsewhere``: a save outside the two memories. ``public``: a save to Robin's memory from
# anywhere but a public channel.
RefusalKind = Literal["outsiders", "nobody", "delete", "elsewhere", "public"]


@dataclass(frozen=True)
class Refusal:
    """Why a memory call may not run."""

    kind: RefusalKind
    path: str
    # Whether the run may save to a person's own memory instead.
    user_memory: bool = True

    @property
    def message(self) -> str:
        """The refusal, worded for the model."""
        return prompt(
            "memory/refusal", kind=self.kind, path=self.path, user_memory=self.user_memory
        )


class MemoryLayers(BaseModel):
    """The memory layers a graph is built with. MDA loads whatever is chosen here without
    checking the scope; it only skips ``user`` when the run has no person."""

    model_config = ConfigDict(frozen=True)

    agent: bool = False
    user: bool = False

    @property
    def mounted(self) -> bool:
        return self.agent or self.user

    def definition(self) -> MemoryDefinition | None:
        """The layers for ``define_deep_agent``. None, not left out, when there are none:
        MDA would otherwise mount ``memory.py``'s."""
        if not self.mounted:
            return None
        return define_memory(
            agent=MemoryLayer() if self.agent else None,
            user=MemoryLayer() if self.user else None,
        )


class MemoryPolicy:
    """Decides what a run may do with memory: what its access ``record`` allows or, for a run
    without one, what its ``scope`` does."""

    def __init__(self, scope: MemoryScope | None, record: AccessRecord | None = None) -> None:
        self._recorded = record is not None
        self._access = record.memory if record is not None else self._scoped(scope)

    @staticmethod
    def _scoped(scope: MemoryScope | None) -> MemoryAccess:
        # A run the backend gave no scope uses no memory.
        if scope is None or not scope.internal:
            return MemoryAccess()
        return MemoryAccess(
            user="read_write", org="read_write" if scope.thread == "public" else "read"
        )

    @property
    def usable(self) -> bool:
        """Whether the run may use any memory."""
        return self._access.user != "none" or self._access.org != "none"

    def layers(self, runtime: ManagedServerRuntime) -> MemoryLayers:
        """The layers to load for this run: those it may use, but for a person's own when a
        GitHub or Linear message started the run. Without a record, neither loads then."""
        from_allowed_channel = self._channel_allows_memory(runtime)
        return MemoryLayers(
            agent=self._access.org != "none" and (self._recorded or from_allowed_channel),
            user=self._access.user != "none" and from_allowed_channel,
        )

    @staticmethod
    def _channel_allows_memory(runtime: ManagedServerRuntime) -> bool:
        origin = runtime.thread.origin if runtime.thread is not None else None
        # Without a caller we can't tell what started the run, so assume the thread's channel did.
        from_channel = (
            origin is not None
            if runtime.user is None
            else all(getattr(runtime.user, stamp, None) for stamp in _CHANNEL_CALLER)
        )
        if not from_channel:
            return True
        return origin is not None and origin.channel.provider == _CHANNEL_WITH_MEMORY

    @staticmethod
    def path(name: str, arguments: Mapping[str, object]) -> str | None:
        """The path ``name``'s call acts on, rooted at ``/`` the way the file tools resolve it."""
        path = arguments.get(PATH_ARGUMENTS.get(name, ""))
        if not isinstance(path, str) or not path.strip():
            return None
        return posixpath.normpath("/" + path.strip().lstrip("/"))

    @staticmethod
    def _is_memory_path(path: str) -> bool:
        return path == _MEMORY or path.startswith(_MEMORY + "/")

    def trace_metadata(
        self, name: str, arguments: Mapping[str, object], refusal: Refusal | None
    ) -> dict[str, str] | None:
        """The memory fields of a call ``refusal`` answers, for the trace, or None when it
        neither names a memory path nor is refused."""
        path = refusal.path if refusal else self.path(name, arguments)
        if path is None or (refusal is None and not self._is_memory_path(path)):
            return None
        layer = path.removeprefix(_MEMORY + "/").partition("/")[0]
        return {
            "memory_op": name,
            "memory_layer": layer if layer in ("agent", "user") else "other",
            "memory_scope": self._trace_scope,
            "memory_outcome": "refused" if refusal else "allowed",
            **({"memory_refusal": refusal.kind} if refusal else {}),
        }

    @property
    def _trace_scope(self) -> str:
        """The ``MemoryScope.thread`` the run's access amounts to, which dashboards chart by."""
        return {"none": "external", "read": "other", "read_write": "public"}[self._access.org]

    def refusal(self, name: str, arguments: Mapping[str, object]) -> Refusal | None:
        """Why the call may not run, or None when it may."""
        path = self.path(name, arguments)
        if name in _SEARCHES and path in (None, "/"):
            path = _MEMORY
        if path is None or not self._is_memory_path(path):
            return None
        if not self.usable:
            return Refusal("outsiders", path)
        # A search of all memory still runs: a layer the graph doesn't mount has no matches. Only a
        # task worker's graph may mount a person's: its coordinator's, for whom that one worked.
        personal = path == _USER or path.startswith(_USER + "/")
        if personal and self._access.user == "none":
            return Refusal("nobody", path)
        if name == "delete":
            return Refusal("delete", path)
        if name not in _WRITES:
            return None
        if path.startswith(_USER + "/"):
            return None
        user_memory = self._access.user == "read_write"
        if not path.startswith(_AGENT + "/"):
            return Refusal("elsewhere", path, user_memory)
        return None if self._access.org == "read_write" else Refusal("public", path, user_memory)
