"""Slack, through the Channel Service: a mention or a direct message starts a run, later
messages in that thread start more, and MDA posts the agent's answer in the thread."""

import hashlib
import os

from managed_deepagents import channels

DEFAULT_SLACK_APP_NAME = "langchain-ai-robin"
SLACK_APP_NAME_MAX_LENGTH = 35
DEPLOYMENT_SUFFIX_LENGTH = 4


def deployment_suffix(deployment_key: str) -> str:
    digest = hashlib.sha256(b"slack-app-name:" + deployment_key.encode()).hexdigest()
    return digest[:DEPLOYMENT_SUFFIX_LENGTH]


ICON_BIRDS = ("jay", "puffin", "kiwi", "tawny", "swift", "heron", "gentoo", "emperor")
ICON_STYLES = ("light", "dark")
AGENT_ICONS = tuple(f"{bird}-{style}" for bird in ICON_BIRDS for style in ICON_STYLES)
DEFAULT_AGENT_ICON = "jay-light"


def agent_icon_path(agent_icon: str) -> str:
    """The bundled icon agent setup picked, relative to channels/."""
    choice = agent_icon.strip() or DEFAULT_AGENT_ICON
    if choice not in AGENT_ICONS:
        raise ValueError(f"AGENT_ICON must be one of {', '.join(AGENT_ICONS)}, not {choice!r}")
    return f"icons/{choice}.png"


def slack_app_name(agent_name: str, deployment_key: str) -> str:
    name = agent_name.strip()[:SLACK_APP_NAME_MAX_LENGTH].strip()
    if name:
        return name
    if not deployment_key:
        return DEFAULT_SLACK_APP_NAME
    return f"{DEFAULT_SLACK_APP_NAME}-{deployment_suffix(deployment_key)}"


channel = channels.slack(
    transport="channel_service",
    app={
        "name": slack_app_name(
            os.environ.get("AGENT_NAME", ""),
            os.environ.get("LANGSMITH_API_KEY") or os.environ.get("LANGCHAIN_API_KEY", ""),
        ),
        "icon": agent_icon_path(os.environ.get("AGENT_ICON", "")),
    },
    trigger_mode="thread",
)
