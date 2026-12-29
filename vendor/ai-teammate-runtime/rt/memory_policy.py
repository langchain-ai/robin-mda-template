"""The rules for Robin's memory: which layers load when a run starts, and which memory files
its file tools may read or write.

A person's own layer is theirs alone: MDA only mounts it for them. Robin's layer is saved only
from a public channel, so nothing said in a DM, private channel or group DM reaches everyone.
Where outsiders may see the conversation, memory isn't read or saved at all. Nothing is
deleted.
"""

import posixpath
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal

from managed_deepagents import ManagedServerRuntime, MemoryDefinition, MemoryLayer, define_memory
from pydantic import BaseModel, ConfigDict
from runtime_api.catalog import MemoryScope

from rt.auto_review import PATH_ARGUMENTS
from rt.prompts import prompt

_MEMORY: Final = "/memories"
_AGENT: Final = "/memories/agent"
_USER: Final = "/memories/user"
_WRITES: Final = frozenset({"write_file", "edit_file"})
_SEARCHES: Final = frozenset({"grep", "glob"})
# A run started by a Slack message can load memory. One started by a GitHub or Linear message
# can't, even in a private repository. Runs that aren't started by channel messages like web chats
# are not limited by this.
_CHANNEL_WITH_MEMORY: Final = "slack"
# What MDA's ingress stamps on the caller of a run a channel started.
_CHANNEL_CALLER: Final = ("mda_source_provider", "mda_source_thread_id")

# ``outsiders``: the conversation may be seen outside the company. ``delete``: a delete.
# ``elsewhere``: a save outside the two memories. ``public``: a save to Robin's memory from
# anywhere but a public channel.
RefusalKind = Literal["outsiders", "delete", "elsewhere", "public"]


@dataclass(frozen=True)
class Refusal:
    """Why a memory call may not run."""

    kind: RefusalKind
    path: str

    @property
    def message(self) -> str:
        """The refusal, worded for the model."""
        return prompt("memory/refusal", kind=self.kind, path=self.path)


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
    """Decides what a run with ``scope`` may do with memory."""

    def __init__(self, scope: MemoryScope | None) -> None:
        # A run the backend gave no scope uses no memory.
        self._scope = scope or MemoryScope(thread="external")

    def layers(self, runtime: ManagedServerRuntime) -> MemoryLayers:
        """The layers to load for this run: both, or none if outsiders may see the run or a
        GitHub or Linear message started it."""
        allowed = self._scope.internal and self._channel_allows_memory(runtime)
        return MemoryLayers(agent=allowed, user=allowed)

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
            "memory_scope": self._scope.thread,
            "memory_outcome": "refused" if refusal else "allowed",
            **({"memory_refusal": refusal.kind} if refusal else {}),
        }

    def refusal(self, name: str, arguments: Mapping[str, object]) -> Refusal | None:
        """Why the call may not run, or None when it may."""
        path = self.path(name, arguments)
        if name in _SEARCHES and path in (None, "/"):
            path = _MEMORY
        if path is None or not self._is_memory_path(path):
            return None
        if self._scope.thread == "external":
            return Refusal("outsiders", path)
        if name == "delete":
            return Refusal("delete", path)
        if name not in _WRITES:
            return None
        if path.startswith(_USER + "/"):
            return None
        if not path.startswith(_AGENT + "/"):
            return Refusal("elsewhere", path)
        return None if self._scope.thread == "public" else Refusal("public", path)
