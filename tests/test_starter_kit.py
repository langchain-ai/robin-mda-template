import io
import json
import sys
from email.message import Message
from pathlib import Path
from subprocess import CalledProcessError, CompletedProcess
from urllib.error import HTTPError
from uuid import UUID

import pytest
import starter_kit

PROFILE_WORKSPACE = "89593068-cf37-4ea3-9377-3a00644c05eb"
DEPLOY_WORKSPACE = "a68c7f6f-4606-4eed-a92c-2ef54f89b9ab"


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch):
    for key in ("LANGSMITH_ENDPOINT", "LANGSMITH_WORKSPACE_ID", "TOOL_KIT_ID", "AGENT_NAME"):
        monkeypatch.delenv(key, raising=False)


def server(key, *, connection_type="oauth", agent_only=False, **fields):
    return {
        "key": key,
        "owner": "langsmith",
        "enabled": True,
        "connection": {"type": connection_type, "agent_only": agent_only},
        **fields,
    }


def test_setup_pins_deploy_target_selects_apps_and_reuses_id(tmp_path, monkeypatch):
    target = tmp_path / "deploy.env"
    original = b"# unchanged\r\n" + rb'AGENT_NAME="Maple \"Ops\""' + b"\r\nTOOL_KIT_ID= # unset"
    target.write_bytes(original)
    monkeypatch.setenv("LANGSMITH_WORKSPACE_ID", PROFILE_WORKSPACE)
    monkeypatch.setenv("LANGSMITH_PROFILE", "test-oauth")
    monkeypatch.setenv("LANGSMITH_API_KEY", "synthetic-test-api-key")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "starter_kit.py",
            "--env-file",
            str(target),
            "--workspace-id",
            DEPLOY_WORKSPACE,
            "--host-url",
            "https://dev.api.host.langchain.com",
        ],
    )
    monkeypatch.setattr(
        starter_kit,
        "template_tool_keys",
        lambda _: (
            ["linear", "notion", "slack", "linear"],
            [
                "disabled",
                "tavily",
                "github",
                "linear",
                "custom",
                "personal",
                "agent",
                "secret",
                "github",
                "unlisted",
            ],
        ),
    )
    endpoint = "https://dev.api.smith.langchain.com"
    tokens = []
    requests = []

    def run(args, *, env, **kwargs):
        tokens.append(args)
        assert "LANGSMITH_API_KEY" not in env
        assert env["LANGSMITH_PROFILE"] == "test-oauth"
        return CompletedProcess(args, 0, "synthetic-test-token\n")

    class Opener:
        def open(self, request, *, timeout):
            requests.append(request)
            assert request.get_header("X-tenant-id") == DEPLOY_WORKSPACE
            assert request.get_header("Authorization") == "Bearer synthetic-test-token"
            assert request.full_url.startswith(endpoint + "/v1/managed-tools/")
            if request.get_method() == "PUT":
                return io.BytesIO(b"")
            if request.full_url.endswith("/servers?page_size=100"):
                page = {
                    "items": [server("github"), server("disabled") | {"enabled": False}],
                    "next_cursor": "+/=next",
                }
            else:
                assert request.full_url.endswith("/servers?page_size=100&cursor=%2B%2F%3Dnext")
                page = {
                    "items": [
                        server("tavily", connection_type="secret"),
                        server("custom") | {"owner": "workspace"},
                        server("personal", scope="personal"),
                        server("agent", agent_only=True),
                        server("secret", connection_type="secret"),
                    ]
                }
            return io.BytesIO(json.dumps(page).encode())

    monkeypatch.setattr(starter_kit.subprocess, "run", run)
    monkeypatch.setattr(starter_kit, "build_opener", lambda _: Opener())
    assert starter_kit.main() == 0
    assert starter_kit.main() == 0
    assert tokens == [
        [
            "langsmith",
            "auth",
            "token",
            "--format",
            "pretty",
            "--api-url",
            endpoint,
            "--workspace",
            DEPLOY_WORKSPACE,
        ]
    ]
    assert len(requests) == 3
    put = requests[-1]
    kit_id = put.full_url.rsplit("/", 1)[1]
    assert UUID(kit_id).version == 7
    assert json.loads(put.data) == {
        "name": 'Maple "Ops" tools',
        "description": 'Tools for the Maple "Ops" agent',
        "scope": "workspace",
        "servers": [
            {"builtin_server_key": key} for key in ("linear", "notion", "slack", "tavily", "github")
        ],
    }
    assert target.read_bytes() == original + f"\r\nTOOL_KIT_ID={kit_id}\r\n".encode()


@pytest.mark.parametrize("flag", [[], ["--host-url", "https://eu.api.host.langchain.com"]])
def test_no_auth_or_write_without_agreed_target(tmp_path, monkeypatch, capsys, flag):
    target = tmp_path / "deploy.env"
    original = b"# no workspace\n"
    if flag:
        original = f"LANGSMITH_WORKSPACE_ID={DEPLOY_WORKSPACE}\nLANGSMITH_ENDPOINT=https://api.smith.langchain.com\n".encode()
    target.write_bytes(original)
    monkeypatch.setattr(sys, "argv", ["starter_kit.py", "--env-file", str(target), *flag])
    monkeypatch.setattr(starter_kit, "oauth_token", lambda *_: pytest.fail("Unexpected auth"))
    assert starter_kit.main() == 1
    expected = "different installations" if flag else "confirmed deploy workspace UUID"
    assert expected in capsys.readouterr().err
    assert target.read_bytes() == original


def test_conflicts_retry_same_id_then_report_permission(monkeypatch):
    requests = []

    class Opener:
        def open(self, request, *, timeout):
            requests.append(request)
            status = 409 if len(requests) <= 5 else 403
            raise HTTPError(request.full_url, status, "", Message(), None)

    monkeypatch.setattr(starter_kit, "build_opener", lambda _: Opener())
    tools = starter_kit.ManagedTools(starter_kit.DEFAULT_ENDPOINT, DEPLOY_WORKSPACE, "fake")
    with pytest.raises(starter_kit.SetupError, match="mcp-servers:create"):
        tools.create_kit("M" * 199, ["linear"])
    assert len({request.full_url for request in requests}) == 1
    names = [json.loads(request.data)["name"] for request in requests]
    assert names[0] == "M" * 199
    assert len(names) == 6
    for number, name in enumerate(names[1:], 2):
        assert len(name) == 200
        assert name.endswith(f" ({number})")


@pytest.mark.parametrize("retry_status", [None, 403, 409, 503])
def test_transient_kit_failure_retries_identical_put(monkeypatch, retry_status):
    requests = []

    class Opener:
        def open(self, request, *, timeout):
            requests.append(request)
            if len(requests) == 1:
                raise TimeoutError
            if retry_status is not None:
                raise HTTPError(request.full_url, retry_status, "", Message(), None)
            return io.BytesIO()

    monkeypatch.setattr(starter_kit, "build_opener", lambda _: Opener())
    tools = starter_kit.ManagedTools(starter_kit.DEFAULT_ENDPOINT, DEPLOY_WORKSPACE, "fake")
    if retry_status is None:
        kit_id = tools.create_kit("Maple", ["linear"])
    else:
        with pytest.raises(
            starter_kit.SetupError, match="Could not confirm creation of kit"
        ) as error:
            tools.create_kit("Maple", ["linear"])
        kit_id = requests[0].full_url.rsplit("/", 1)[1]
        assert kit_id in str(error.value)
    first, second = requests
    assert first.full_url == second.full_url
    assert first.full_url.endswith(f"/kits/{kit_id}")
    assert first.data == second.data


def test_auth_failure_does_not_surface_cli_output(monkeypatch):
    def fail(args, **kwargs):
        raise CalledProcessError(1, args, output="synthetic-output", stderr="synthetic-error")

    monkeypatch.setattr(starter_kit.subprocess, "run", fail)
    with pytest.raises(starter_kit.SetupError, match="langsmith auth login") as error:
        starter_kit.oauth_token(starter_kit.DEFAULT_ENDPOINT, DEPLOY_WORKSPACE)
    assert "synthetic" not in str(error.value)


def test_does_not_overwrite_a_concurrent_env_edit(tmp_path: Path):
    target = tmp_path / "deploy.env"
    target.write_bytes(b"TOOL_KIT_ID=existing\n")
    with pytest.raises(starter_kit.SetupError, match="TOOL_KIT_ID=created"):
        starter_kit.save_kit(target, b"", "created")
    assert target.read_bytes() == b"TOOL_KIT_ID=existing\n"
