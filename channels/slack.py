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
        )
    },
    trigger_mode="thread",
)
