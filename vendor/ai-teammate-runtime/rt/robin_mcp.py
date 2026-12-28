from typing import Final

from pydantic import BaseModel, Field, JsonValue
from runtime_api.operations import OperationResult, RunOperation

from rt.backend import MCP_PATH, BackendCallError, OpenSweBackend


class _Text(BaseModel):
    text: str


class _ResultMeta(BaseModel):
    json_content: bool = Field(default=False, alias="robin/json_content")
    message_id: str | None = Field(default=None, alias="robin/message_id")


class _ToolResult(BaseModel):
    content: list[_Text]
    is_error: bool = Field(default=False, alias="isError")
    meta: _ResultMeta = Field(default_factory=_ResultMeta, alias="_meta")


class _Error(BaseModel):
    code: int
    message: str


class _Response(BaseModel):
    result: _ToolResult | None = None
    error: _Error | None = None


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
            },
        },
    }
    raw = await backend.post(MCP_PATH, body, timeout=timeout, delivery="once")
    answer = _Response.model_validate(raw)
    if answer.error is not None:
        raise BackendCallError(f"{request.name} failed: {answer.error.message}")
    if answer.result is None:
        raise BackendCallError(_NO_RESULT)
    return OperationResult(
        content="\n".join(block.text for block in answer.result.content),
        status="error" if answer.result.is_error else "success",
        json_content=answer.result.meta.json_content,
        message_id=answer.result.meta.message_id,
    )
