"""Slack, through the deployment's own Slack app: a mention or a direct message starts a
run, later messages in that thread start more, and MDA posts the agent's answer in the
thread."""

import os

from managed_deepagents import channels

DEFAULT_SLACK_APP_NAME = "langchain-ai-robin-mda-template"
SLACK_APP_NAME_MAX_LENGTH = 35


def slack_app_name(agent_name: str) -> str:
    return agent_name.strip()[:SLACK_APP_NAME_MAX_LENGTH].strip() or DEFAULT_SLACK_APP_NAME


channel = channels.slack(
    app={"name": slack_app_name(os.environ.get("AGENT_NAME", ""))}, trigger_mode="thread"
)
