import pytest
from tools.mcp import platform_api_base, tool_kit_url


@pytest.mark.parametrize(
    ("endpoint", "want"),
    [
        pytest.param(
            "https://api.smith.langchain.com", "https://api.smith.langchain.com", id="saas"
        ),
        pytest.param(
            "https://api.smith.langchain.com/", "https://api.smith.langchain.com", id="saas slash"
        ),
        pytest.param("https://smith.example/api/v1", "https://smith.example/api", id="self-hosted"),
        pytest.param(
            "https://smith.example/api/v1/", "https://smith.example/api", id="self-hosted slash"
        ),
    ],
)
def test_the_tool_kit_url_hangs_off_the_platform_api_base(endpoint: str, want: str) -> None:
    assert platform_api_base(endpoint) == want


@pytest.mark.parametrize(
    ("kit_id", "want"),
    [
        pytest.param(
            "0193f5a2-7b1c-7d2e-9f30-4a5b6c7d8e9f",
            "https://api.example/v1/managed-tools/kits/0193f5a2-7b1c-7d2e-9f30-4a5b6c7d8e9f/mcp",
            id="kit id",
        ),
        pytest.param(
            " 0193F5A2-7B1C-7D2E-9F30-4A5B6C7D8E9F ",
            "https://api.example/v1/managed-tools/kits/0193f5a2-7b1c-7d2e-9f30-4a5b6c7d8e9f/mcp",
            id="kit id with spaces and capitals",
        ),
        pytest.param(None, "https://api.example/v1/managed-tools/kits/me/mcp", id="unset"),
        pytest.param("", "https://api.example/v1/managed-tools/kits/me/mcp", id="empty"),
    ],
)
def test_the_tool_kit_url_names_the_kit(kit_id: str | None, want: str) -> None:
    assert tool_kit_url("https://api.example", kit_id) == want


def test_a_tool_kit_id_that_is_not_a_uuid_fails() -> None:
    with pytest.raises(ValueError):
        tool_kit_url("https://api.example", "robin")
