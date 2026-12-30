from collections.abc import Collection
from dataclasses import dataclass
from typing import Final
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter
from runtime_api.catalog import ToolSpec
from runtime_api.endpoint import MCP_PATH, QUICK_CALL_SECONDS
from runtime_api.operations import OperationResult, RunOperation

from rt.backend import BackendCallError, OpenSweBackend


class _Text(BaseModel):
    text: str


class _FullResult(OperationResult):
    content: str | list[JsonValue] | None = None


class _FoundTool(BaseModel):
    name: str
    grant: str | None = Field(alias="robin/grant")
    fields: dict[str, JsonValue] = Field(alias="robin/tool")


class _ResultMeta(BaseModel):
    json_content: bool = Field(default=False, alias="robin/json_content")
    message_id: str | None = Field(default=None, alias="robin/message_id")
    result: _FullResult | None = Field(default=None, alias="robin/result")
    found_tools: list[_FoundTool] = Field(default=[], alias="robin/found_tools")


class _ToolResult(BaseModel):
    content: list[_Text]
    is_error: bool = Field(default=False, alias="isError")
    meta: _ResultMeta = Field(default_factory=_ResultMeta, alias="_meta")

    @property
    def text(self) -> str:
        return "\n".join(block.text for block in self.content)


class _Error(BaseModel):
    code: int
    message: str


class _Response(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    result: _ToolResult | None = None
    error: _Error | None = None


_RUN_DATA: Final = {"state", "messages", "credentials", "local_review"}
_matches = TypeAdapter(list[dict[str, JsonValue]])
_NO_RESULT: Final = "Robin's MCP server answered without a result"


async def call_on_mcp(
    backend: OpenSweBackend, request: RunOperation, *, timeout: float
) -> OperationResult:
    body: dict[str, JsonValue] = {
        "jsonrpc": "2.0",
        "id": request.request_id,
        "method": "tools/call",
        "params": {
            "name": request.name,
            "arguments": request.arguments,
            "_meta": {
                "robin/grant": request.grant,
                "robin/run_id": request.run_id,
                "robin/tool_call_id": request.request_id,
                "robin/run_data": request.model_dump(
                    mode="json", include=_RUN_DATA, exclude_defaults=True
                ),
            },
        },
    }
    raw = await backend.post(MCP_PATH, body, timeout=timeout, delivery="once")
    result = _result(raw, request.name)
    text = result.text
    if (full := result.meta.result) is not None:
        return full if full.content is not None else full.model_copy(update={"content": text})
    return OperationResult(
        content=text,
        status="error" if result.is_error else "success",
        json_content=result.meta.json_content,
        message_id=result.meta.message_id,
    )


@dataclass(frozen=True)
class SearchToolsResponse:
    """What a search says to the model, and the tools it found for this runtime to call."""

    text_for_model: str
    objects_for_code: list[dict[str, JsonValue]] | None = None
    found_tools: tuple[ToolSpec, ...] = ()


async def search_tools_on_server(
    backend: OpenSweBackend,
    search_tool: ToolSpec,
    query: str,
    already_shown: Collection[str],
    *,
    run_id: str | None,
) -> SearchToolsResponse:
    request_id = str(uuid4())
    meta: dict[str, JsonValue] = {
        "robin/grant": search_tool.grant,
        "robin/run_id": run_id,
        "robin/tool_call_id": request_id,
        "robin/already_shown": [*sorted(already_shown)],
    }
    body: dict[str, JsonValue] = {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "tools/call",
        "params": {"name": search_tool.name, "arguments": {"query": query}, "_meta": meta},
    }
    raw = await backend.post(
        MCP_PATH, body, timeout=search_tool.seconds or QUICK_CALL_SECONDS, delivery="idempotent"
    )
    result = _result(raw, search_tool.name)
    if result.is_error or not result.meta.json_content:
        return SearchToolsResponse(result.text)
    matches = _matches.validate_json(result.text)
    shown = {str(match["name"]): match for match in matches if "name" in match}
    return SearchToolsResponse(
        result.text,
        matches,
        tuple(_tool_spec(tool, shown.get(tool.name, {})) for tool in result.meta.found_tools),
    )


def _tool_spec(tool: _FoundTool, shown: dict[str, JsonValue]) -> ToolSpec:
    return ToolSpec.model_validate(
        {
            **tool.fields,
            "name": tool.name,
            "description": shown.get("description", ""),
            "parameters": shown.get("parameters", {}),
            "grant": tool.grant,
        }
    )


def _result(raw: JsonValue, name: str) -> _ToolResult:
    answer = _Response.model_validate(raw)
    if answer.error is not None:
        raise BackendCallError(f"{name} failed: {answer.error.message}")
    if answer.result is None:
        raise BackendCallError(_NO_RESULT)
    return answer.result
