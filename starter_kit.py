"""Prepare the AI Teammate starter tool kit before deploying."""

import argparse
import json
import os
import re
import subprocess
import sys
from contextlib import suppress
from http.client import HTTPException
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import IO
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID, uuid7

from standalone.agent_name import DEFAULT_AGENT_NAME

DEFAULT_ENDPOINT = "https://api.smith.langchain.com"
WORKSPACE_KEY = "LANGSMITH_WORKSPACE_ID"
ENDPOINT_KEY = "LANGSMITH_ENDPOINT"
KIT_KEY = "TOOL_KIT_ID"
AGENT_NAME_KEY = "AGENT_NAME"
MANAGED_TOOLS = "/v1/managed-tools"
SUPPORTED_SECRET_PROVIDERS = {"ashby", "apollo", "exa", "pylon", "tavily"}
DOTENV_LINE = re.compile(
    r"""[ \t]*(?:export[ \t]+)?([A-Za-z_][A-Za-z0-9_.]*)[ \t]*=[ \t]*"""
    r"""(?:\#.*|'([^']*)'[ \t]*(?:\#.*)?|"((?:[^"\\]|\\["\\])*)"[ \t]*(?:\#.*)?|([^'"\\ \t\r]*)(?:[ \t]+\#.*)?)[ \t\r]*"""
)


class SetupError(Exception):
    pass


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(
        self, req: Request, fp: IO[bytes], code: int, msg: str, headers: object, newurl: str
    ) -> None:
        return None


class ManagedTools:
    def __init__(self, endpoint: str, workspace: str, token: str) -> None:
        self.endpoint = endpoint
        self.headers = {"Authorization": f"Bearer {token}", "X-Tenant-Id": workspace}
        self.opener = build_opener(NoRedirects())

    def list_addable_builtins(self) -> set[str]:
        keys: set[str] = set()
        query = {"page_size": "100"}
        seen_cursors: set[str] = set()
        while True:
            request = Request(
                f"{self.endpoint}{MANAGED_TOOLS}/servers?{urlencode(query)}", headers=self.headers
            )
            try:
                with self.opener.open(request, timeout=30) as response:
                    page = json.load(response)
            except HTTPError as exc:
                raise SetupError(f"Could not list starter apps (HTTP {exc.code}).") from None
            except OSError, HTTPException:
                raise SetupError("Could not reach LangSmith to list starter apps.") from None
            except ValueError:
                raise SetupError("LangSmith returned an invalid starter app list.") from None
            items = page.get("items") if isinstance(page, dict) else None
            if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
                raise SetupError("LangSmith returned an invalid starter app list.")
            for item in items:
                key = item.get("key")
                connection = item.get("connection")
                if (
                    isinstance(key, str)
                    and item.get("owner") == "langsmith"
                    and item.get("enabled") is True
                    and item.get("scope") != "personal"
                    and isinstance(connection, dict)
                    and not connection.get("agent_only")
                    and (
                        connection.get("type") in ("none", "oauth")
                        or (
                            connection.get("type") == "secret" and key in SUPPORTED_SECRET_PROVIDERS
                        )
                    )
                ):
                    keys.add(key)
            cursor = page.get("next_cursor")
            if cursor is None or cursor == "":
                return keys
            if not isinstance(cursor, str) or cursor in seen_cursors:
                raise SetupError("LangSmith returned an invalid starter app list cursor.")
            seen_cursors.add(cursor)
            query["cursor"] = cursor

    def create_kit(self, agent_name: str, keys: list[str]) -> str:
        kit_id = str(uuid7())
        payload = {
            "description": f"Tools for the {agent_name} agent",
            "scope": "workspace",
            "servers": [{"builtin_server_key": key} for key in keys],
        }
        for attempt in range(1, 7):
            suffix = "" if attempt == 1 else f" ({attempt})"
            payload["name"] = f"{agent_name} tools"[: 200 - len(suffix)].rstrip() + suffix
            request = Request(
                f"{self.endpoint}{MANAGED_TOOLS}/kits/{kit_id}",
                data=json.dumps(payload).encode(),
                headers={**self.headers, "Content-Type": "application/json"},
                method="PUT",
            )
            name_conflict = False
            for retry in (False, True):
                try:
                    with self.opener.open(request, timeout=30):
                        return kit_id
                except HTTPError as exc:
                    if exc.code in (500, 502, 503, 504):
                        continue
                    if retry:
                        break
                    if exc.code == 409:
                        name_conflict = True
                        break
                    if exc.code == 403:
                        raise SetupError(
                            "LangSmith denied kit creation (HTTP 403). Check Tool Gateway access and "
                            "ask a workspace admin for mcp-servers:create permission."
                        ) from None
                    if exc.code < 500:
                        raise SetupError(
                            f"Could not create the starter kit (HTTP {exc.code}). Check that the "
                            "template's required apps are available in the deploy workspace."
                        ) from None
                    break
                except OSError, HTTPException:
                    continue
            if name_conflict:
                continue
            raise SetupError(
                f"Could not confirm creation of kit {kit_id}. Check for that ID in the deploy "
                f"workspace before retrying; if it exists, set {KIT_KEY} to it in the deploy env file."
            )
        raise SetupError("Starter kit names are already in use. Try a different agent name.")


def read_env(path: Path, *, required: bool) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        if not required:
            return b""
        raise SetupError("--env-file must point to an existing deploy env file.") from None
    except OSError:
        raise SetupError(
            "Could not read the deploy env file. Check its path and permissions."
        ) from None


def dotenv_values(raw: bytes) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        lines = raw.decode("utf-8").split("\n")
    except UnicodeError:
        raise SetupError("The deploy env file must use UTF-8.") from None
    for number, line in enumerate(lines, 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = DOTENV_LINE.fullmatch(line)
        if not match:
            raise SetupError(f"Use single-line dotenv assignments for kit setup (line {number}).")
        key, single, double, plain = match.groups()
        if key not in (WORKSPACE_KEY, ENDPOINT_KEY, KIT_KEY, AGENT_NAME_KEY):
            continue
        value = (single or double or plain or "").strip()
        if single is None and "$" in value:
            raise SetupError(f"Use a literal dotenv value for {key} (line {number}).")
        values[key] = re.sub(r'\\(["\\])', r"\1", value) if double is not None else value
    return values


def setting(env: dict[str, str], key: str) -> str:
    return os.environ.get(key, "").strip() or env.get(key, "")


def deploy_target(env: dict[str, str], workspace_flag: str, host_flag: str) -> tuple[str, str]:
    env_workspace = env.get(WORKSPACE_KEY, "")
    shell_workspace = os.environ.get(WORKSPACE_KEY, "").strip()
    if (
        not workspace_flag.strip()
        and env_workspace
        and shell_workspace
        and env_workspace != shell_workspace
    ):
        raise SetupError(
            "The shell and deploy env file select different workspaces. Pass --workspace-id to both commands."
        )
    workspace = workspace_flag.strip() or shell_workspace or env_workspace
    try:
        valid_workspace = str(UUID(workspace)) == workspace.lower()
    except ValueError:
        valid_workspace = False
    if not valid_workspace:
        raise SetupError(
            f"Set {WORKSPACE_KEY} or pass --workspace-id with the confirmed deploy workspace UUID."
        )
    endpoints = {
        value.rstrip("/").removesuffix("/api/v1")
        for value in (os.environ.get(ENDPOINT_KEY, "").strip(), env.get(ENDPOINT_KEY, ""))
        if value
    }
    if host := host_flag.strip():
        endpoints.add(
            re.sub(
                r"(\.?)api\.host\.langchain\.com$", r"\1api.smith.langchain.com", host.rstrip("/")
            )
        )
    if len(endpoints) > 1:
        raise SetupError(
            "--host-url, the shell, and the deploy env file must not select different installations."
        )
    endpoint = next(iter(endpoints), DEFAULT_ENDPOINT)
    if not re.fullmatch(r"https://(?:[a-z0-9-]+\.)*api\.smith\.langchain\.com", endpoint):
        raise SetupError(
            "Starter kit setup requires a LangSmith Cloud API URL in LANGSMITH_ENDPOINT."
        )
    return endpoint, workspace


def oauth_token(endpoint: str, workspace: str) -> str:
    try:
        result = subprocess.run(
            [
                "langsmith",
                "auth",
                "token",
                "--format",
                "pretty",
                "--api-url",
                endpoint,
                "--workspace",
                workspace,
            ],
            stdin=subprocess.DEVNULL,
            env={key: value for key, value in os.environ.items() if key != "LANGSMITH_API_KEY"},
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
    except FileNotFoundError:
        raise SetupError(
            "Install the LangSmith CLI (0.9.0 or later) to set up starter tools."
        ) from None
    except OSError, UnicodeError, subprocess.SubprocessError:
        result = None
    token = result.stdout.strip() if result else ""
    if not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", token):
        raise SetupError(
            f"No usable OAuth token. Sign in with `langsmith auth login --api-url {endpoint} "
            "--workspace <deploy-workspace-id>` and use an OAuth profile, not an API key."
        )
    return token


def template_tool_keys(path: Path) -> tuple[list[str], list[str]]:
    try:
        kit = json.loads(path.read_bytes())["tool_kit"]
        base = kit["servers"]
        optional = kit.get("default_server_candidates", [])
        if all(
            isinstance(keys, list) and all(isinstance(key, str) for key in keys)
            for keys in (base, optional)
        ):
            return base, optional
    except OSError, ValueError, KeyError, TypeError:
        pass
    raise SetupError("Could not read the starter app keys in template.json.")


def save_kit(path: Path, original: bytes, kit_id: str) -> None:
    pending = None
    try:
        if read_env(path, required=False) != original:
            raise SetupError("The deploy env file changed during setup.")
        newline = b"\r\n" if b"\r\n" in original else b"\n"
        separator = newline if original and not original.endswith(b"\n") else b""
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            pending = Path(stream.name)
            stream.write(original + separator + f"{KIT_KEY}={kit_id}".encode() + newline)
        pending.replace(path)
        pending = None
    except OSError, SetupError:
        raise SetupError(
            f"Created kit {kit_id}, but could not save it. Add {KIT_KEY}={kit_id} to the deploy "
            "env file before retrying setup or deploying with the kit."
        ) from None
    finally:
        if pending is not None:
            with suppress(OSError):
                pending.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, help="The same env file passed to mda deploy.")
    parser.add_argument(
        "--workspace-id", default="", help="The same workspace ID passed to mda deploy."
    )
    parser.add_argument(
        "--host-url", default="", help="The same host override passed to mda deploy."
    )
    args = parser.parse_args()
    try:
        root = Path(__file__).resolve().parent
        path = (args.env_file or root / ".env").resolve()
        original = read_env(path, required=args.env_file is not None)
        env = dotenv_values(original)
        if env.get(KIT_KEY):
            print(f"Using the existing {KIT_KEY} in the deploy env file.")
            return 0
        if os.environ.get(KIT_KEY, "").strip():
            raise SetupError(f"Move the existing {KIT_KEY} from your shell to the deploy env file.")
        endpoint, workspace = deploy_target(env, args.workspace_id, args.host_url)
        base, optional = template_tool_keys(root / "template.json")
        tools = ManagedTools(endpoint, workspace, oauth_token(endpoint, workspace))
        addable = tools.list_addable_builtins()
        keys = list(dict.fromkeys([*base, *(key for key in optional if key in addable)]))
        kit_id = tools.create_kit(setting(env, AGENT_NAME_KEY) or DEFAULT_AGENT_NAME, keys)
        save_kit(path, original, kit_id)
    except (SetupError, OSError) as exc:
        print(
            f"Starter tools: {exc} You can continue to deploy without creating a new kit.",
            file=sys.stderr,
        )
        return 1
    print(f"Saved starter kit {kit_id} to the deploy env file.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
