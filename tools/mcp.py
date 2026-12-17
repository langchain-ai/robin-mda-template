"""The tools this deployment uses in LangSmith: the tool kit named by ``TOOL_KIT_ID``, or each
person's own tool kit when it is unset."""

import os
import uuid

from managed_deepagents import define_mcp


def platform_api_base(endpoint: str) -> str:
    """Where LangSmith's ``/v1/...`` services live: the origin on SaaS, ``<host>/api`` self-hosted."""
    base = endpoint.rstrip("/")
    if base.endswith("/api/v1"):
        return base.removesuffix("/v1")
    return base


def tool_kit_url(api_base: str, kit_id: str | None) -> str:
    """The MCP URL of tool kit ``kit_id``, or of the caller's own kit when it is unset."""
    kit = str(uuid.UUID(kit_id.strip())) if kit_id and kit_id.strip() else "me"
    return f"{api_base}/v1/managed-tools/kits/{kit}/mcp"


_LANGSMITH_API = platform_api_base(
    os.environ.get("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com")
)

mcp = define_mcp(
    servers={
        "langsmith": {
            "transport": "http",
            "url": tool_kit_url(_LANGSMITH_API, os.environ.get("TOOL_KIT_ID")),
            "auth": "langsmith",
        },
    },
)
