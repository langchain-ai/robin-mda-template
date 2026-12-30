from collections.abc import Sequence
from typing import Final, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, JsonValue
from runtime_api.catalog import SEARCH_TOOLS, Catalog, ToolSpec
from runtime_api.endpoint import MCP_PATH, Transport, call
from runtime_api.operations import RunRequest
from runtime_api.tool_search import (
    LATE_TOOLS,
    RESOLVE,
    TOOL_SET,
    TOOL_SPECS,
    KeptTools,
    LateTools,
    ResolvedTool,
    ToolLookup,
    ToolNames,
)

_SEARCH_MODE_PATH: Final = f"{MCP_PATH}?mode=search"


class SearchModeTools(NamedTuple):
    """The tools the model sees at the start of a run, and the one that finds the others."""

    shown: list[ToolSpec]
    search_tool: ToolSpec

    @property
    def shown_names(self) -> set[str]:
        return {tool.name for tool in self.shown}


async def list_tools_in_search_mode(backend: Transport) -> SearchModeTools | None:
    """None from a backend that has no search mode yet, which answers with every tool."""
    listed = await _read_tool_list(backend, _SEARCH_MODE_PATH, {}, TOOL_SPECS.seconds)
    tools = {tool.name: tool for tool in listed.tools_with_grants()}
    search_tool = tools.pop(SEARCH_TOOLS, None)
    return None if search_tool is None else SearchModeTools([*tools.values()], search_tool)


async def list_named_tools(
    backend: Transport, catalog: Catalog, run_id: str | None, names: Sequence[str]
) -> list[ToolSpec]:
    if catalog.list_tools_on_mcp:
        listed = await _list_on_mcp(backend, run_id, TOOL_SPECS.seconds, names=names)
        return listed.tools_with_grants()
    request = ToolNames(run_id=run_id, names=list(names))
    return (await call(backend, TOOL_SPECS, request)).tools


async def list_saved_tools(backend: Transport, catalog: Catalog, run_id: str | None) -> KeptTools:
    if catalog.list_tools_on_mcp:
        listed = await _list_on_mcp(backend, run_id, TOOL_SET.seconds)
        return KeptTools(
            digest=listed.meta.digest,
            tools=listed.tools_without_grants(),
            excluded=listed.meta.excluded,
        )
    return await call(backend, TOOL_SET, RunRequest(run_id=run_id))


async def list_late_tools(backend: Transport, catalog: Catalog, run_id: str | None) -> LateTools:
    if catalog.list_tools_on_mcp:
        listed = await _list_on_mcp(backend, run_id, LATE_TOOLS.seconds, late_only=True)
        return LateTools(tools=listed.tools_without_grants(), pending=listed.meta.pending)
    return await call(backend, LATE_TOOLS, RunRequest(run_id=run_id))


async def find_tool(
    backend: Transport, catalog: Catalog, run_id: str | None, name: str
) -> ResolvedTool:
    if catalog.list_tools_on_mcp:
        listed = await _list_on_mcp(backend, run_id, RESOLVE.seconds, find=name)
        tool = next(iter(listed.tools_with_grants()), None)
        return ResolvedTool(
            tool=tool, pending=listed.meta.pending, suggested_names=listed.meta.suggested_names
        )
    return await call(backend, RESOLVE, ToolLookup(run_id=run_id, name=name))


class _ListedToolMeta(BaseModel):
    grant: str | None = Field(alias="robin/grant")
    fields: dict[str, JsonValue] = Field(alias="robin/tool")


class _ListedTool(BaseModel):
    name: str
    description: str
    input_schema: dict[str, JsonValue] = Field(alias="inputSchema")
    meta: _ListedToolMeta = Field(alias="_meta")

    def spec(self, grant: str | None) -> ToolSpec:
        return ToolSpec.model_validate(
            {
                **self.meta.fields,
                "name": self.name,
                "description": self.description,
                "parameters": self.input_schema,
                "grant": grant,
            }
        )


class _ToolListMeta(BaseModel):
    digest: str = Field(default="", alias="robin/digest")
    excluded: list[str] = Field(default=[], alias="robin/excluded")
    pending: bool = Field(default=False, alias="robin/pending")
    suggested_names: list[str] = Field(default=[], alias="robin/suggested_names")


class _ToolList(BaseModel):
    tools: list[_ListedTool]
    meta: _ToolListMeta = Field(default_factory=_ToolListMeta, alias="_meta")

    def tools_with_grants(self) -> list[ToolSpec]:
        return [tool.spec(tool.meta.grant) for tool in self.tools]

    def tools_without_grants(self) -> list[ToolSpec]:
        return [tool.spec(None) for tool in self.tools]


class _Response(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    result: _ToolList


async def _list_on_mcp(
    backend: Transport,
    run_id: str | None,
    timeout: float,
    *,
    names: Sequence[str] | None = None,
    find: str | None = None,
    late_only: bool = False,
) -> _ToolList:
    meta: dict[str, JsonValue] = {
        "robin/run_id": run_id,
        "robin/names": None if names is None else [*names],
        "robin/find": find,
        "robin/late_only": late_only,
    }
    return await _read_tool_list(backend, MCP_PATH, {"_meta": meta}, timeout)


async def _read_tool_list(
    backend: Transport, path: str, params: dict[str, JsonValue], timeout: float
) -> _ToolList:
    body: dict[str, JsonValue] = {
        "jsonrpc": "2.0",
        "id": "tools/list",
        "method": "tools/list",
        "params": params,
    }
    raw = await backend.post(path, body, timeout=timeout, delivery="idempotent")
    return _Response.model_validate(raw).result
