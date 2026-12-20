"""The thread sandbox's way to private repositories: the deployment's own GitHub App."""

from dataclasses import replace
from typing import Final

from deepagents.backends import LangSmithSandbox
from managed_deepagents import basic, bearer, github
from managed_deepagents.sandbox import ProxyConfig, SandboxDefinition, normalize_sandbox_options

# Dependency installs and tool caches, which the grep tool otherwise reads in full on every
# search and answers from with vendored copies of the code asked about. A search pointed
# into one of them still reads it. Managed Agents builds the sandbox backend itself, so the
# setting goes on its class.
GREP_SKIPPED_DIRS: Final = (
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
)
LangSmithSandbox.grep_exclude_dirs = GREP_SKIPPED_DIRS

_APP_TOKEN: Final = github.installation_token_ref()
GITHUB_PROXY: Final[ProxyConfig] = {
    "rules": [
        {
            "name": "github-api",
            "match_hosts": ["api.github.com"],
            "headers": [{"name": "Authorization", "value": bearer(_APP_TOKEN)}],
        },
        {
            "name": "github-git",
            "match_hosts": ["github.com"],
            "headers": [{"name": "Authorization", "value": basic("x-access-token", _APP_TOKEN)}],
        },
    ]
}


def with_github(sandbox: SandboxDefinition) -> SandboxDefinition:
    """``sandbox`` whose requests to GitHub carry the App's token."""
    options = {**sandbox.options, "proxy_config": GITHUB_PROXY}
    return replace(sandbox, options=normalize_sandbox_options(options))
