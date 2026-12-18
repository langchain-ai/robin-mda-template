import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import cast

from deepagents.backends import LangSmithSandbox
from managed_deepagents import define_sandbox
from managed_deepagents.sandbox import ConnectionHeader, ProxyConfig, ProxyRule
from standalone.sandbox import with_github


def test_the_sandbox_reaches_github_as_the_deployments_app() -> None:
    sandbox = with_github(define_sandbox(default_timeout=10))
    proxy = cast("ProxyConfig", sandbox.options["proxy_config"])
    got = []
    for rule in cast("list[ProxyRule]", proxy["rules"]):
        [header] = rule["headers"]
        value = header["value"]
        assert isinstance(value, ConnectionHeader)
        assert getattr(value.connection, "provider", None) == "github"
        got.append((rule["match_hosts"][0], value.format))
    assert got == [("api.github.com", "bearer"), ("github.com", "basic")]
    assert sandbox.options["default_timeout"] == 10


class _LocalRun:
    """A LangSmith sandbox client that runs each command on this machine."""

    def run(self, command: str, *, timeout: int | None = None) -> SimpleNamespace:
        done = subprocess.run(
            ["sh", "-c", command], capture_output=True, text=True, timeout=timeout
        )
        return SimpleNamespace(stdout=done.stdout, stderr=done.stderr, exit_code=done.returncode)


def test_the_grep_tool_skips_installed_dependencies(tmp_path: Path) -> None:
    for name in ("src/app.py", "node_modules/pkg/index.js", ".venv/lib/site.py"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("needle\n")
    sandbox = LangSmithSandbox(sandbox=_LocalRun())  # ty: ignore[invalid-argument-type]

    found = sandbox.grep("needle", str(tmp_path)).matches or []
    assert [match["path"] for match in found] == [str(tmp_path / "src/app.py")]
    # A search pointed into a dependency still reads it.
    inside = sandbox.grep("needle", str(tmp_path / "node_modules/pkg")).matches or []
    assert [match["path"] for match in inside] == [str(tmp_path / "node_modules/pkg/index.js")]
